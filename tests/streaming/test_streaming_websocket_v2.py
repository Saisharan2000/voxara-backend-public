"""
Phase 16.2 integration tests for the reworked websocket_handler.

T16.2i-1  AUDIO_CHUNK calls engine.send_audio with decoded bytes.
T16.2i-2  Engine on_partial callback sends PARTIAL_TRANSCRIPT to WebSocket.
T16.2i-3  Engine on_final(from_finalize=True) sends FINAL_TRANSCRIPT to WebSocket.
T16.2i-4  END_OF_UTTERANCE calls engine.finalize().
T16.2i-5  PING still produces PONG (unchanged protocol).
T16.2i-6  WebSocket disconnect triggers engine.close().
T16.2i-7  commit_streaming_final accumulates text from multiple on_final calls.
"""

import asyncio
import base64
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, call


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

def _make_ws(messages: list):
    """
    Build a fake WebSocket that yields *messages* one by one,
    then raises WebSocketDisconnect.

    Automatically prepends an init message (required by the handler for
    language extraction before starting the Deepgram engine).
    """
    from fastapi.websockets import WebSocketDisconnect as WSD

    ws = AsyncMock()
    ws.accept = AsyncMock()
    ws.close = AsyncMock()

    # Prepend init message — handler expects it before the message loop.
    all_messages = [INIT_MSG] + messages

    # receive_text() yields messages in order, then raises disconnect
    responses = [json.dumps(m) for m in all_messages] + [WSD()]
    call_count = [0]

    async def _receive_text():
        idx = call_count[0]
        call_count[0] += 1
        val = responses[idx]
        if isinstance(val, Exception):
            raise val
        return val

    ws.receive_text = _receive_text

    # Capture all sent messages
    ws.sent = []

    async def _send_text(payload):
        ws.sent.append(json.loads(payload))

    ws.send_text = _send_text
    return ws


def _make_engine(**overrides):
    """Return an AsyncMock Nova3LiveEngine."""
    engine = AsyncMock()
    engine.start_session = AsyncMock()
    engine.send_audio = AsyncMock()
    engine.finalize = AsyncMock()
    engine.close = AsyncMock()
    for k, v in overrides.items():
        setattr(engine, k, v)
    return engine


# ---------------------------------------------------------------------------
# Patch targets
# ---------------------------------------------------------------------------

PATCH_ENGINE = "streaming.websocket.Nova3LiveEngine"
PATCH_COMMIT = "streaming.websocket.commit_streaming_final"
PATCH_CHARGE = "streaming.websocket.charge_streaming_session_credits"

# Init message required as the first WS message (language extraction).
INIT_MSG = {"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"}


# ---------------------------------------------------------------------------
# Helper: run the handler with a fully mocked environment
# ---------------------------------------------------------------------------

async def _run_handler(ws, engine, *, commit_return=1):
    from streaming.websocket import websocket_handler

    with (
        patch(PATCH_ENGINE, return_value=engine),
        patch(PATCH_COMMIT, return_value=commit_return) as mock_commit,
        patch(PATCH_CHARGE) as mock_charge,
        patch.dict("os.environ", {"DEEPGRAM_API_KEY": "test-key"}),
    ):
        await websocket_handler(ws, "session-test")

    return mock_commit, mock_charge


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestAudioChunk:
    """T16.2i-1"""

    @pytest.mark.asyncio
    async def test_audio_chunk_calls_send_audio(self):
        payload = base64.b64encode(b"fake-audio").decode()
        ws = _make_ws([
            {"type": "audio_chunk", "data": payload, "seq": 1},
        ])
        engine = _make_engine()

        await _run_handler(ws, engine)

        engine.send_audio.assert_called_once_with(b"fake-audio")

    @pytest.mark.asyncio
    async def test_audio_chunk_no_partial_transcript_sent_directly(self):
        """
        The websocket handler itself must NOT send a PARTIAL_TRANSCRIPT for an
        AUDIO_CHUNK — that is the engine callback's responsibility.
        """
        payload = base64.b64encode(b"bytes").decode()
        ws = _make_ws([
            {"type": "audio_chunk", "data": payload, "seq": 1},
        ])
        engine = _make_engine()

        await _run_handler(ws, engine)

        types_sent = [m.get("type") for m in ws.sent]
        assert "partial_transcript" not in types_sent
        assert "PARTIAL_TRANSCRIPT" not in types_sent


