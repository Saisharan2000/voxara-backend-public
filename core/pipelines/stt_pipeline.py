"""
STT Pipeline (formerly Slice 1).

Audio → STT → Post-Processing pipeline.

What this pipeline is responsible for (and nothing more):
- Given an audio input → produce a clean, deterministic transcript
- No storage, no agents, no editing, no streaming

What this pipeline explicitly does NOT do:
❌ No WebSockets
❌ No transcript persistence
❌ No editing
❌ No routing
❌ No datasets at runtime
❌ No orchestration frameworks
❌ No business logic
"""
import time
from dataclasses import dataclass
from ..audio.interface import AudioIngestionService
from ..stt.interface import STTEngine
from ..postprocess.interface import PostProcessor, PostProcessResult


@dataclass
class PipelineMetrics:
    """Performance metrics for pipeline execution."""
    audio_validation_time: float
    stt_time: float
    postprocess_time: float
    total_time: float
    postprocess_ratio: float  # Postprocess time as % of STT time


def transcribe_audio(
    audio_path: str,
    audio_ingestion: AudioIngestionService,
    stt_engine: STTEngine,
    post_processor: PostProcessor
) -> tuple[PostProcessResult, PipelineMetrics]:
    """
    STT pipeline orchestrator: Audio → STT → Post-Processing.
    
    This is NOT an API.
    This is NOT a worker.
    This is NOT persistent.
    It's a pure pipeline.
    
    Timing uses time.perf_counter() for accuracy.
    Enforces PERFORMANCE_BENCHMARKS.md.
    
    Args:
        audio_path: Path to audio file
        audio_ingestion: Audio validation service
        stt_engine: STT engine instance
        post_processor: Post-processing pipeline
        
    Returns:
        tuple: (PostProcessResult, PipelineMetrics)
    """
    pipeline_start = time.perf_counter()
    
    # Step 1: Validate audio
    audio_start = time.perf_counter()
    audio = audio_ingestion.validate(audio_path)
    audio_duration = time.perf_counter() - audio_start
    print(f"[Pipeline] Audio validation: {audio_duration:.3f}s")
    print(f"[Pipeline] Audio metadata: {audio.duration_seconds}s @ {audio.sample_rate}Hz")
    
    # Step 2: Transcribe
    stt_start = time.perf_counter()
    raw = stt_engine.transcribe(audio.path)
    stt_duration = time.perf_counter() - stt_start
    print(f"[Pipeline] STT: {stt_duration:.3f}s")
    print(f"[Pipeline] Transcribed: {len(raw.text)} chars, confidence={raw.confidence:.2f}")
    
    # Step 3: Post-process
    postprocess_start = time.perf_counter()
    final = post_processor.process(raw.text, raw.language)
    postprocess_duration = time.perf_counter() - postprocess_start
    print(f"[Pipeline] Post-processing: {postprocess_duration:.3f}s")
    print(f"[Pipeline] Applied rules: {', '.join(final.applied_rules) if final.applied_rules else 'none'}")
    
    # Total timing
    pipeline_duration = time.perf_counter() - pipeline_start
    print(f"[Pipeline] Total: {pipeline_duration:.3f}s")
    
    # Performance check: Post-processing should be ≤ 10% of STT time
    postprocess_ratio = (postprocess_duration / stt_duration * 100) if stt_duration > 0 else 0
    print(f"[Pipeline] Post-processing ratio: {postprocess_ratio:.1f}% of STT time")
    
    metrics = PipelineMetrics(
        audio_validation_time=audio_duration,
        stt_time=stt_duration,
        postprocess_time=postprocess_duration,
        total_time=pipeline_duration,
        postprocess_ratio=postprocess_ratio
    )
    
    return final, metrics
