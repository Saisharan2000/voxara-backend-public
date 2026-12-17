# Slice 3A - FROZEN

**Status:** ✅ FROZEN - Dictation-only wiring

## Purpose

Thin glue layer connecting Slice 1 → Slice 2 for dictation use case.

```
Audio
  ↓
Slice 1 (STT + Postprocess)  [FROZEN]
  ↓
Slice 2 (Transcript State)   [FROZEN]
  ↓
Dictation Pipeline (this)    [FROZEN]
```

## Dependencies

- **Depends on:** Slice 1 (frozen), Slice 2 (frozen)
- **Depended on by:** Future slices (REST API, streaming, etc.)

## What This Wiring Does

✅ Calls Slice 1 pipeline (transcribe_audio)
✅ Calls Slice 2 service (create_from_text)
✅ Returns Transcript object
✅ Passes through metrics from Slice 1

## What This Wiring Does NOT Do

❌ No business logic
❌ No conditionals or branching
❌ No state management
❌ No edit operations
❌ No agents or AI logic
❌ No persistence
❌ No routing decisions

## Forbidden Changes

🛑 **No logic additions**
🛑 **No branching (if/else)**
🛑 **No state beyond function call**
🛑 **No modifications to Slice 1 or Slice 2**
🛑 **No feature creep**

This is a **pure glue function** - keep it that way.

## Implementation

Single file: `core/pipelines/dictation_pipeline.py`
Single function: `dictation_from_audio()`

## Test Coverage

Integration test validates:
- ✅ Audio → Transcript end-to-end
- ✅ Metrics pass-through
- ✅ Initial version creation

## Architectural Significance

This is the **first complete vertical path** in the system:
- Audio input
- Processing (deterministic, frozen)
- State creation (versioned, frozen)
- Clean output

Everything else (editing, routing, REST, streaming) builds on this foundation safely.

## Next Steps (After This Freeze)

With Slice 1 + 2 + 3A frozen:
- ⏳ Utterance routing (if needed)
- ⏳ Editing agent integration
- ⏳ REST API layer
- ⏳ WebSocket streaming
- ⏳ Persistence layer

**Do NOT start those until this freeze is validated.**
