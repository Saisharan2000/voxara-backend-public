# SLICE 6 TEST PLAN

**Status:** DESIGN PHASE  
**Total Tests:** 41 tests across 6 test files  

---

## TEST STRUCTURE

```
tests/slice6/
├── test_session_creation.py         (6 tests)
├── test_isolation.py                (8 tests)
├── test_concurrent_edit_rejection.py (6 tests)
├── test_closed_session_rejection.py  (7 tests)
├── test_state_update_flow.py        (8 tests)
└── test_lifecycle_transitions.py     (6 tests)
```

---

## TEST CATEGORIES

### 1. Session Creation (`test_session_creation.py`)

**Purpose:** Validate session creation and initial state

**Tests (6):**

1. **test_create_session_generates_unique_id**
   - Create session
   - Assert session_id is non-empty string
   - Assert session_id is unique (create multiple sessions, compare IDs)

2. **test_created_session_has_no_transcript**
   - Create session
   - Assert session.transcript is None
   - Rationale: No dictation yet

3. **test_created_session_is_active**
   - Create session
   - Assert session.is_active is True
   - Rationale: Ready for operations

4. **test_multiple_sessions_have_different_ids**
   - Create 10 sessions
   - Assert all session IDs are unique
   - Assert no ID collisions

5. **test_get_state_returns_correct_initial_state**
   - Create session
   - Call get_state(session_id)
   - Assert returned state matches initial state
   - Assert state is immutable (frozen dataclass)

6. **test_get_transcript_service_returns_isolated_service**
   - Create session
   - Call get_transcript_service(session_id)
   - Assert returns TranscriptService instance
   - Create second session, get its service
   - Assert two services are different instances (not shared)

---

### 2. Isolation (`test_isolation.py`)

**Purpose:** Validate cross-session isolation guarantees

**Tests (8):**

1. **test_session_a_cannot_see_session_b_transcript**
   - Create Session A with transcript
   - Create Session B with different transcript
   - get_state(A) → assert only sees A's transcript
   - get_state(B) → assert only sees B's transcript

2. **test_session_a_service_cannot_modify_session_b**
   - Create Session A, get service_a
   - Create Session B, get service_b
   - Use service_a to modify transcript
   - Assert Session B unchanged

3. **test_updating_session_a_doesnt_affect_session_b**
   - Create Session A with transcript v1
   - Create Session B with transcript v1
   - update_transcript(A, v2)
   - Assert Session A has v2
   - Assert Session B still has v1

4. **test_closing_session_a_doesnt_affect_session_b**
   - Create Session A (active)
   - Create Session B (active)
   - close_session(A)
   - Assert Session A is_active=False
   - Assert Session B is_active=True

5. **test_concurrent_operations_on_different_sessions_allowed**
   - Create Session A, Session B
   - Start operation on A (mock in-progress)
   - Start operation on B
   - Assert B operation succeeds (not blocked by A)

6. **test_each_session_has_unique_transcript_service_instance**
   - Create Session A, get service_a
   - Create Session B, get service_b
   - Assert service_a is not service_b
   - Assert service_a.transcript is not service_b.transcript

7. **test_service_instances_are_not_shared**
   - Create 5 sessions
   - Get service for each
   - Assert all 5 services are different instances
   - Assert no shared references

8. **test_transcript_versions_are_independent**
   - Create Session A, dictate "hello" (v0)
   - Create Session B, dictate "world" (v0)
   - Edit A → v1
   - Assert A is v1, B still v0
   - Edit B → v1
   - Assert B is v1, A still v1 (not affected)

---

### 3. Concurrent Edit Rejection (`test_concurrent_edit_rejection.py`)

**Purpose:** Validate single-writer-per-session policy

**Tests (6):**

1. **test_second_edit_during_first_edit_rejected**
   - Create session
   - Start edit operation (acquire lock)
   - Attempt second edit → ConcurrentOperationError
   - Release lock
   - Retry second edit → succeeds

