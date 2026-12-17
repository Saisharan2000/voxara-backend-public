# Slice 4 - Editing Agent (Design)

## ⚠️ Most Dangerous Slice in the System

If done wrong:
- ❌ Transcripts get silently corrupted
- ❌ Users lose trust
- ❌ AI hallucinates edits
- ❌ Undo/redo becomes meaningless

If done right:
- ✅ Everything downstream is safe
- ✅ Voice editing feels magical
- ✅ Enterprise users trust it
- ✅ Edits are auditable

**We design it so it cannot cause damage by construction.**

---

## 1️⃣ Purpose (LOCKED)

**Given:**
- EDIT_COMMAND utterance
- Current transcript

**Produce:**
- Structured Edit Plan

**❌ DO NOT:**
- Apply the edit
- Mutate transcript
- Decide if edit is allowed
- "Fix" user intent

**Critical Separation:**
```
Slice 4 PROPOSES
Slice 2 APPLIES
```

This is non-negotiable.

---

## 2️⃣ Architecture

```
backend_v2/
└── core/
    └── agents/
        └── editing/
            ├── interface.py       # EditingAgent protocol
            ├── edit_plan.py       # EditPlan & EditPlanFailure contracts
            └── README.md          # This file
```

**No imports from:**
- ❌ pipelines
- ❌ transcript service
- ❌ APIs
- ❌ storage

Read transcript models only.

---

## 3️⃣ Inputs (STRICT)

```python
def generate_plan(
    utterance_text: str,      # postprocessed user command
    transcript: Transcript,   # read-only
    router_signals: list[str] # from Slice 3B
) -> Union[EditPlan, EditPlanFailure]
```

**Why router_signals?**
- Debugging
- Explainability
- Confidence-aware planning later

---

## 4️⃣ Outputs (CRITICAL)

Agent must return **one of two things**:

✅ **Valid Edit Plan**
```python
EditPlan(
    operation="DELETE",
    target_segment_id="seg_42",
    position=None,
    text=None,
    rationale="User requested deletion of last segment"
)
```

OR

❌ **Explicit Failure**
```python
EditPlanFailure(
    reason="Ambiguous target reference",
    needs_user_clarification=True
)
```

**No silent failure. No guessing.**

---

## 5️⃣ Edit Plan Contract

Maps 1:1 to Slice 2 edit operations:

| Operation | Target | Position | Text | Rationale |
|-----------|--------|----------|------|-----------|
| INSERT    | ✅     | ✅       | ✅   | ✅        |
| DELETE    | ✅     | ❌       | ❌   | ✅        |
| REPLACE   | ✅     | ❌       | ✅   | ✅        |

**Current limitations (by design):**
- ❌ No REWRITE yet
- ❌ No MERGE/SPLIT yet
- ❌ No "magic"

Simple, explicit, safe.

---

## 6️⃣ Failure Contract (DO NOT SKIP)

Editing agent **must be allowed to fail**.

```python
@dataclass(frozen=True)
class EditPlanFailure:
    reason: str
    needs_user_clarification: bool
```

**Example failures:**
- "No target segment found"
- "Ambiguous edit request"
- "Transcript is empty"
- "Multiple operations requested"

**This prevents hallucinated edits.**

---

## 7️⃣ What Agent IS Allowed To Do

✅ Parse utterance text
✅ Inspect transcript segments (read-only)
✅ Choose operation type (INSERT/DELETE/REPLACE)
✅ Identify ONE target segment
✅ Extract replacement/insert text
✅ Explain rationale

---

## 8️⃣ What Agent MUST NOT Do

❌ Modify transcript
❌ Apply edits
❌ Call TranscriptService
❌ Guess missing information
❌ Perform multiple edits
❌ Rewrite content freely
❌ Call LLMs (yet - can be added as implementation detail)

**If user intent is unclear → return failure.**

---

## 9️⃣ Planning Rules (VERY IMPORTANT)

### Rule A — One plan, one operation

**NOT ALLOWED:**
```
"Delete the last sentence and insert a heading"
```
→ FAIL (needs clarification)

**Must request ONE operation at a time.**

### Rule B — Explicit target or inferable target only

**Allowed:**
- "Delete the last sentence" → index-based target
- "Replace this with X" → context-based target (if resolvable)

**Not allowed:**
- "Fix it" → ambiguous
- "Make it better" → unclear intent

### Rule C — Deterministic target resolution

Target resolution must be:
- ✅ Index-based (last segment, first segment)
- ✅ Exact match
- ✅ Unambiguous reference

❌ No fuzzy guessing yet.

---

## 🔟 Examples (Ground Truth)

### Example 1 — DELETE

**Utterance:**
```
"Delete the last sentence"
```

