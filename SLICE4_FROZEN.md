# Slice 4 - FROZEN

**Status:** ✅ FROZEN - Editing agent (plan-only, safe by construction)

## ⚠️ Critical Slice - Handle with Extreme Care

**If done wrong:**
- ❌ Transcripts get silently corrupted
- ❌ Users lose trust
- ❌ AI hallucinates edits
- ❌ Undo/redo becomes meaningless

**Done right:**
- ✅ Everything downstream is safe
- ✅ Voice editing feels magical
- ✅ Enterprise users trust it
- ✅ Edits are auditable

**We designed it so it cannot cause damage by construction.**

---

## 1️⃣ Purpose (LOCKED)

**Given:**
- EDIT_COMMAND utterance (from Slice 3B)
- Current transcript (read-only)
- Router signals (for debugging)

**Produce:**
- Structured Edit Plan
- OR explicit EditPlanFailure

**Critical Separation:**
```
Slice 4 PROPOSES (generates plans)
     ↓
Slice 2 APPLIES (mutates transcripts)
```

This separation is **non-negotiable**.

---

## 2️⃣ Implementation

**File:** [rule_based_agent.py](core/agents/editing/rule_based_agent.py)

**Public surface:**
```python
class RuleBasedEditingAgent:
    def generate_plan(
        utterance_text: str,
        transcript: Transcript,
        router_signals: list[str]
    ) -> Union[EditPlan, EditPlanFailure]
```

**Single method. No side effects. No state.**

---

## 3️⃣ Supported Operations

### DELETE
- **Trigger:** "delete", "remove"
- **Target:** Last segment only (for now)
- **Example:** "Delete the last sentence" → DELETE seg_3

### REPLACE
- **Trigger:** "replace", "change"
- **Pattern:** "replace X with Y" or "change X to Y"
- **Target:** Last segment only (for now)
- **Example:** "Replace this with new text" → REPLACE seg_2 with "new text"

### INSERT
- **Trigger:** "insert", "add"
- **Position:** AFTER last segment (for now)
- **Example:** "Insert heading" → INSERT "heading" AFTER seg_1

**Current limitations (by design):**
- ❌ No multi-segment operations
- ❌ No semantic search yet
- ❌ No "this/that" resolution yet
- ❌ No REWRITE yet
- ❌ No MERGE/SPLIT yet

---

## 4️⃣ Safety Guarantees

✅ **Deterministic**
- Same input → same output always
- No randomness, no learning

✅ **Explicit failures**
- Returns EditPlanFailure when ambiguous
- Never guesses, never hallucinates

✅ **No transcript mutation**
- Plans only, never applies
- Read-only access to transcript

✅ **One operation per plan**
- No compound operations
- Clear, auditable intent

✅ **Rationale required**
- Every plan explains itself
- Debugging and analytics built-in

✅ **No silent failures**
- Always returns EditPlan or EditPlanFailure
- Never None, never unhandled exception

---

## 5️⃣ Failure Contract

```python
@dataclass(frozen=True)
class EditPlanFailure:
    reason: str
    needs_user_clarification: bool
```

**Example failures:**
- "Transcript is empty, nothing to delete" (needs_clarification=False)
- "Replace command missing replacement text" (needs_clarification=True)
- "Unable to safely infer edit operation" (needs_clarification=True)

**This prevents hallucinated edits.**

---

## 6️⃣ Test Coverage

All tests passing ✅

**DELETE plans:** 6 tests
- Delete last sentence
- Keyword variations
- Empty transcript handling
- Determinism validation

**REPLACE plans:** 7 tests
- Explicit replacement text
- "change" synonym support
- Missing text failure
- Text extraction accuracy

**INSERT plans:** 7 tests
- Explicit text insertion
- "add" synonym support
- Empty transcript handling
- Position correctness

**Failure cases:** 11 tests
- Ambiguous intent
- Empty transcript scenarios
- Missing required info
- Contract adherence
- No silent failures

**Total: 31 tests, 31 passed**

---

## 7️⃣ What Agent IS Allowed To Do

✅ Parse utterance text
✅ Inspect transcript segments (read-only)
✅ Choose operation type (DELETE/REPLACE/INSERT)
✅ Identify ONE target segment
✅ Extract relevant text
✅ Generate plan with rationale
✅ Fail explicitly on ambiguity

---

## 8️⃣ What Agent MUST NOT Do

❌ Modify transcript
❌ Apply edits
❌ Call TranscriptService (Slice 2)
❌ Guess missing information
❌ Perform multiple edits
❌ Rewrite content freely
❌ Call LLMs (yet - can be added as implementation detail)
❌ Store state
❌ Use fuzzy matching

**If user intent is unclear → return EditPlanFailure.**

---

## 9️⃣ Planning Rules (LOCKED)

### Rule A — One plan, one operation

**NOT ALLOWED:**
```
"Delete the last sentence and insert a heading"
```
→ Must return EditPlanFailure (multiple operations)

### Rule B — Explicit target or inferable target only

**Allowed:**
- "Delete the last sentence" → index-based (last segment)
- "Replace with X" → targets last segment

**Not allowed (yet):**
- "Delete the sentence about contracts" → semantic search not implemented
- "Fix that" → ambiguous target

### Rule C — Deterministic target resolution

Target resolution must be:
- ✅ Index-based (last segment, first segment)
- ✅ Exact match
- ✅ Unambiguous reference

❌ No fuzzy guessing yet.

---

## 🔟 Examples (Ground Truth)

