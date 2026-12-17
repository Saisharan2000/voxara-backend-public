# Slice 3B - FROZEN

**Status:** ✅ FROZEN - Rule-based utterance router

## Purpose

Deterministically classify post-processed utterances into intents.

**Router does:** Classification only
**Router does NOT:** Execution, state management, side effects

## Intent Taxonomy (LOCKED)

Five canonical intents, stable foundation:

1. **DICTATION** - User dictating content (default)
2. **EDIT_COMMAND** - Commanding edits to existing text
3. **KNOWLEDGE_QUERY** - Asking questions or seeking info
4. **APP_COMMAND** - Controlling the application
5. **UNKNOWN** - Cannot determine with confidence

This taxonomy is **frozen**. Everything else depends on it.

## Precedence Order (LOCKED)

Classification follows strict precedence:

1. **APP_COMMAND** (highest) - "undo" must not be misclassified
2. **EDIT_COMMAND** (requires active transcript)
3. **KNOWLEDGE_QUERY**
4. **DICTATION** (default fallback)
5. **UNKNOWN** (too short/ambiguous)

This order is **non-negotiable**.

## Classification Strategy

**V2 SAFE MODE - Rule-based heuristics:**

✅ **What we did:**
- Pattern matching on keyword sets
- Question structure detection
- Confidence scoring (honest, not faked)
- Signal emission for debugging
- Deterministic (same input → same output)
- Conservative (prefers UNKNOWN over guessing)

🚫 **What we did NOT do (yet):**
- No LLM classification
- No embeddings
- No probabilistic ML
- No datasets at runtime
- No learning

LLMs can be added later after this proves stable.

## Confidence Scale

Simple & honest:
- **0.9** → Clear app command
- **0.8** → Strong edit/query pattern
- **0.7** → Knowledge phrase match
- **0.6** → Default dictation
- **0.5** → No tokens
- **<0.5** → Too short/ambiguous (UNKNOWN)

Confidence reflects **router certainty**, not correctness.

## Output Contract

```python
@dataclass(frozen=True)
class UtteranceRoute:
    intent: UtteranceIntent
    confidence: float        # 0.0 – 1.0
    signals: list[str]       # Why we chose this
```

**Signals** explain decisions - never drop this field.

## Frozen Components

- `core/routing/intents.py` - Intent enum (5 intents)
- `core/routing/interface.py` - Router protocol and output contract
- `core/routing/rule_based_router.py` - Implementation

## Test Coverage

All tests passing:
- ✅ DICTATION intent (5 tests)
- ✅ EDIT_COMMAND intent (8 tests)
- ✅ KNOWLEDGE_QUERY intent (7 tests)
- ✅ APP_COMMAND intent (7 tests)
- ✅ UNKNOWN intent (6 tests)
- ✅ Determinism validation (4 tests)

## Keyword Sets (Conservative)

**APP_COMMAND:** undo, redo, export, save, start, stop, pause, resume, switch, mode

**EDIT_COMMAND:** delete, remove, replace, change, rewrite, insert, fix, correct, edit

**KNOWLEDGE_QUERY:** what, why, how, when, where, who, explain, summarize, search, find

Lists are deliberately small and conservative.

## Key Design Wins

1. **No accidental edits** - EDIT requires active transcript flag
2. **No hallucinations** - Rule-based, deterministic
3. **Predictable UX** - Same input always same output
4. **Debuggable** - Signals explain every decision
5. **Evolvable** - Can add ML later without breaking contracts

## Forbidden Changes

🛑 **No execution logic**
🛑 **No LLMs/embeddings** (yet)
🛑 **No state storage**
🛑 **No learning at runtime**
🛑 **No precedence changes**
🛑 **No intent additions** (taxonomy locked)

This router is now a **stable classifier**.

## Dependencies

- **Depends on:** Nothing (pure classification)
- **Depended on by:** Future execution layer (Slice 4)

## Complete System Path

```
Audio
  ↓
Slice 1: STT + Postprocess        [FROZEN]
  ↓
Slice 2: Transcript State         [FROZEN]
  ↓
Slice 3A: Dictation Wiring        [FROZEN]
  ↓
Slice 3B: Utterance Router        [FROZEN]
```

**Safe, enterprise-grade foundation complete.**

## Why This Design Works

Most AI apps skip intent classification discipline:
- They let LLMs guess actions
- They allow execution without routing
- They have unpredictable behavior
- They create debugging nightmares

We did it correctly:
- Separate routing from execution
- Deterministic classification
- Explicit confidence and signals
- Conservative fallback to UNKNOWN
- Testable, measurable, debuggable

This prevents the chaos that plagued v1.

## Next Phase

With Slice 1 + 2 + 3A + 3B frozen, ready for:
- ⏳ Execution layer (Slice 4)
- ⏳ REST API layer
- ⏳ WebSocket streaming
- ⏳ Persistence layer

**Do NOT start those until validation complete.**
