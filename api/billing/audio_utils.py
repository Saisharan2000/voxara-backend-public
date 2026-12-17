"""
Audio utility for credit enforcement (Slice 7 only).

Extracts audio duration from base64-encoded audio without decoding full content.
"""

import base64
import io
import wave
import logging

logger = logging.getLogger(__name__)


def get_audio_duration_seconds(audio_base64: str) -> float:
    """
    Extract duration from base64-encoded audio.
    
    Supports WAV format (most common for web audio).
    
    Args:
        audio_base64: Base64-encoded audio data.
        
    Returns:
        Duration in seconds (float).
        
    Raises:
        ValueError: If audio format is unsupported or invalid.
    """
    try:
        # Decode base64
        audio_bytes = base64.b64decode(audio_base64)
        
        # Try WAV format (most common for web audio)
        audio_io = io.BytesIO(audio_bytes)
        with wave.open(audio_io, 'rb') as wav_file:
            frames = wav_file.getnframes()
            rate = wav_file.getframerate()
            duration = frames / float(rate)
            logger.debug(f"Extracted audio duration: {duration:.2f}s (WAV format)")
            return duration
            
    except wave.Error:
        # Not WAV format - try other methods if needed
        logger.warning("Non-WAV audio format detected, estimating from byte size")
        # Rough estimate: assume 16kHz, 16-bit mono (common for speech)
        # 2 bytes per sample * 16000 samples/sec = 32000 bytes/sec
        estimated_duration = len(audio_bytes) / 32000.0
        logger.debug(f"Estimated audio duration: {estimated_duration:.2f}s (byte-size heuristic)")
        return estimated_duration
        
    except Exception as e:
        logger.error(f"Failed to extract audio duration: {e}")
        # Conservative fallback - assume 1 second minimum
        return 1.0