### DELETE Plan
```python
# Input
utterance = "Delete the last sentence"
transcript = [seg_1, seg_2, seg_3]

# Output
EditPlan(
    operation="DELETE",
    target_segment_id="seg_3",
    position=None,
    text=None,
    rationale="User requested deletion of the last segment"
)
```

### REPLACE Plan
```python
# Input
utterance = "Replace this with quarterly revenue"
transcript = [seg_1, seg_2]

# Output
EditPlan(
    operation="REPLACE",
    target_segment_id="seg_2",
    position=None,
    text="quarterly revenue",
    rationale="User requested replacement of the last segment"
)
```

### INSERT Plan
```python
# Input
utterance = "Insert heading"
transcript = [seg_1]

# Output
EditPlan(
    operation="INSERT",
    target_segment_id="seg_1",
    position="AFTER",
    text="heading",
    rationale="User requested insertion after the last segment"
)
```

### Failure Case
```python
# Input
utterance = "Fix that"
transcript = [seg_1]

# Output
EditPlanFailure(
    reason="Unable to safely infer edit operation",
    needs_user_clarification=True
)
```

---

## 1️⃣1️⃣ Frozen Components

- `core/agents/editing/edit_plan.py` - Plan and failure contracts
- `core/agents/editing/interface.py` - EditingAgent protocol
- `core/agents/editing/rule_based_agent.py` - Implementation
- `tests/slice4/` - All test suites (31 tests)

---

## 1️⃣2️⃣ Integration with System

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
  ↓
Slice 4: Editing Agent            [FROZEN]
  ↓
(EditPlan validation)
  ↓
Slice 2: Apply Edit
  ↓
Updated Transcript
```

**Data flow:**
1. User speaks edit command
2. Slice 1 transcribes + post-processes
3. Slice 3B classifies as EDIT_COMMAND
4. Slice 4 generates EditPlan (or fails)
5. **Orchestrator validates plan**
6. Slice 2 applies edit if valid
7. User sees result

No slice calls another directly.

---

## 1️⃣3️⃣ Why This Design Works

**Most AI editors fail here:**
- They let LLMs apply edits directly
- They have unpredictable behavior
- They create debugging nightmares
- They lose user trust

**We did it correctly:**
- ✅ Separate planning from execution
- ✅ Deterministic classification
- ✅ Explicit confidence and rationale
- ✅ Conservative fallback to failure
- ✅ Testable, measurable, debuggable
- ✅ Auditable for enterprise

**This prevents the chaos that plagued v1.**

---

## 1️⃣4️⃣ Security Considerations

**Prompt injection prevention:**
- Agent does NOT execute code
- Agent does NOT access files
- Agent does NOT call external APIs
- Plans are data structures, not commands

**Worst case scenario:**
- Malicious input generates bad plan
- Plan gets rejected by orchestrator
- No transcript mutation
- User sees error message

**Safe by construction.**

---

## 1️⃣5️⃣ Forbidden Changes

🛑 **No auto-editing without plans**
🛑 **No LLM direct edits**
🛑 **No rewrite semantics (yet)**
🛑 **No learning at runtime**
🛑 **No state storage**
🛑 **No multi-operation plans**
🛑 **No fuzzy target resolution**
🛑 **No transcript mutation**

**Slice 4 stays plan-only forever.**

---

## 1️⃣6️⃣ Future Enhancements (After Validation)

Can be added WITHOUT breaking contract:

### V2 - Context-aware targeting
- "Delete this sentence" (with cursor context)
- "Replace that paragraph" (with selection)

### V3 - Semantic search
- "Delete the sentence about contracts"
- Uses embeddings, still deterministic

### V4 - LLM-enhanced parsing
- Better intent extraction
- Still generates same plan structure
- Still fails on ambiguity

### V5 - Multi-operation planning
- Plan multiple edits as batch
- Each still explicit and auditable
- Requires transaction support in Slice 2

**All evolvable without breaking frozen contract.**

---

## 1️⃣7️⃣ Dependencies

**Depends on:**
- Slice 2 models (Transcript, TranscriptSegment) - READ ONLY

**Depended on by:**
- Future orchestration layer (Slice 5)
- Future API layer (Slice 6)

**No circular dependencies.**

---

## 1️⃣8️⃣ Production-Safe Voice Editing Core

With Slices 1-4 frozen, we now have:

✅ **Audio → STT → Post-processing** (Slice 1)
✅ **Transcript state management** (Slice 2)
✅ **Dictation wiring** (Slice 3A)
✅ **Intent classification** (Slice 3B)
✅ **Edit plan generation** (Slice 4)

**This is enterprise-grade foundation.**

Next phases:
- ⏳ Orchestration layer (wires everything)
- ⏳ REST API layer
- ⏳ WebSocket streaming
- ⏳ Persistence layer

**Do NOT start those until validation complete.**

---

## 1️⃣9️⃣ Validation Checklist

Before using in production:

- ✅ All 31 tests passing
- ✅ Determinism validated
- ✅ Failure contract enforced
- ✅ No transcript mutation
- ✅ Rationale always present
- ✅ Integration with Slice 2 tested
- ⏳ Manual testing with real voice commands
- ⏳ Edge case validation
- ⏳ Performance benchmarking
- ⏳ Security audit

---

## 2️⃣0️⃣ Lessons Learned

1. **Planning before execution prevents hallucinations**
2. **Explicit failures build trust**
3. **Determinism enables debugging**
4. **Separation of concerns enables evolution**
5. **Conservative design prevents catastrophic failures**

**Most AI projects skip this discipline and pay the price later.**

---

**Slice 4 is now FROZEN. Do not modify.**

Safe, auditable, enterprise-grade voice editing. ✅
