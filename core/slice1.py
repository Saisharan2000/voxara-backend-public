"""
Slice 1: Audio → STT → Post-Processing

Pure pipeline orchestration.

What Slice 1 is responsible for (and nothing more):
- Given an audio input → produce a clean, deterministic transcript
- No storage, no agents, no editing, no streaming

What Slice 1 explicitly does NOT do:
❌ No WebSockets
❌ No transcript persistence
❌ No editing
❌ No routing
❌ No datasets at runtime
❌ No orchestration frameworks
❌ No business logic
"""
import time
from .audio.interface import AudioIngestionService
from .stt.interface import STTEngine
from .postprocess.interface import PostProcessor, PostProcessResult


def transcribe_audio(
    audio_path: str,
    audio_ingestion: AudioIngestionService,
    stt_engine: STTEngine,
    post_processor: PostProcessor
) -> PostProcessResult:
    """
    Slice 1 orchestrator: Audio → STT → Post-Processing.
    
    This is NOT an API.
    This is NOT a worker.
    This is NOT persistent.
    It's a pure pipeline.
    
    Args:
        audio_path: Path to audio file
        audio_ingestion: Audio validation service
        stt_engine: STT engine instance
        post_processor: Post-processing pipeline
        
    Returns:
        PostProcessResult: Final cleaned transcript
    """
    start_time = time.time()
    
    # Step 1: Validate audio
    audio = audio_ingestion.validate(audio_path)
    print(f"[Slice1] Audio validated: {audio.duration_seconds}s @ {audio.sample_rate}Hz")
    
    # Step 2: Transcribe
    raw = stt_engine.transcribe(audio.path)
    print(f"[Slice1] Transcribed: {len(raw.text)} chars, confidence={raw.confidence:.2f}")
    
    # Step 3: Post-process
    final = post_processor.process(raw.text, raw.language)
    print(f"[Slice1] Applied rules: {', '.join(final.applied_rules)}")
    
    elapsed = time.time() - start_time
    print(f"[Slice1] Total pipeline time: {elapsed:.2f}s")
    
    return final
