"""
nova2_engine.py — Batch/REST STT engine (uses Deepgram prerecorded API).

This is the stateless, file-based engine used by the REST /dictation route.
For real-time streaming, see core/stt/nova3_live_engine.py (listen.live).

Minimal, stateless wrapper for Deepgram Nova-3 (prerecorded).
"""
# NOTE:
# This engine is intentionally stateless.
# Do not add caching, retries, or persistence here.

import ssl
import time
from pathlib import Path
from deepgram import DeepgramClient, DeepgramClientOptions, PrerecordedOptions
from .interface import STTResult

# Number of times to retry on transient network/SSL errors before giving up.
_MAX_RETRIES = 3
# Seconds to wait between retries (simple linear backoff: attempt * _RETRY_DELAY).
_RETRY_DELAY = 2.0


class Nova2Engine:
    """
    Stateless Nova2 STT engine.
    
    Constraints:
    - Stateless class
    - No caching
    - No retries
    - No logging beyond timing
    - Return raw transcript only
    - No post-processing
    - Follow interface exactly
    """
    
    def __init__(self, api_key: str):
        """
        Initialize Nova2 engine.
        
        Args:
            api_key: Deepgram API key
        """
        # Set a generous HTTP timeout so the underlying httpx client does not
        # abort the SSL handshake on slow first-connection to Deepgram.
        config = DeepgramClientOptions(options={"timeout": 60})
        self._client = DeepgramClient(api_key, config)
    
    def transcribe(self, audio_path: str) -> STTResult:
        """
        Transcribe audio using Nova-3 prerecorded (batch REST).

        Args:
            audio_path: Path to MPEG-4/AAC audio file

        Returns:
            STTResult: Raw transcript with metadata

        Raises:
            Exception: If transcription fails after retries
        """
        start_time = time.perf_counter()
        
        # Read audio file
        audio_file = Path(audio_path)
        if not audio_file.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        
        with open(audio_file, "rb") as audio:
            buffer_data = audio.read()
        
        # Configure Nova-3 options.
        # MPEG-4/AAC container is auto-detected by Deepgram — do NOT set
        # encoding here; that would skip container parsing and misread the
        # M4A header as raw audio samples.
        options = PrerecordedOptions(
            model="nova-3",
            smart_format=True,
            language="en-US",
        )
        
        # Retry loop for transient network/SSL errors (e.g. handshake timeout).
        last_error: Exception = RuntimeError("No attempts made")
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                response = self._client.listen.rest.v("1").transcribe_file(
                    {"buffer": buffer_data},
                    options
                )
                break  # success — exit retry loop
            except (ssl.SSLError, OSError, TimeoutError) as exc:
                last_error = exc
                if attempt < _MAX_RETRIES:
                    print(f"[Nova2] Network error (attempt {attempt}/{_MAX_RETRIES}), "
                          f"retrying in {attempt * _RETRY_DELAY:.0f}s: {exc}")
                    time.sleep(attempt * _RETRY_DELAY)
                else:
                    raise RuntimeError(
                        f"Deepgram request failed after {_MAX_RETRIES} attempts: {exc}"
                    ) from exc
        
        # Extract result
        transcript = response.results.channels[0].alternatives[0].transcript
        confidence = response.results.channels[0].alternatives[0].confidence
        language = response.results.channels[0].detected_language or "en-US"
        
        elapsed = time.perf_counter() - start_time
        print(f"[Nova2] Transcribed in {elapsed:.2f}s")
        
        return STTResult(
            text=transcript,
            language=language,
            confidence=confidence
        )