class TestOnPartialCallback:
    """T16.2i-2"""

    @pytest.mark.asyncio
    async def test_on_partial_sends_partial_transcript(self):
        """Calling the registered on_partial callback sends PARTIAL_TRANSCRIPT."""
        ws = _make_ws([])  # no messages; disconnect immediately
        engine = _make_engine()

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            # Fire the callback immediately (while still inside the patch context)
            await on_partial("hello partial")

        engine.start_session = _fake_start_session

        await _run_handler(ws, engine)

        types = [m.get("type") for m in ws.sent]
        assert "PARTIAL_TRANSCRIPT" in types
        partial_msg = next(m for m in ws.sent if m.get("type") == "PARTIAL_TRANSCRIPT")
        assert partial_msg["text"] == "hello partial"


class TestOnFinalCallback:
    """T16.2i-3"""

    @pytest.mark.asyncio
    async def test_on_final_from_finalize_sends_final_transcript(self):
        """on_final(from_finalize=True) must commit + send FINAL_TRANSCRIPT."""
        ws = _make_ws([])
        engine = _make_engine()

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            # Fire callback inside start_session (within patch context)
            await on_final("final text", [], from_finalize=True)

        engine.start_session = _fake_start_session

        mock_commit, _ = await _run_handler(ws, engine, commit_return=2)

        types = [m.get("type") for m in ws.sent]
        assert "FINAL_TRANSCRIPT" in types
        final_msg = next(m for m in ws.sent if m.get("type") == "FINAL_TRANSCRIPT")
        assert final_msg["text"] == "final text"
        assert final_msg["version"] == 2

    @pytest.mark.asyncio
    async def test_on_final_not_from_finalize_sends_partial(self):
        """on_final(from_finalize=False) must sent PARTIAL_TRANSCRIPT, not FINAL."""
        ws = _make_ws([])
        engine = _make_engine()

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            await on_final("mid sentence", [], from_finalize=False)

        engine.start_session = _fake_start_session

        await _run_handler(ws, engine)

        types = [m.get("type") for m in ws.sent]
        assert "PARTIAL_TRANSCRIPT" in types
        assert "FINAL_TRANSCRIPT" not in types


class TestEndOfUtterance:
    """T16.2i-4"""

    @pytest.mark.asyncio
    async def test_end_of_utterance_calls_engine_finalize(self):
        ws = _make_ws([
            {"type": "end_of_utterance"},
        ])
        engine = _make_engine()

        await _run_handler(ws, engine)

        engine.finalize.assert_called_once()


class TestPing:
    """T16.2i-5"""

    @pytest.mark.asyncio
    async def test_ping_produces_pong(self):
        ws = _make_ws([{"type": "ping"}])
        engine = _make_engine()

        await _run_handler(ws, engine)

        types = [m.get("type") for m in ws.sent]
        assert "PONG" in types


class TestDisconnect:
    """T16.2i-6"""

    @pytest.mark.asyncio
    async def test_disconnect_closes_engine(self):
        """WebSocket disconnect must trigger engine.close()."""
        ws = _make_ws([])  # immediate disconnect
        engine = _make_engine()

        await _run_handler(ws, engine)

        engine.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_disconnect_calls_charge_session_credits(self):
        """charge_streaming_session_credits must be called in the finally block."""
        ws = _make_ws([])
        engine = _make_engine()

        _, mock_charge = await _run_handler(ws, engine)

        mock_charge.assert_called_once()
        args = mock_charge.call_args[0]
        assert args[0] == "session-test"   # session_id
        assert isinstance(args[1], float)  # duration_seconds


class TestAccumulatedText:
    """T16.2i-7"""

    @pytest.mark.asyncio
    async def test_multiple_speech_finals_accumulate_before_final_transcript(self):
        """
        Intermediate on_final(from_finalize=False) calls accumulate text;
        the last on_final(from_finalize=True) commits the full utterance.
        """
        ws = _make_ws([])
        engine = _make_engine()

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            # Fire callbacks within start_session (inside the patch context)
            await on_final("Hello", [], from_finalize=False)
            await on_final("world", [], from_finalize=False)
            # Empty finalize flush (Deepgram already sent all speech_finals)
            await on_final("", [], from_finalize=True)

        engine.start_session = _fake_start_session

        mock_commit, _ = await _run_handler(ws, engine, commit_return=3)

        # commit_streaming_final should have been called once with accumulated text
        mock_commit.assert_called_once()
        committed_text = mock_commit.call_args[0][1]
        assert "Hello" in committed_text
        assert "world" in committed_text


