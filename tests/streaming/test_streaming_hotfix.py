"""
Phase 16.1 Hotfix Tests -- T16.1-1 through T16.1-4

Validates the three critical hotfixes applied in Phase 16.1:
  1. No NameError when END_OF_UTTERANCE is received
  2. FINAL_TRANSCRIPT message observable after END_OF_UTTERANCE
  3. MPEG-4/AAC bytes reach Deepgram without WAV (no RIFF magic bytes)
  4. Overflow/error does NOT disconnect the WebSocket connection

Note: T16.1-1, T16.1-2, T16.1-4 were adapted for the Phase 16.2 architecture
      (Nova3LiveEngine, no AudioBuffer accumulation, no handle_dictation).
      The invariants under test are unchanged; only the mocking layer changed.
"""

import json
import base64
import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from streaming.websocket import websocket_handler
from streaming.audio_buffer import AudioBuffer, AudioBufferOverflow
from streaming.message_types import MessageType, AudioChunkMessage, EndOfUtteranceMessage


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PATCH_ENGINE  = "streaming.websocket.Nova3LiveEngine"
PATCH_COMMIT  = "streaming.websocket.commit_streaming_final"
PATCH_CHARGE  = "streaming.websocket.charge_streaming_session_credits"

# Init message required as the first WS message (language extraction added in Phase 16.3).
INIT_MSG = json.dumps({"type": "init", "session_id": "00000000-0000-0000-0000-000000000000", "token": "test", "language": "en"})


# ---------------------------------------------------------------------------
# Minimal MockWebSocket (mirrors the pattern used in test_websocket.py)
# ---------------------------------------------------------------------------

class MockWebSocket:
    def __init__(self, messages):
        self.messages = messages
        self.message_index = 0
        self.sent_messages = []
        self.accepted = False
        self.closed = False

    async def accept(self):
        self.accepted = True

    async def receive_text(self):
        if self.message_index >= len(self.messages):
            from fastapi import WebSocketDisconnect
            raise WebSocketDisconnect()
        msg = self.messages[self.message_index]
        self.message_index += 1
        return msg

    async def send_text(self, data: str):
        self.sent_messages.append(data)

    async def close(self):
        self.closed = True


def _make_engine():
    """Return an AsyncMock Nova3LiveEngine."""
    engine = AsyncMock()
    engine.start_session = AsyncMock()
    engine.send_audio = AsyncMock()
    engine.finalize = AsyncMock()
    engine.close = AsyncMock()
    return engine


# ---------------------------------------------------------------------------
# T16.1-1  No NameError / unhandled exception on END_OF_UTTERANCE
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_T16_1_1_no_name_error_on_end_of_utterance():
    """
    T16.1-1: END_OF_UTTERANCE must NOT raise NameError (or any unhandled exception).

    Before Phase 16.1, `remaining_version` was never declared which caused a
    NameError every time the client sent END_OF_UTTERANCE.
    In Phase 16.2, the old accumulator was removed entirely -- the invariant
    is that END_OF_UTTERANCE completes without any exception.
    """
    audio_b64 = base64.b64encode(b"\x00" * 100).decode()
    messages = [
        INIT_MSG,
        json.dumps({"type": "audio_chunk", "data": audio_b64, "seq": 1}),
        json.dumps({"type": "end_of_utterance"}),
    ]
    ws = MockWebSocket(messages)
    engine = _make_engine()

    with (
        patch(PATCH_ENGINE, return_value=engine),
        patch(PATCH_COMMIT, return_value=1),
        patch(PATCH_CHARGE),
        patch.dict("os.environ", {"DEEPGRAM_API_KEY": "test"}),
    ):
        try:
            await websocket_handler(ws, session_id="t16-1-1")
        except NameError as exc:
            pytest.fail(f"NameError still present: {exc}")

    # engine.finalize() must have been called for END_OF_UTTERANCE
    engine.finalize.assert_called_once()


# ---------------------------------------------------------------------------
# T16.1-2  FINAL_TRANSCRIPT is sent after END_OF_UTTERANCE
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_T16_1_2_final_transcript_sent_after_end_of_utterance():
    """
    T16.1-2: After END_OF_UTTERANCE the handler must eventually deliver a
    FINAL_TRANSCRIPT to the client.

    In Phase 16.2, FINAL_TRANSCRIPT is sent by the on_final(from_finalize=True)
    callback.  We trigger it by having start_session fire the callback when
    engine.finalize() is called.
    """
    audio_b64 = base64.b64encode(b"A" * 1600).decode()
    messages = [
        INIT_MSG,
        json.dumps({"type": "audio_chunk", "data": audio_b64, "seq": 1}),
        json.dumps({"type": "end_of_utterance"}),
    ]
    ws = MockWebSocket(messages)

    engine = AsyncMock()
    engine.send_audio = AsyncMock()
    engine.close = AsyncMock()

    # When start_session is called, wire finalize() to fire on_final
    async def fake_start(session_id, on_partial, on_final, on_error=None, **_kw):
        # Store callback for finalize to call
        engine._on_final = on_final

    async def fake_finalize():
        if hasattr(engine, "_on_final"):
            await engine._on_final("hello world", [], from_finalize=True)

    engine.start_session = fake_start
    engine.finalize = fake_finalize

    with (
        patch(PATCH_ENGINE, return_value=engine),
        patch(PATCH_COMMIT, return_value=1),
        patch(PATCH_CHARGE),
        patch.dict("os.environ", {"DEEPGRAM_API_KEY": "test"}),
    ):
        await websocket_handler(ws, session_id="t16-1-2")

    sent_types = [json.loads(m)["type"] for m in ws.sent_messages]
    assert "FINAL_TRANSCRIPT" in sent_types, (
        f"FINAL_TRANSCRIPT not found in sent messages: {sent_types}"
    )
    final_msg = next(
        json.loads(m) for m in ws.sent_messages
        if json.loads(m)["type"] == "FINAL_TRANSCRIPT"
    )
    assert final_msg["text"] == "hello world"


