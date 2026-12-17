"""
Nova3 Live Streaming STT Engine.

Wraps the Deepgram SDK v3 asyncwebsocket client for real-time transcription.

Architecture:
- Maintains one AsyncListenWebSocketClient per recording session.
- Partial (interim) transcripts call on_partial(text).
- Final transcripts call on_final(text, words) on is_final=True + speech_final=True,
  OR on UtteranceEnd as a fallback (handles cases where speech_final never fires).
- finalize() flushes any buffered audio before the client sends END_OF_UTTERANCE.
- close() tears down the connection cleanly and records total audio duration.

Thread/async model:
- All public methods are async coroutines (must be awaited).
- A background asyncio.Task fires keep_alive() every KEEPALIVE_INTERVAL_S seconds
  to prevent Deepgram from timing out idle connections.
- Engine instances are NOT shared across sessions – create one per WebSocket.

NOTE: Do NOT set encoding or sample_rate in LiveOptions.
      MPEG-4/AAC containers are auto-detected by Deepgram.
      Setting encoding/sample_rate forces raw-PCM interpretation and
      produces garbage transcripts for containerised audio.
"""

import asyncio
import logging
from typing import Callable, Awaitable, Optional, List

from deepgram import (
    DeepgramClient,
    DeepgramClientOptions,
    LiveOptions,
    LiveTranscriptionEvents,
)

logger = logging.getLogger(__name__)

# Keep-alive interval in seconds.  Deepgram drops idle connections after 10 s;
# pinging every 5 s gives a comfortable safety margin.
KEEPALIVE_INTERVAL_S = 5


class Nova3LiveEngineError(Exception):
    """Raised when the live engine encounters a non-recoverable error."""


