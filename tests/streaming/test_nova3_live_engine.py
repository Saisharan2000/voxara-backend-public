"""
Phase 16.2 tests for Nova3LiveEngine.

T16.2-1  Constructor leaves connection and keepalive task as None.
T16.2-2  start_session creates a DG connection, registers handlers, calls start().
T16.2-3  send_audio forwards raw bytes to the connection.
T16.2-4  finalize calls connection.finalize().
T16.2-5  close() cancels keepalive task and calls connection.finish().
T16.2-6  _on_transcript(is_final=False) calls on_partial.
T16.2-7  _on_transcript(is_final=True, speech_final=True) calls on_final(from_finalize=False).
T16.2-8  _on_transcript(is_final=True, from_finalize=True) calls on_final(from_finalize=True).
T16.2-9  _on_utterance_end with pending text calls on_final(from_finalize=True).
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_transcript_result(
    *,
    text: str = "hello world",
    is_final: bool = False,
    speech_final: bool = False,
    from_finalize: bool = False,
    words: list | None = None,
):
    """Build a minimal fake Deepgram Transcript result object."""
    alt = MagicMock()
    alt.transcript = text
    alt.words = words or []

    channel = MagicMock()
    channel.alternatives = [alt]

    result = MagicMock()
    result.channel = channel
    result.is_final = is_final
    result.speech_final = speech_final
    result.from_finalize = from_finalize
    return result


def _build_mock_connection():
    """Return an AsyncMock DG connection that passes start() == True."""
    conn = AsyncMock()
    conn.start = AsyncMock(return_value=True)
    conn.send = AsyncMock()
    conn.finalize = AsyncMock()
    conn.finish = AsyncMock()
    conn.keep_alive = AsyncMock()
    conn.is_connected = AsyncMock(return_value=True)
    conn.on = MagicMock()  # sync — just registers callbacks
    return conn


def _build_engine(conn):
    """Create an engine with a fake Deepgram client wired to *conn*."""
    from core.stt.nova3_live_engine import Nova3LiveEngine

    engine = Nova3LiveEngine("test-api-key")

    # Patch the asyncwebsocket factory so start_session uses our mock.
    mock_v = MagicMock(return_value=conn)
    mock_asyncwebsocket = MagicMock()
    mock_asyncwebsocket.v = mock_v
    mock_listen = MagicMock()
    mock_listen.asyncwebsocket = mock_asyncwebsocket
    engine._client = MagicMock()
    engine._client.listen = mock_listen

    return engine


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestNova3LiveEngineConstructor:
    """T16.2-1"""

    def test_initial_state(self):
        from core.stt.nova3_live_engine import Nova3LiveEngine

        with patch("core.stt.nova3_live_engine.DeepgramClient"):
            engine = Nova3LiveEngine("key")

        assert engine._connection is None
        assert engine._keepalive_task is None
        assert engine._session_id is None
        assert engine._total_audio_bytes == 0


class TestStartSession:
    """T16.2-2"""

    @pytest.mark.asyncio
    async def test_start_session_opens_connection(self):
        conn = _build_mock_connection()
        engine = _build_engine(conn)

        on_partial = AsyncMock()
        on_final = AsyncMock()

        await engine.start_session("sess-1", on_partial, on_final)

        # connection.start() must have been called once
        conn.start.assert_called_once()
        # on() must have been called 4 times (Transcript, UtteranceEnd, Error, Close)
        assert conn.on.call_count == 4
        assert engine._session_id == "sess-1"

    @pytest.mark.asyncio
    async def test_start_session_raises_on_dg_failure(self):
        from core.stt.nova3_live_engine import Nova3LiveEngineError

        conn = _build_mock_connection()
        conn.start = AsyncMock(return_value=False)  # DG refuses connection
        engine = _build_engine(conn)

        with pytest.raises(Nova3LiveEngineError, match="failed to start"):
            await engine.start_session("sess-fail", AsyncMock(), AsyncMock())


class TestSendAudio:
    """T16.2-3"""

    @pytest.mark.asyncio
    async def test_send_audio_forwards_bytes(self):
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        payload = b"fake-aac-bytes"
        await engine.send_audio(payload)

        conn.send.assert_called_once_with(payload)
        assert engine._total_audio_bytes == len(payload)

    @pytest.mark.asyncio
    async def test_send_audio_discards_when_not_connected(self):
        conn = _build_mock_connection()
        conn.is_connected = AsyncMock(return_value=False)
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        await engine.send_audio(b"data")

        conn.send.assert_not_called()


class TestFinalize:
    """T16.2-4"""

    @pytest.mark.asyncio
    async def test_finalize_calls_dg_finalize(self):
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        await engine.finalize()

        conn.finalize.assert_called_once()

    @pytest.mark.asyncio
    async def test_finalize_noop_when_not_connected(self):
        conn = _build_mock_connection()
        conn.is_connected = AsyncMock(return_value=False)
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        await engine.finalize()

        conn.finalize.assert_not_called()


class TestClose:
    """T16.2-5"""

    @pytest.mark.asyncio
    async def test_close_cancels_keepalive_and_calls_finish(self):
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        # Keep-alive task should be running
        assert engine._keepalive_task is not None

        await engine.close()

        conn.finish.assert_called_once()
        assert engine._connection is None

    @pytest.mark.asyncio
    async def test_close_is_idempotent(self):
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        await engine.start_session("sess-1", AsyncMock(), AsyncMock())

        await engine.close()
        await engine.close()  # second call must not raise

        assert engine._connection is None


class TestOnTranscript:
    """T16.2-6, T16.2-7, T16.2-8"""

    @pytest.mark.asyncio
    async def test_interim_calls_on_partial(self):
        """T16.2-6: is_final=False -> on_partial(text)"""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        result = _make_transcript_result(
            text="hello", is_final=False, speech_final=False
        )
        await engine._on_transcript(conn, result)

        on_partial.assert_called_once_with("hello")
        on_final.assert_not_called()

    @pytest.mark.asyncio
    async def test_speech_final_calls_on_final_not_from_finalize(self):
        """T16.2-7: is_final=True + speech_final=True -> on_final(from_finalize=False)"""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        result = _make_transcript_result(
            text="hello world", is_final=True, speech_final=True, from_finalize=False
        )
        await engine._on_transcript(conn, result)

        on_final.assert_called_once_with("hello world", [], from_finalize=False)

    @pytest.mark.asyncio
    async def test_from_finalize_calls_on_final_with_flag(self):
        """T16.2-8: is_final=True + from_finalize=True -> on_final(from_finalize=True)"""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        result = _make_transcript_result(
            text="last words", is_final=True, speech_final=False, from_finalize=True
        )
        await engine._on_transcript(conn, result)

        on_final.assert_called_once_with("last words", [], from_finalize=True)

    @pytest.mark.asyncio
    async def test_empty_transcript_is_ignored(self):
        """Empty transcript must not trigger any callback."""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        result = _make_transcript_result(text="", is_final=True, speech_final=True)
        await engine._on_transcript(conn, result)

        on_partial.assert_not_called()
        on_final.assert_not_called()


class TestOnUtteranceEnd:
    """T16.2-9"""

    @pytest.mark.asyncio
    async def test_utterance_end_with_pending_text(self):
        """T16.2-9: UtteranceEnd with buffered text fires on_final(from_finalize=True)."""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        # Simulate an is_final result that did NOT set speech_final (common mid-stream)
        result = _make_transcript_result(
            text="pending text", is_final=True, speech_final=False, from_finalize=False
        )
        await engine._on_transcript(conn, result)

        # Now UtteranceEnd fires
        await engine._on_utterance_end(conn, MagicMock())

        # on_final must have been called exactly once with the buffered text
        on_final.assert_called_once_with("pending text", [], from_finalize=True)

    @pytest.mark.asyncio
    async def test_utterance_end_noop_when_final_already_sent(self):
        """UtteranceEnd must not double-fire on_final."""
        conn = _build_mock_connection()
        engine = _build_engine(conn)
        on_partial = AsyncMock()
        on_final = AsyncMock()
        await engine.start_session("sess-1", on_partial, on_final)

        # Trigger a speech_final (sets _final_sent=True)
        result = _make_transcript_result(
            text="hello", is_final=True, speech_final=True
        )
        await engine._on_transcript(conn, result)
        on_final.reset_mock()  # clear the first call

        # Now UtteranceEnd fires — should be a no-op
        await engine._on_utterance_end(conn, MagicMock())

        on_final.assert_not_called()
