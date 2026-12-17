# Utterance Router (Slice 3B)

Intent classification for spoken utterances.

## Purpose

Given spoken text (already transcribed & post-processed), classify what the user intends to do, and **nothing else**.

The router:
- ✅ Does classify
- ❌ Does NOT execute
- ❌ Does NOT edit
- ❌ Does NOT answer
- ❌ Does NOT mutate state

It only answers: **"What kind of utterance is this?"**

## Intent Taxonomy

Five canonical intents (LOCKED):

1. **DICTATION** - User dictating content
2. **EDIT_COMMAND** - Commanding edits to existing text
3. **KNOWLEDGE_QUERY** - Asking questions or seeking info
4. **APP_COMMAND** - Controlling the application
5. **UNKNOWN** - Cannot determine with confidence

## Classification Strategy

**V2 SAFE MODE** - Rule-based heuristics only:

🚫 **NOT doing (yet):**
- No LLM classification
- No embeddings
- No probabilistic magic
- No datasets at runtime

✅ **ARE doing:**
- Rule-based + pattern-based
- Deliberately conservative
- Deterministic
- Testable
- Debuggable
- No hallucinations

LLMs can be added after this is stable.

## Confidence Scoring

Simple & honest scale:
- **0.9** → Clear command
- **0.7** → Strong pattern match
- **0.5** → Weak but plausible
- **<0.5** → UNKNOWN

Confidence reflects router certainty, not correctness.

## Output Contract

```python
@dataclass(frozen=True)
class UtteranceRoute:
    intent: UtteranceIntent
    confidence: float        # 0.0 – 1.0
    signals: list[str]       # Why we chose this
```

**Signals** are critical for:
- Debugging
- Analytics
- Future training
- Explaining decisions

Never drop this field.

## Intent Heuristics

### DICTATION (Default)
- No command verbs detected
- Sentence looks like content, not instruction

### EDIT_COMMAND
Keywords: delete, remove, replace, change, rewrite, insert, fix
Examples:
- "Delete the last sentence"
- "Rewrite this more formally"

### KNOWLEDGE_QUERY
Patterns: what/why/how, explain, summarize, find, search
Examples:
- "What did I say about contracts?"
- "Summarize the meeting"

### APP_COMMAND
Keywords: undo, redo, export, switch mode, start, stop
Examples:
- "Undo that"
- "Export this transcript"

### UNKNOWN
Returned when:
- Conflicting signals
- Low confidence
- Too short/ambiguous

This is intentional safety, not failure.

## What This Router Does NOT Do

❌ Modify transcripts
❌ Call TranscriptService
❌ Perform edits
❌ Query knowledge
❌ Call LLMs
❌ Store history
❌ Trigger side effects

**If it acts, it's wrong.**

## Why This Design Works

This approach:
- Prevents accidental edits
- Prevents hallucinated actions
- Keeps UX predictable
- Allows later ML upgrades
- Keeps Copilot under control

Most AI apps skip this discipline and regret it.

## Dependencies

- **Depends on:** Nothing (pure classification)
- **Depended on by:** Future execution layer

## Status

Design phase - contracts locked, implementation pending.