class Nova3LiveEngine:
    """
    Stateful per-session wrapper for Deepgram Nova-3 live transcription.

    Lifecycle:
        engine = Nova3LiveEngine(api_key)
        await engine.start_session(session_id, on_partial, on_final)
        ...
        await engine.send_audio(raw_bytes)   # called for every audio chunk
        ...
        await engine.finalize()              # flush on END_OF_UTTERANCE
        await engine.close()                 # called in WebSocket finally block

    Callbacks:
        on_partial(text: str)                   – async, called for interim results
        on_final(text: str, words: list)         – async, called for speech-final results
        on_error(error: Exception)               – async, optional; engine logs if absent
    """

    def __init__(self, api_key: str):
        """
        Args:
            api_key: Deepgram API key with live-streaming entitlement.
        """
        config = DeepgramClientOptions(options={"timeout": 30})
        self._client = DeepgramClient(api_key, config)
        self._connection = None
        self._keepalive_task: Optional[asyncio.Task] = None
        self._session_id: Optional[str] = None
        self._on_partial: Optional[Callable[[str], Awaitable[None]]] = None
        # on_final(text, words, *, from_finalize=False)
        # from_finalize=True  → engine.finalize() completed → send FINAL_TRANSCRIPT
        # from_finalize=False → natural speech_final mid-session → accumulate only
        self._on_final: Optional[Callable[..., Awaitable[None]]] = None
        self._on_error: Optional[Callable[[Exception], Awaitable[None]]] = None
        # Accumulate total audio bytes sent for telemetry / credit logging.
        self._total_audio_bytes: int = 0
        # Guard: track whether on_final was already called for the current
        # utterance so that UtteranceEnd doesn't double-fire it.
        self._final_sent: bool = False
        # Buffer the last final transcript text in case UtteranceEnd needs it.
        self._last_final_text: str = ""
        self._last_final_words: list = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def start_session(
        self,
        session_id: str,
        on_partial: Callable[[str], Awaitable[None]],
        on_final: Callable[..., Awaitable[None]],  # on_final(text, words, *, from_finalize=False)
        on_error: Optional[Callable[[Exception], Awaitable[None]]] = None,
        audio_format: str = "wav",
        language: str = "en",
    ) -> None:
        """
        Open a Deepgram live WebSocket and register callbacks.

        Args:
            session_id:    Opaque identifier logged with every event.
            on_partial:    Async callback(text) for interim transcript results.
            on_final:      Async callback(text, words) for speech-final results.
            on_error:      Optional async callback(exc) for Deepgram errors.
            audio_format:  'wav' = iOS LinearPCM (WAV/RIFF, Deepgram auto-detects).
                           'aac' = Android AAC_ADTS (ADTS syncword, Deepgram auto-detects).
                           Both formats use Deepgram auto-detection (no explicit encoding).
            language:      BCP-47 language code (e.g. 'en', 'hi', 'es'). Defaults to 'en'.

        Raises:
            Nova3LiveEngineError: If connection cannot be established.

        Root cause of the empty-transcript bug (fixed here):
            MPEG-4/AAC writes the moov atom (codec params) at END of file.
            Deepgram receives the byte stream from position 0 with no format
            metadata visible yet → cannot decode audio → fires zero events.
            Fix: switch to streaming-compatible formats (WAV or AAC_ADTS).
        """
        self._session_id = session_id
        self._on_partial = on_partial
        self._on_final = on_final
        self._on_error = on_error
        self._final_sent = False

        self._connection = self._client.listen.asyncwebsocket.v("1")

        # Register event handlers BEFORE calling start().
        self._connection.on(LiveTranscriptionEvents.Transcript, self._on_transcript)
        self._connection.on(LiveTranscriptionEvents.UtteranceEnd, self._on_utterance_end)
        self._connection.on(LiveTranscriptionEvents.Error, self._on_dg_error)
        self._connection.on(LiveTranscriptionEvents.Close, self._on_close)

        # Build LiveOptions — no encoding/sample_rate for either format.
        # - iOS WAV (LINEARPCM): Deepgram auto-detects from RIFF header.
        # - Android AAC_ADTS: Deepgram auto-detects from the ADTS syncword (0xFF 0xF?);
        #   each ADTS frame is self-describing with codec params in the 7-byte header.
        # NOTE: 'encoding=aac' is NOT a valid Deepgram live streaming parameter —
        # it returns HTTP 400. Auto-detection handles both WAV and ADTS correctly.
        options = LiveOptions(
            model="nova-3",
            language=language,
            interim_results=True,
            endpointing=3000,
            utterance_end_ms=2000,
            smart_format=True,
        )

        logger.warning(
            "[%s] Nova3LiveEngine: starting session audio_format=%s language=%s", session_id, audio_format, language
        )

        started = await self._connection.start(options)
        if not started:
            raise Nova3LiveEngineError(
                f"[{session_id}] Deepgram live connection failed to start. "
                "Check that the API key has live-streaming entitlement."
            )

        logger.warning("[%s] Nova3LiveEngine: session started", session_id)

        # Launch background keep-alive task.
        self._keepalive_task = asyncio.create_task(
            self._keepalive_loop(), name=f"dg-keepalive-{session_id}"
        )

    async def send_audio(self, raw_bytes: bytes) -> None:
        """
        Send a raw audio chunk to the live Deepgram connection.

        Args:
            raw_bytes: Container-encoded audio bytes (e.g. MPEG-4/AAC or WebM).

        Raises:
            Nova3LiveEngineError: If called before start_session or after close.
        """
        if self._connection is None or not await self._connection.is_connected():
            logger.warning(
                "[%s] send_audio called but connection is not open – discarding",
                self._session_id,
            )
            return
        await self._connection.send(raw_bytes)
        self._total_audio_bytes += len(raw_bytes)

    async def finalize(self) -> None:
        """
        Flush any audio buffered by Deepgram and request a final transcript.

        Call this when the client sends END_OF_UTTERANCE (i.e. the user tapped
        the Stop button).  Deepgram will emit a Transcript with `from_finalize=True`
        containing the last partial that hasn't been finalised yet.

        It is safe to call finalize() even if no audio was sent since the last
        final transcript.
        """
        if self._connection is None or not await self._connection.is_connected():
            logger.debug(
                "[%s] finalize called but connection already closed", self._session_id
            )
            return
        logger.info("[%s] Nova3LiveEngine: sending finalize", self._session_id)
        await self._connection.finalize()

    async def close(self) -> None:
        """
        Gracefully close the Deepgram connection and cancel the keep-alive task.

        Safe to call multiple times (idempotent).  Should be awaited in the
        WebSocket handler's `finally` block to guarantee cleanup.
        """
        if self._keepalive_task and not self._keepalive_task.done():
            self._keepalive_task.cancel()
            try:
                await self._keepalive_task
            except asyncio.CancelledError:
                pass
        self._keepalive_task = None

        if self._connection is not None:
            try:
                if await self._connection.is_connected():
                    await self._connection.finish()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "[%s] Nova3LiveEngine: error during finish: %s",
                    self._session_id,
                    exc,
                )
            finally:
                self._connection = None

        logger.info(
            "[%s] Nova3LiveEngine: session closed (total audio bytes: %d)",
            self._session_id,
            self._total_audio_bytes,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _keepalive_loop(self) -> None:
        """Periodically send keep-alive pings to prevent idle timeout."""
        try:
            while True:
                await asyncio.sleep(KEEPALIVE_INTERVAL_S)
                if self._connection and await self._connection.is_connected():
                    await self._connection.keep_alive()
                    logger.debug("[%s] keep_alive sent", self._session_id)
                else:
                    break
        except asyncio.CancelledError:
            pass

    # ------------------------------------------------------------------
    # Deepgram event handlers
    # ------------------------------------------------------------------

    async def _on_transcript(self, connection, result, **kwargs) -> None:  # noqa: ARG002
        """
        Handle incoming transcript events from Deepgram.

        Dispatch:
        - is_final=False  → on_partial(transcript_text)
        - is_final=True + speech_final=True  → on_final(text, words)
        - is_final=True (not speech_final, e.g. from_finalize)  → on_final as well,
          so that finalize()-triggered results are always surfaced.
        """
        try:
            alt = result.channel.alternatives[0]
            text: str = alt.transcript
            words: list = alt.words if hasattr(alt, "words") else []
            is_final: bool = result.is_final
            speech_final: bool = getattr(result, "speech_final", False)
            from_finalize: bool = getattr(result, "from_finalize", False)
        except (AttributeError, IndexError) as exc:
            logger.warning(
                "[%s] _on_transcript: could not parse result: %s", self._session_id, exc
            )
            return

        # WARNING level so it appears regardless of root logger config (diagnostic only)
        logger.warning(
            "[%s] _on_transcript: is_final=%s speech_final=%s from_finalize=%s text='%s'",
            self._session_id, is_final, speech_final, from_finalize, text[:80] if text else "",
        )

        # For finalize-triggered events always fire _on_final so the stop
        # flow can complete even when Deepgram detected no speech (silence).
        # For everything else, a missing transcript means nothing to surface.
        if not text and not from_finalize:
            return

        if from_finalize:
            # Always resolve the stop flow.  If this particular result is
            # empty (silent recording) fall back to whatever speech was heard
            # earlier in the session.
            if not text and self._last_final_text:
                text = self._last_final_text
                words = self._last_final_words
            self._final_sent = True
            if self._on_final:
                await self._on_final(text, words, from_finalize=True)
            return

        if is_final:
            self._last_final_text = text
            self._last_final_words = words
            if speech_final:
                self._final_sent = True
                if self._on_final:
                    await self._on_final(text, words, from_finalize=False)
            else:
                # is_final but not yet speech_final – still informative, but
                # don't commit; UtteranceEnd will handle the final flush.
                if self._on_partial:
                    await self._on_partial(text)
        else:
            # Interim result.
            if self._on_partial:
                await self._on_partial(text)

    async def _on_utterance_end(self, connection, utterance_end, **kwargs) -> None:  # noqa: ARG002
        """
        Handle UtteranceEnd events from Deepgram.

        This fires when Deepgram detects a sufficiently long pause after speech.
        If on_final has not yet been called for the current utterance, we use
        the last buffered final text as the authoritative transcript.
        """
        if not self._final_sent and self._last_final_text:
            logger.info(
                "[%s] UtteranceEnd fallback: surfacing last final '%s'",
                self._session_id,
                self._last_final_text[:60],
            )
            self._final_sent = True
            if self._on_final:
                # UtteranceEnd is treated as the session-end signal — use from_finalize=True
                # so websocket.py knows to send FINAL_TRANSCRIPT.
                await self._on_final(
                    self._last_final_text, self._last_final_words, from_finalize=True
                )
        else:
            logger.debug(
                "[%s] UtteranceEnd: final already sent or no text – skipping",
                self._session_id,
            )
        # Reset utterance guard for the next utterance.
        self._final_sent = False
        self._last_final_text = ""
        self._last_final_words = []

    async def _on_dg_error(self, connection, error, **kwargs) -> None:  # noqa: ARG002
        """Handle error events from Deepgram."""
        exc = Nova3LiveEngineError(f"Deepgram error: {error}")
        logger.error("[%s] Deepgram error: %s", self._session_id, error)
        if self._on_error:
            await self._on_error(exc)

    async def _on_close(self, connection, close, **kwargs) -> None:  # noqa: ARG002
        """Handle connection-close events from Deepgram."""
        logger.info("[%s] Deepgram connection closed: %s", self._session_id, close)
        # If the pipeline never delivered a final transcript, surface an error
        # so the frontend stop-flow can exit cleanly instead of hanging until
        # its 10 s safety timeout.
        if not self._final_sent and self._on_error:
            await self._on_error(
                Nova3LiveEngineError(
                    "The transcription service disconnected before returning a result. "
                    "Please try again."
                )
            )