2. **test_reads_during_write_allowed**
   - Create session
   - Start edit operation (acquire lock)
   - Call get_state() → succeeds
   - Assert get_state() returns snapshot
   - Assert not blocked by write

3. **test_write_after_write_completes_allowed**
   - Create session
   - Edit 1 → succeeds, releases lock
   - Edit 2 → succeeds (no conflict)
   - Assert both edits applied

4. **test_rejection_includes_clear_error_message**
   - Create session
   - Start edit 1
   - Attempt edit 2 → ConcurrentOperationError
   - Assert error message includes "concurrent operation"
   - Assert error message includes session_id

5. **test_failed_operation_doesnt_corrupt_state**
   - Create session with transcript v1
   - Start edit 1 (in progress)
   - Attempt edit 2 → rejected
   - Complete edit 1 → v2
   - Assert transcript is v2 (not corrupted)
   - Assert no partial updates

6. **test_successful_operation_after_rejection_works**
   - Create session
   - Start edit 1
   - Attempt edit 2 → rejected
   - Complete edit 1
   - Retry edit 2 → succeeds
   - Assert both edits eventually applied

---

### 4. Closed Session Rejection (`test_closed_session_rejection.py`)

**Purpose:** Validate closed session immutability

**Tests (7):**

1. **test_update_transcript_on_closed_raises_error**
   - Create session
   - close_session()
   - update_transcript() → SessionClosedError
   - Assert error message clear

2. **test_get_transcript_service_on_closed_raises_error**
   - Create session
   - close_session()
   - get_transcript_service() → SessionClosedError
   - Rationale: Cannot modify closed session

3. **test_get_state_on_closed_returns_inactive_state**
   - Create session
   - close_session()
   - get_state() → succeeds
   - Assert is_active=False
   - Assert transcript preserved

4. **test_cannot_reopen_closed_session**
   - Create session
   - close_session()
   - No "reopen" method exists
   - Assert closed is permanent

5. **test_closing_already_closed_raises_error**
   - Create session
   - close_session() → succeeds
   - close_session() again → SessionAlreadyClosedError
   - Rationale: Idempotency violation detection

6. **test_closing_nonexistent_raises_error**
   - close_session("fake-id") → SessionNotFoundError
   - Assert error message includes session_id

7. **test_transcript_preserved_after_close**
   - Create session with transcript v5
   - close_session()
   - get_state() → transcript still v5
   - Assert transcript immutable

---

### 5. State Update Flow (`test_state_update_flow.py`)

**Purpose:** Validate transcript update flow and version management

**Tests (8):**

1. **test_orchestrator_success_updates_transcript**
   - Create session with transcript v1
   - Simulate ExecutionSuccess(new_transcript=v2)
   - update_transcript(session_id, v2)
   - get_state() → assert transcript is v2

2. **test_transcript_version_increments_correctly**
   - Create session with transcript v0
   - update_transcript(v1) → succeeds
   - update_transcript(v2) → succeeds
   - update_transcript(v3) → succeeds
   - Assert version monotonically increases

3. **test_get_state_reflects_new_transcript**
   - Create session with transcript
   - Update transcript
   - get_state() immediately → assert new transcript
   - Assert snapshot is current

4. **test_original_transcript_never_modified**
   - Create session with transcript t1
   - old_transcript = get_state().transcript
   - update_transcript(t2)
   - Assert old_transcript unchanged (immutability)
   - Assert old_transcript is not t2

5. **test_update_with_lower_version_rejected**
   - Create session with transcript v5
   - update_transcript(v3) → InvalidVersionError
   - Rationale: Version must increase

6. **test_update_with_same_version_rejected**
   - Create session with transcript v5
   - update_transcript(v5) → InvalidVersionError
   - Rationale: Version must strictly increase

7. **test_update_enforces_monotonic_version**
   - Create session with transcript v2
   - update_transcript(v1) → rejected
   - update_transcript(v2) → rejected
   - update_transcript(v3) → succeeds
   - Assert v3 applied

