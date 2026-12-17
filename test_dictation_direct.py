"""
Direct internal test for dictation pipeline.

Tests the dictation service directly without HTTP layer.
This isolates the transcription flow from auth/session issues.
"""

import os
import sys
import base64
import struct
import wave
import io
from pathlib import Path
from uuid import UUID

# Add backend_v2 to path
sys.path.insert(0, str(Path(__file__).parent))

# Set environment variables from .env
from dotenv import load_dotenv
load_dotenv()

from api.billing.dictation_service import CreditEnforcedDictationService
from core.transcript.service import InMemoryTranscriptService

TEST_USER_ID = UUID("00000000-0000-0000-0000-000000000000")


def create_dummy_wav_audio(duration_seconds=2.0, sample_rate=16000):
    """Create a dummy WAV audio file in base64 format."""
    num_samples = int(duration_seconds * sample_rate)
    audio_data = struct.pack('<' + 'h' * num_samples, *([0] * num_samples))
    
    wav_io = io.BytesIO()
    with wave.open(wav_io, 'wb') as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_data)
    
    wav_bytes = wav_io.getvalue()
    audio_base64 = base64.b64encode(wav_bytes).decode('utf-8')
    
    print(f"✅ Created dummy WAV: {duration_seconds}s, {sample_rate}Hz, {len(wav_bytes)} bytes")
    return audio_base64


def test_dictation_service_direct():
    """Test dictation service directly (bypasses HTTP/auth)."""
    print("\n" + "="*60)
    print("[TEST] DIRECT DICTATION SERVICE TEST")
    print("="*60)
    print("Testing: CreditEnforcedDictationService.transcribe_with_credits()")
    print(f"User ID: {TEST_USER_ID}")
    
    # Step 1: Create dummy audio
    print("\n[1/3] Creating dummy audio...")
    audio_base64 = create_dummy_wav_audio(duration_seconds=2.0)
    
    # Step 2: Create transcript service (required by dictation)
    print("\n[2/3] Initializing transcript service...")
    transcript_service = InMemoryTranscriptService()
    print("✅ Transcript service ready")
    
    # Step 3: Call dictation service
    print("\n[3/3] Calling dictation service...")
    try:
        transcript, metrics = CreditEnforcedDictationService.transcribe_with_credits(
            audio_base64=audio_base64,
            user_id=TEST_USER_ID,
            transcript_service=transcript_service,
            related_id=None
        )
        
        print("\n" + "="*60)
        print("[SUCCESS] TRANSCRIPTION SUCCESSFUL")
        print("="*60)
        print(f"\n[Transcript Details:")
        print(f"   Transcript ID: {transcript.transcript_id}")
        print(f"   Segments count: {len(transcript.segments)}")
        print(f"   Version: {transcript.version}")
        print(f"   Created: {transcript.created_at}")
        print(f"   Updated: {transcript.updated_at}")
        
        # Print first segment as sample
        if transcript.segments:
            first_seg = transcript.segments[0]
            print(f"\n[First Segment:")
            print(f"   Segment ID: {first_seg.segment_id}")
            print(f"   Text: {first_seg.text}")
            print(f"   Time: {first_seg.start_time}s - {first_seg.end_time}s")
        
        print(f"\n[Pipeline Metrics:")
        print(f"   Audio validation: {metrics.audio_validation_time}s")
        print(f"   STT time: {metrics.stt_time}s")
        print(f"   Postprocess time: {metrics.postprocess_time}s")
        print(f"   Total time: {metrics.total_time}s")
        print(f"   Postprocess ratio: {metrics.postprocess_ratio:.1f}%")
        
        return True
        
    except Exception as e:
        print("\n" + "="*60)
        print("[FAILED] TRANSCRIPTION FAILED")
        print("="*60)
        print(f"\nError type: {type(e).__name__}")
        print(f"Error message: {str(e)}")
        
        # Print full traceback
        import traceback
        print("\nFull traceback:")
        traceback.print_exc()
        
        return False


if __name__ == "__main__":
    print("\n" + "="*60)
    print("DICTATION PIPELINE - DIRECT TEST")
    print("="*60)
    print("\nThis test bypasses HTTP/auth layers and tests:")
    print("  • Audio ingestion (stub)")
    print("  • STT engine (stub)")
    print("  • Post-processing (real)")
    print("  • Transcript creation (real)")
    print("  • Credit enforcement (real)")
    
    success = test_dictation_service_direct()
    
    if success:
        print("\n[SUCCESS] All tests passed - dictation pipeline working!")
        sys.exit(0)
    else:
        print("\n[FAILED] Test failed - see errors above")
        sys.exit(1)