class TestFinalizeGate:
    """
    T16.5-1  _finalize_done_event is set by _on_final(from_finalize=True) so
             END_OF_UTTERANCE resolves immediately — not via the 3-second timeout.
    T16.5-2  When _finalize_done_event is never set, the timeout branch sends
             FINAL_TRANSCRIPT from the accumulated buffer.
    T16.5-3  When _on_final fires before the timeout, exactly one FINAL_TRANSCRIPT
             is sent (no double-send from the fallback branch).
    """

    @pytest.mark.asyncio
    async def test_finalize_done_event_set_by_on_final(self):
        """
        _finalize_done_event is set when _on_final(from_finalize=True) fires.
        END_OF_UTTERANCE should resolve well under the 3-second ceiling.
        """
        ws = _make_ws([{"type": "end_of_utterance"}])
        engine = _make_engine()
        captured: dict = {}

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            captured["on_final"] = on_final

        engine.start_session = _fake_start_session

        async def _fake_finalize():
            # Simulate Deepgram firing _on_final(from_finalize=True) after finalize()
            await captured["on_final"]("speech text", [], from_finalize=True)

        engine.finalize = _fake_finalize

        start = asyncio.get_event_loop().time()
        await _run_handler(ws, engine)
        elapsed = asyncio.get_event_loop().time() - start

        # Must resolve via the event, not via the 3-second timeout branch
        assert elapsed < 2.0, (
            f"Expected fast resolution via asyncio.Event, took {elapsed:.2f}s"
        )
        types = [m.get("type") for m in ws.sent]
        assert "FINAL_TRANSCRIPT" in types

    @pytest.mark.asyncio
    async def test_finalize_timeout_fallback_sends_final_transcript(self):
        """
        When _finalize_done_event is never set (Deepgram omits from_finalize),
        the TimeoutError branch must send FINAL_TRANSCRIPT from the accumulated buffer.
        asyncio.wait_for is patched to raise TimeoutError immediately so the test
        does not actually wait 3 seconds.
        """
        ws = _make_ws([
            {"type": "audio_chunk", "data": base64.b64encode(b"audio").decode(), "seq": 1},
            {"type": "end_of_utterance"},
        ])
        engine = _make_engine()

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            # Accumulate text via a speech-final (not finalize) callback
            await on_final("hello world", [], from_finalize=False)

        engine.start_session = _fake_start_session
        # engine.finalize is a no-op AsyncMock — never calls on_final(from_finalize=True)
        # so the event is never set; patch wait_for to raise immediately

        with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError):
            mock_commit, _ = await _run_handler(ws, engine, commit_return=1)

        types = [m.get("type") for m in ws.sent]
        assert "FINAL_TRANSCRIPT" in types, (
            "Fallback branch must send FINAL_TRANSCRIPT on TimeoutError"
        )
        final_msgs = [m for m in ws.sent if m.get("type") == "FINAL_TRANSCRIPT"]
        assert len(final_msgs) == 1
        assert "hello world" in final_msgs[0]["text"]

    @pytest.mark.asyncio
    async def test_no_double_final_transcript(self):
        """
        When _on_final(from_finalize=True) fires before the 3-second timeout,
        exactly one FINAL_TRANSCRIPT is sent — the fallback branch must not fire.
        """
        ws = _make_ws([{"type": "end_of_utterance"}])
        engine = _make_engine()
        captured: dict = {}

        async def _fake_start_session(session_id, on_partial, on_final, on_error=None, **_kw):
            captured["on_final"] = on_final

        engine.start_session = _fake_start_session

        async def _fake_finalize():
            await captured["on_final"]("single result", [], from_finalize=True)

        engine.finalize = _fake_finalize

        await _run_handler(ws, engine)

        final_msgs = [m for m in ws.sent if m.get("type") == "FINAL_TRANSCRIPT"]
        assert len(final_msgs) == 1, (
            f"Expected exactly 1 FINAL_TRANSCRIPT, got {len(final_msgs)}"
        )
        assert final_msgs[0]["text"] == "single result"