8. **test_snapshot_returned_is_immutable**
   - Create session
   - state = get_state()
   - Attempt to modify state.transcript → Error (frozen)
   - Attempt to modify state.is_active → Error (frozen)
   - Assert dataclass is frozen

---

### 6. Lifecycle Transitions (`test_lifecycle_transitions.py`)

**Purpose:** Validate session lifecycle correctness

**Tests (6):**

1. **test_create_active_close_normal_flow**
   - create_session() → is_active=True
   - (perform operations)
   - close_session() → is_active=False
   - Assert lifecycle linear

2. **test_cannot_transition_back_from_closed**
   - Create session
   - close_session()
   - Assert no method to reopen
   - Assert closed is terminal state

3. **test_active_session_allows_all_operations**
   - Create session (active)
   - update_transcript() → succeeds
   - get_transcript_service() → succeeds
   - get_state() → succeeds
   - Assert all operations allowed

4. **test_closed_session_rejects_mutations**
   - Create session
   - close_session()
   - update_transcript() → rejected
   - get_transcript_service() → rejected
   - Assert all mutations blocked

5. **test_closed_session_allows_reads**
   - Create session
   - close_session()
   - get_state() → succeeds
   - Assert read-only access allowed

6. **test_lifecycle_is_deterministic**
   - Create 10 sessions
   - For each: create → close
   - Assert all follow same lifecycle
   - Assert no unexpected transitions

---

## TEST ASSERTIONS (EVERY TEST MUST ASSERT)

✅ **No cross-session leakage** - Session A never sees Session B  
✅ **Correct lifecycle transitions** - create → active → closed  
✅ **State updates only via manager** - No direct transcript modification  
✅ **Immutability preserved** - Original objects never modified  
✅ **Clear error messages** - All failures have reasons  
✅ **Deterministic behavior** - Same inputs → same outputs  

---

## TEST EXECUTION

### Run All Tests

```bash
cd backend_v2
.\venv\Scripts\Activate.ps1
python -m pytest tests/slice6/ -v
```

### Run Specific Test File

```bash
python -m pytest tests/slice6/test_session_creation.py -v
```

### Run Single Test

```bash
python -m pytest tests/slice6/test_isolation.py::test_session_a_cannot_see_session_b_transcript -v
```

---

## EXPECTED OUTPUT

```
======================== test session starts =========================
collected 41 items

tests/slice6/test_session_creation.py::... PASSED [  2%]
tests/slice6/test_session_creation.py::... PASSED [  4%]
tests/slice6/test_session_creation.py::... PASSED [  7%]
tests/slice6/test_session_creation.py::... PASSED [  9%]
tests/slice6/test_session_creation.py::... PASSED [ 12%]
tests/slice6/test_session_creation.py::... PASSED [ 14%]
tests/slice6/test_isolation.py::... PASSED [ 17%]
tests/slice6/test_isolation.py::... PASSED [ 19%]
... (all 41 tests)
========================== 41 passed in 0.30s ====================
```

---

## CRITICAL VALIDATION POINTS

### Session Isolation

Every test must validate:
- Session A operations never affect Session B
- Each session has unique service instance
- Transcript updates are session-scoped
- No shared state between sessions

### Concurrency Safety

Every test must validate:
- Single writer per session enforced
- Concurrent edits rejected with clear errors
- Reads never blocked by writes
- State always consistent

### Lifecycle Correctness

Every test must validate:
- Linear progression (no backwards transitions)
- Closed sessions reject mutations
- Closed sessions allow reads
- Lifecycle is deterministic

### Immutability

Every test must validate:
- get_state() returns frozen snapshot
- Original transcripts never modified
- State updates create new versions
- No mutable leaks

---

## FREEZE CRITERIA

All 41 tests must pass before freezing Slice 6:

✅ All 6 creation tests passing  
✅ All 8 isolation tests passing  
✅ All 6 concurrency tests passing  
✅ All 7 closed session tests passing  
✅ All 8 state update tests passing  
✅ All 6 lifecycle tests passing  

**Total: 41/41 tests passing = READY TO FREEZE**

---

*End of Test Plan*
