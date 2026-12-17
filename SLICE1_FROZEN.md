# Slice 1 - FROZEN

**Status:** ✅ FROZEN - Do not modify

## Performance Requirements

All requirements validated and enforced by tests:

✅ **Determinism:** Same audio → same output every time
✅ **Post-processing ratio:** ≤ 10% of STT time
✅ **No side effects:** Pure pipeline, no mutations
✅ **Measurable timing:** All stages instrumented with `time.perf_counter()`
✅ **No variance:** Consistent performance across runs

## Frozen Components

- `core/audio/interface.py` - Audio validation contract
- `core/stt/interface.py` - STT engine contract
- `core/stt/nova2_engine.py` - Nova2 wrapper (stateless)
- `core/postprocess/interface.py` - Post-processing contract
- `core/postprocess/pipeline.py` - Pure transformations
- `core/pipelines/stt_pipeline.py` - Pipeline orchestrator

## Discipline

🛑 **No refactors**
🛑 **No "small improvements"**
🛑 **No Copilot tweaks**
🛑 **No optimizations**

Slice 1 is now a **trusted dependency** for all future slices.

## Metrics Exposed

Pipeline now returns `PipelineMetrics`:
- `audio_validation_time: float`
- `stt_time: float`
- `postprocess_time: float`
- `total_time: float`
- `postprocess_ratio: float` (% of STT time)

Use these for monitoring and assertions only - do not optimize.
