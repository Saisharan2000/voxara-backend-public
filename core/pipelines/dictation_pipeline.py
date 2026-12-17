"""
Dictation pipeline: Audio → STT → Postprocess → Transcript creation.

This is glue code only - no logic, no decisions, no state.

Rules:
- Uses Slice 1 & Slice 2 as black boxes
- No business logic
- No conditionals
- No state beyond this call
- No editing operations
- No agents
- No storage
"""
from ..pipelines.stt_pipeline import transcribe_audio, PipelineMetrics
from ..transcript.service import InMemoryTranscriptService
from ..transcript.models import Transcript
from ..audio.interface import AudioIngestionService
from ..stt.interface import STTEngine
from ..postprocess.interface import PostProcessor


def dictation_from_audio(
    audio_path: str,
    audio_ingestion: AudioIngestionService,
    stt_engine: STTEngine,
    post_processor: PostProcessor
) -> tuple[Transcript, PipelineMetrics]:
    """
    Dictation-only pipeline:
    Audio → STT → Postprocess → Transcript creation
    
    This function:
    ✅ Calls Slice 1 pipeline
    ✅ Calls TranscriptService.create_from_text()
    ✅ Returns a Transcript object
    
    This function does NOT:
    ❌ Modify Slice 1
    ❌ Modify Slice 2
    ❌ Add business logic
    ❌ Add edit operations
    ❌ Add agents
    ❌ Store transcripts
    ❌ Make decisions
    
    Args:
        audio_path: Path to audio file
        audio_ingestion: Audio validation service
        stt_engine: STT engine instance
        post_processor: Post-processing pipeline
        
    Returns:
        tuple: (Transcript, PipelineMetrics)
    """
    # Slice 1: audio → processed text
    slice1_result, metrics = transcribe_audio(
        audio_path,
        audio_ingestion,
        stt_engine,
        post_processor
    )
    
    # Slice 2: text → transcript
    transcript_service = InMemoryTranscriptService()
    transcript = transcript_service.create_from_text(slice1_result.text)
    
    return transcript, metrics