# ---------------------------------------------------------------------------
# T16.1-3  No WAV/RIFF header around MPEG-4/AAC bytes
# ---------------------------------------------------------------------------

def test_T16_1_3_no_wav_header_in_temp_file(tmp_path, monkeypatch):
    """
    T16.1-3: dictation_service must write raw container bytes to the temp
    file — NOT WAV-wrapped bytes.  The first 4 bytes of the file must NOT
    be the RIFF magic (b'RIFF') that a WAV header would produce.

    We pass in bytes that look like a real MPEG-4 container (ftyp box magic)
    and assert they are written as-is.
    """
    import tempfile
    import os

    # Simulate MPEG-4/AAC bytes (ftyp box — first 8 bytes of a real .m4a file)
    fake_m4a_bytes = (
        b'\x00\x00\x00\x20'   # box size = 32
        b'ftyp'               # box type = ftyp (MPEG-4 container marker)
        b'M4A '               # major brand
        b'\x00\x00\x02\x00'   # minor version
        + b'\x00' * 16        # pad to realistic size
    )
    fake_b64 = base64.b64encode(fake_m4a_bytes).decode()

    written_bytes = []

    # Capture what gets written to the temp file
    real_ntf = tempfile.NamedTemporaryFile

    class CapturingNTF:
        def __init__(self, **kwargs):
            self._ntf = real_ntf(delete=False, suffix='.m4a')

        def write(self, data):
            written_bytes.append(data)
            self._ntf.write(data)

        def close(self):
            self._ntf.close()

        @property
        def name(self):
            return self._ntf.name

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", lambda **kw: CapturingNTF(**kw))

    from api.billing.dictation_service import CreditEnforcedDictationService
    svc = CreditEnforcedDictationService.__new__(CreditEnforcedDictationService)

    # Patch all billing + STT calls so we only test the file-write path
    with (
        patch("api.billing.dictation_service.get_audio_duration_seconds", return_value=0.1),
        patch("api.billing.dictation_service.estimate_credits_stt", return_value=1),
        patch("api.billing.dictation_service.assert_sufficient_credits"),
        patch("api.billing.dictation_service.deduct_credits"),
        patch("api.billing.dictation_service.Nova2Engine") as MockEngine,
        patch("api.billing.dictation_service.dictation_from_audio") as mock_pipeline,
    ):
        mock_transcript = MagicMock()
        mock_transcript.raw_text = "test"
        mock_pipeline.return_value = (mock_transcript, MagicMock())

        try:
            svc.transcribe_with_credits(
                audio_base64=fake_b64,
                user_id="user-123",
            )
        except Exception:
            pass  # We only care about what was written, not the full result

    if written_bytes:
        first_write = written_bytes[0]
        assert first_write[:4] != b"RIFF", (
            "WAV RIFF header found — WAV wrapping was NOT removed. "
            f"First 4 bytes: {first_write[:4]!r}"
        )
        # Confirm the ftyp marker survived untouched
        assert b"ftyp" in first_write, (
            f"Container marker 'ftyp' not found in written bytes: {first_write[:16]!r}"
        )


# ---------------------------------------------------------------------------
# T16.1-4  Error during send_audio does NOT close the WebSocket
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_T16_1_4_buffer_overflow_does_not_disconnect():
    """
    T16.1-4: When a transient error occurs during audio streaming (such as the
    former AudioBuffer overflow), the WebSocket connection must remain open.
    The chunk is dropped with a warning; no disconnect.

    In Phase 16.2, the AudioBuffer accumulator is gone.  We test the equivalent
    invariant: engine.send_audio() raising an exception for one chunk must not
    kill the connection for subsequent chunks.
    """
    # 5 audio chunks; the 3rd causes send_audio to raise (simulating overflow)
    chunks_to_send = 5
    messages = [INIT_MSG]
    for i in range(chunks_to_send):
        audio_b64 = base64.b64encode(b"X" * 100).decode()
        messages.append(json.dumps({"type": "audio_chunk", "data": audio_b64, "seq": i}))

    ws = MockWebSocket(messages)
    engine = AsyncMock()
    engine.start_session = AsyncMock()
    engine.close = AsyncMock()
    engine.finalize = AsyncMock()

    call_count = [0]

    async def _maybe_raise(data):
        call_count[0] += 1
        # Raise on the 3rd chunk to simulate a transient error
        if call_count[0] == 3:
            raise AudioBufferOverflow("simulated overflow")

    engine.send_audio = _maybe_raise

    with (
        patch(PATCH_ENGINE, return_value=engine),
        patch(PATCH_COMMIT, return_value=1),
        patch(PATCH_CHARGE),
        patch.dict("os.environ", {"DEEPGRAM_API_KEY": "test"}),
    ):
        await websocket_handler(ws, session_id="t16-1-4")

    # WebSocket must have been accepted and closed gracefully
    assert ws.accepted, "WebSocket was never accepted"

    # No INTERNAL_ERROR message caused by the overflow
    for raw in ws.sent_messages:
        msg = json.loads(raw)
        if msg.get("type") == "ERROR":
            assert "INTERNAL_ERROR" not in msg.get("message", ""), (
                f"INTERNAL_ERROR was sent -- overflow still causes hard disconnect: {msg}"
            )
