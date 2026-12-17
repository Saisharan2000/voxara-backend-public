"""
WebSocket transport handler for Slice 8 -- Phase 16.2 rewrite.

TRANSPORT ONLY. No business logic. No orchestration.
Routes messages to adapters. Manages connection lifecycle.

Architecture (Phase 16.2):
- Audio is streamed byte-for-byte to a Deepgram Nova-3 live WebSocket via
  Nova3LiveEngine -- no local buffering, no batch REST calls.
- Partial transcripts flow back through on_partial (is_final=False)
  and intermediate speech-finals (is_final=True, speech_final=True).
- When the client sends END_OF_UTTERANCE, engine.finalize() flushes Deepgram's
  audio buffer.  Deepgram fires a Transcript with from_finalize=True;
  the on_final callback commits the accumulated text to the session and
  sends FINAL_TRANSCRIPT to the client.
- Credits are charged once at session close (single charge per session,
  based on wall-clock session duration).
"""

import base64
import json
import logging
import os
import asyncio
from fastapi import WebSocket, WebSocketDisconnect

from streaming.message_types import (
    MessageType,
    AudioChunkMessage,
    EndOfUtteranceMessage,
    CommandMessage,
    PingMessage,
    PongMessage,
    PartialTranscriptMessage,
    FinalTranscriptMessage,
    EditResultMessage,
    ErrorMessage,
)
from streaming.connection import ConnectionState, ConnectionContext
from streaming.audio_buffer import AudioBuffer  # kept for ConnectionContext compat
from streaming.adapters import (
    handle_command,
    commit_streaming_final,
    charge_streaming_session_credits,
)
from core.stt.nova3_live_engine import Nova3LiveEngine
from api.errors import ApiError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Active WebSocket registry — used by SIGTERM drain in app.py
# ---------------------------------------------------------------------------
_active_websockets: set = set()


def get_active_websockets() -> set:
    """Return the set of currently-connected WebSocket objects."""
    return _active_websockets