**Plan:**
```python
EditPlan(
    operation="DELETE",
    target_segment_id="seg_42",
    position=None,
    text=None,
    rationale="User requested deletion of last segment"
)
```

### Example 2 — REPLACE

**Utterance:**
```
"Replace this with quarterly revenue"
```

**Plan:**
```python
EditPlan(
    operation="REPLACE",
    target_segment_id="seg_17",
    position=None,
    text="quarterly revenue",
    rationale="Explicit replace command with target and text"
)
```

### Example 3 — INSERT

**Utterance:**
```
"Insert heading before this paragraph"
```

**Plan:**
```python
EditPlan(
    operation="INSERT",
    target_segment_id="seg_23",
    position="BEFORE",
    text="heading",
    rationale="Insert before identified segment"
)
```

### Example 4 — Failure (Ambiguous)

**Utterance:**
```
"Fix that"
```

**Failure:**
```python
EditPlanFailure(
    reason="Ambiguous target reference",
    needs_user_clarification=True
)
```

### Example 5 — Failure (Empty Transcript)

**Utterance:**
```
"Delete the last sentence"
```

**Failure:**
```python
EditPlanFailure(
    reason="Transcript is empty",
    needs_user_clarification=False
)
```

---

## 1️⃣1️⃣ Test Structure (Design Phase)

```
tests/slice4/
  test_delete_plan.py
  test_replace_plan.py
  test_insert_plan.py
  test_plan_failure.py
```

**Each test asserts:**
- ✅ Correct operation
- ✅ Correct target
- ✅ Correct rationale
- ✅ OR correct failure

**No transcript mutation tests** (that's Slice 2's job).

---

## 1️⃣2️⃣ Implementation Strategy (When Ready)

**V1 (Rule-based):**
- Pattern matching on keywords
- Index-based target resolution (last, first)
- Conservative failure on ambiguity
- No LLMs

**V2 (LLM-enhanced):**
- Can add LLM for intent parsing
- Still constrained to single operation
- Still must fail on ambiguity
- LLM generates plan, not edits

**V3 (Semantic):**
- Embeddings for "find sentence about X"
- Still deterministic
- Still auditable

Architecture supports all three without breaking contract.

---

## 1️⃣3️⃣ Why This Design Is Critical

**This design ensures:**

1. **Edits are auditable**
   - Every edit has a rationale
   - Plans can be logged before execution
   - Debugging is possible

2. **Voice commands are safe**
   - No silent corruption
   - Ambiguity causes explicit failure
   - User gets feedback, not surprises

3. **Undo/redo is meaningful**
   - Plans map to Slice 2 operations
   - History stays coherent
   - Snapshots work correctly

4. **AI cannot silently rewrite content**
   - Plans are reviewed before execution
   - Can add confirmation dialogs
   - Enterprise trust maintained

5. **Evolvable without breakage**
   - Can swap rule-based → LLM
   - Contract stays stable
   - Tests validate behavior

**Most AI editors fail exactly here.**

---

## 1️⃣4️⃣ Freeze Rule (Non-negotiable)

After implementation + tests:

**SLICE4_FROZEN.md**

From that point:
- ❌ No auto-editing without plans
- ❌ No LLM direct edits
- ❌ No rewrite semantics (yet)
- ❌ No learning at runtime

**Slice 4 stays plan-only.**

---

## 1️⃣5️⃣ Integration with Frozen Slices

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
Slice 4: Editing Agent            [DESIGN PHASE]
  ↓
(Plan) → Slice 2 (Apply)
```

**Data flow:**
1. User speaks edit command
2. Slice 1 transcribes + post-processes
3. Slice 3B classifies as EDIT_COMMAND
4. Slice 4 generates EditPlan
5. **Orchestrator validates plan**
6. Slice 2 applies edit if valid
7. User sees result

No slice calls another directly.

---

## 1️⃣6️⃣ Security Considerations

**Prompt injection prevention:**
- Agent does NOT execute code
- Agent does NOT access files
- Agent does NOT call external APIs
- Plans are data structures, not commands

**Worst case scenario:**
- Malicious input generates bad plan
- Plan gets rejected by orchestrator
- No transcript mutation
- User sees error

**Safe by construction.**

---

## 1️⃣7️⃣ Current Status

- ✅ Directory structure created
- ✅ EditPlan contract defined
- ✅ EditPlanFailure contract defined
- ✅ EditingAgent protocol defined
- ✅ Design documentation complete
- ⏳ Test structure (next)
- ⏳ Implementation (after validation)
- ⏳ Freeze (after tests pass)

**Next steps:**
1. Create test structure files
2. Validate contracts with stakeholders
3. Implement rule-based agent
4. Run all tests
5. Create SLICE4_FROZEN.md
6. Lock slice forever

**Do not rush this slice.**