async def websocket_handler(websocket: WebSocket, session_id: str, *, already_accepted: bool = False, audio_format: str = "wav") -> None:
    """
    WebSocket message pump (Phase 16.2).

    Opens a Deepgram Nova-3 live session for each WebSocket connection.
    Routes AUDIO_CHUNK bytes directly to the live STT engine.
    On END_OF_UTTERANCE, flushes the engine and waits for the final
    transcript callback before committing to the session.

    Args:
        websocket: FastAPI WebSocket connection
        session_id: Session identifier for this connection
        already_accepted: If True, skip websocket.accept() (router already called it).
        audio_format: 'wav' (iOS LinearPCM) or 'aac' (Android AAC_ADTS).
                      Passed to Nova3LiveEngine to configure Deepgram encoding.
    """
    connection_id = id(websocket)

    # AudioBuffer kept to satisfy the frozen ConnectionContext dataclass.
    # It is NOT used for audio processing in Phase 16.2 (Deepgram buffers internally).
    _compat_buffer = AudioBuffer(window_size_bytes=1600, max_buffer_bytes=16000)
    context = ConnectionContext(
        connection_id=str(connection_id),
        session_id=session_id,
        state=ConnectionState.CONNECTING,
        audio_buffer=_compat_buffer,
    )

    api_key = os.getenv("DEEPGRAM_API_KEY", "")
    engine = Nova3LiveEngine(api_key)

    # Mutable accumulator for speech-final text segments within one utterance.
    # Using a list so the inner async callbacks can mutate by index.
    _accum: list = [""]                  # [0] = growing full utterance text
    _start_ts: list = [None]             # [0] = session start time (float)

    # Event set by _on_final(from_finalize=True) to unblock the END_OF_UTTERANCE
    # handler once FINAL_TRANSCRIPT has been dispatched to the client.
    # Provides a 3-second ceiling so the client never hangs when the Deepgram
    # SDK delays or omits the from_finalize callback.
    _finalize_done_event: asyncio.Event = asyncio.Event()

    # ------------------------------------------------------------------ #
    # Engine callbacks                                                     #
    # ------------------------------------------------------------------ #

    async def _on_partial(text: str) -> None:
        """Forward interim/partial results to the client."""
        response = PartialTranscriptMessage(
            type=MessageType.PARTIAL_TRANSCRIPT,
            text=text,
        )
        try:
            await websocket.send_text(json.dumps(response.to_dict()))
        except Exception:
            pass  # WS may have closed; engine cleaned up in finally

    async def _on_final(text: str, words: list, *, from_finalize: bool = False) -> None:
        """
        Handle speech-final and session-end transcripts from Deepgram.

        from_finalize=True  -> user tapped Stop; commit + send FINAL_TRANSCRIPT.
        from_finalize=False -> natural sentence boundary mid-session;
                               accumulate + update PARTIAL_TRANSCRIPT view.
        """
        if text:
            _accum[0] = (_accum[0] + " " + text).strip()

        if from_finalize:
            full_text = _accum[0]
            try:
                version = commit_streaming_final(session_id, full_text)
            except Exception as exc:
                logger.error("[%s] commit_streaming_final failed: %s", session_id, exc)
                version = 1

            response = FinalTranscriptMessage(
                type=MessageType.FINAL_TRANSCRIPT,
                text=full_text,
                version=version,
            )
            try:
                await websocket.send_text(json.dumps(response.to_dict()))
            except Exception:
                pass

            # Unblock the END_OF_UTTERANCE handler — FINAL_TRANSCRIPT was sent.
            _finalize_done_event.set()

            # Reset for any subsequent utterances in the same session.
            _accum[0] = ""
        else:
            # Intermediate speech-final -- show growing text as partial.
            response = PartialTranscriptMessage(
                type=MessageType.PARTIAL_TRANSCRIPT,
                text=_accum[0],
            )
            try:
                await websocket.send_text(json.dumps(response.to_dict()))
            except Exception:
                pass

    async def _on_engine_error(exc: Exception) -> None:
        """Forward engine-level errors to the client in plain language."""
        raw = str(exc)
        # Map technical errors to messages a user can act on.
        if "disconnected before returning" in raw:
            friendly = "The transcription service disconnected before your speech was processed. Please try again."
        elif "API key" in raw or "401" in raw or "403" in raw or "Unauthorized" in raw:
            friendly = "Transcription service authentication failed. Please contact support."
        elif "connect" in raw.lower() or "timeout" in raw.lower() or "network" in raw.lower():
            friendly = "Could not reach the transcription service. Check your internet connection and try again."
        else:
            friendly = f"Transcription error — please try again. (Detail: {raw})"
        error_msg = ErrorMessage(
            type=MessageType.ERROR,
            code="STT_ERROR",
            message=friendly,
        )
        try:
            await websocket.send_text(json.dumps(error_msg.to_dict()))
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Main connection lifecycle                                            #
    # ------------------------------------------------------------------ #

    _active_websockets.add(websocket)
    try:
        if not already_accepted:
            await websocket.accept()
        context = context.transition_to(ConnectionState.ACTIVE)

        # Wait for init message before starting the Deepgram engine.
        # The init message carries the language code for transcription.
        init_data = await websocket.receive_text()
        init_msg = json.loads(init_data)
        if init_msg.get("type", "").lower() != "init":
            err = ErrorMessage(type=MessageType.ERROR, code="PROTOCOL_ERROR", message="First message must be init")
            await websocket.send_text(json.dumps(err.to_dict()))
            return

        init_language = init_msg.get("language", "en") or "en"
        logger.info("[%s] Init received: language=%s", session_id, init_language)

        # Complete handshake — client transitions AUTHENTICATING -> CONNECTED.
        pong = PongMessage()
        await websocket.send_text(json.dumps(pong.to_dict()))

        # Open the Deepgram live session with the requested language.
        # If this fails (bad API key, network down) we send a readable error
        # before the WS closes so the frontend shows a proper message.
        try:
            await engine.start_session(session_id, _on_partial, _on_final, _on_engine_error, audio_format=audio_format, language=init_language)
        except Exception as start_exc:
            raw = str(start_exc)
            if "API key" in raw or "401" in raw or "403" in raw:
                friendly = "Transcription service authentication failed. Please contact support."
            elif "connect" in raw.lower() or "timeout" in raw.lower():
                friendly = "Could not connect to the transcription service. Check your internet connection and try again."
            else:
                friendly = f"Failed to start transcription — please try again. (Detail: {raw})"
            err = ErrorMessage(type=MessageType.ERROR, code="STT_START_ERROR", message=friendly)
            try:
                await websocket.send_text(json.dumps(err.to_dict()))
            except Exception:
                pass
            raise  # re-raise so the finally block runs cleanup
        _start_ts[0] = asyncio.get_event_loop().time()

        # Message receive loop.
        while True:
            try:
                data = await websocket.receive_text()

                try:
                    message_dict = json.loads(data)
                    raw_type = message_dict.get("type", "")

                    # Handle duplicate init messages (e.g. reconnect within same WS).
                    if raw_type.lower() == "init":
                        pong = PongMessage()
                        await websocket.send_text(json.dumps(pong.to_dict()))
                        continue

                    # Normalize to uppercase (frontend sends lowercase).
                    message_dict["type"] = raw_type.upper()
                    msg_type = MessageType(raw_type.upper())

                    if msg_type == MessageType.AUDIO_CHUNK:
                        message = AudioChunkMessage.from_dict(message_dict)
                    elif msg_type == MessageType.END_OF_UTTERANCE:
                        message = EndOfUtteranceMessage.from_dict(message_dict)
                    elif msg_type == MessageType.COMMAND:
                        message = CommandMessage.from_dict(message_dict)
                    elif msg_type == MessageType.PING:
                        message = PingMessage.from_dict(message_dict)
                    else:
                        raise ValueError(f"Unsupported client message type: {msg_type}")

                except (json.JSONDecodeError, ValueError, KeyError) as exc:
                    error_msg = ErrorMessage(
                        type=MessageType.ERROR,
                        message=f"PARSE_ERROR: Invalid message format: {exc}",
                    )
                    await websocket.send_text(json.dumps(error_msg.to_dict()))
                    continue

                # Validate connection state.
                if context.state in (ConnectionState.CLOSED, ConnectionState.CLOSING):
                    error_msg = ErrorMessage(
                        type=MessageType.ERROR,
                        message="CONNECTION_CLOSED: Connection is closed or closing",
                    )
                    await websocket.send_text(json.dumps(error_msg.to_dict()))
                    continue

                if context.state != ConnectionState.ACTIVE:
                    error_msg = ErrorMessage(
                        type=MessageType.ERROR,
                        message=(
                            f"INVALID_STATE: Connection not active "
                            f"(state: {context.state.value})"
                        ),
                    )
                    await websocket.send_text(json.dumps(error_msg.to_dict()))
                    continue

                # Dispatch by message type.
                if isinstance(message, AudioChunkMessage):
                    audio_bytes = base64.b64decode(message.data)
                    try:
                        await engine.send_audio(audio_bytes)
                    except Exception as exc:
                        # Transient send failure (e.g. DG connection blip or
                        # backpressure error): log, drop chunk, keep WS open.
                        logger.warning(
                            "[%s] send_audio transient error -- dropping chunk: %s",
                            session_id, exc,
                        )
                        continue

                elif isinstance(message, EndOfUtteranceMessage):
                    # Flush Deepgram's buffer then wait for _on_final(from_finalize=True)
                    # to confirm FINAL_TRANSCRIPT was delivered to the client.
                    # Normally resolves in <1 s.  3-second ceiling ensures the client
                    # always gets a FINAL_TRANSCRIPT even if Deepgram's SDK omits the
                    # from_finalize flag or the callback races with engine.close().
                    await engine.finalize()
                    try:
                        await asyncio.wait_for(_finalize_done_event.wait(), timeout=3.0)
                    except asyncio.TimeoutError:
                        logger.warning(
                            "[%s] finalize() did not trigger _on_final within 3 s — "
                            "sending FINAL_TRANSCRIPT from accumulated buffer",
                            session_id,
                        )
                        full_text = _accum[0]
                        try:
                            version = commit_streaming_final(session_id, full_text)
                        except Exception as _exc:
                            logger.error(
                                "[%s] commit_streaming_final (fallback): %s", session_id, _exc
                            )
                            version = 1
                        _fallback = FinalTranscriptMessage(
                            type=MessageType.FINAL_TRANSCRIPT,
                            text=full_text,
                            version=version,
                        )
                        try:
                            await websocket.send_text(json.dumps(_fallback.to_dict()))
                        except Exception:
                            pass
                    finally:
                        _finalize_done_event.clear()

                elif isinstance(message, CommandMessage):
                    try:
                        result = handle_command(message.text, context.session_id)
                        response = EditResultMessage(
                            type=MessageType.EDIT_RESULT,
                            status="success" if result["success"] else "rejected",
                            version=result.get("version"),
                            message=result.get("message"),
                        )
                        await websocket.send_text(json.dumps(response.to_dict()))

                    except Exception as exc:
                        logger.error("[%s] command handler error: %s", session_id, exc)
                        error_msg = ErrorMessage(
                            type=MessageType.ERROR,
                            message="COMMAND_ERROR: Failed to process command",
                        )
                        await websocket.send_text(json.dumps(error_msg.to_dict()))

                elif isinstance(message, PingMessage):
                    pong = PongMessage()
                    await websocket.send_text(json.dumps(pong.to_dict()))

                else:
                    error_msg = ErrorMessage(
                        type=MessageType.ERROR,
                        message=f"UNKNOWN_MESSAGE: Unknown message type: {type(message).__name__}",
                    )
                    await websocket.send_text(json.dumps(error_msg.to_dict()))

            except WebSocketDisconnect:
                break

            except Exception as exc:
                logger.error("[%s] unexpected message loop error: %s", session_id, exc)
                error_msg = ErrorMessage(
                    type=MessageType.ERROR,
                    message="INTERNAL_ERROR: An internal error occurred",
                )
                try:
                    await websocket.send_text(json.dumps(error_msg.to_dict()))
                except Exception:
                    pass
                break

    finally:
        context = context.transition_to(ConnectionState.CLOSING)
        context = context.transition_to(ConnectionState.CLOSED)

        # Close Deepgram live connection.
        await engine.close()

        # Charge credits once at session end — run in thread pool so blocking
        # Supabase I/O inside charge_streaming_session_credits doesn't stall the event loop.
        if _start_ts[0] is not None:
            duration_seconds = asyncio.get_event_loop().time() - _start_ts[0]
            try:
                await asyncio.to_thread(
                    charge_streaming_session_credits, session_id, duration_seconds
                )
            except Exception as exc:
                logger.error(
                    "[%s] charge_streaming_session_credits failed: %s",
                    session_id,
                    exc,
                )

        _active_websockets.discard(websocket)

        try:
            await websocket.close()
        except Exception:
            pass