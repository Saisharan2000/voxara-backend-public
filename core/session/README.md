# SLICE 6: SESSION & STATE MANAGEMENT

**Status:** DESIGN PHASE  
**Date:** December 28, 2024  

---

## PURPOSE (LOCKED)

Provide session-scoped ownership and lifecycle management for:
- Transcripts
- Transcript services  
- Edit history

**While never weakening the safety guarantees of Slices 1–5.**

**Core Principle:** Slice 6 is state plumbing, not intelligence.

---

## MENTAL MODEL (CRITICAL)

### One Session = One Isolated World

Each session owns:
- ✅ Exactly one active transcript
- ✅ Exactly one TranscriptService instance
- ✅ Its own edit history
- ✅ Its own lifecycle

**No global transcript state.**  
**No shared services.**

---

## RESPONSIBILITIES

### What Slice 6 IS Responsible For

✅ **Session creation & termination** - Explicit lifecycle management  
✅ **Transcript ownership per session** - Each session has its own transcript  
✅ **Providing the correct TranscriptService instance** - Isolated service per session  
✅ **Preventing cross-session contamination** - Session A cannot see Session B  
✅ **Enforcing concurrency rules** - Single writer, multiple readers  
✅ **Explicit lifecycle** - create → active → closed  

### What Slice 6 MUST NOT Do

❌ **Modify transcript logic** - That's Slice 2's job  
❌ **Apply edits directly** - That's Slice 5's job  
❌ **Generate plans** - That's Slice 4's job  
❌ **Parse utterances** - That's Slice 3B's job  
❌ **Perform routing** - That's Slice 3B's job  
❌ **Store persistent data** - Not yet (future: database layer)  

**Slice 6 coordinates, it does not decide.**

---

## ARCHITECTURE POSITION

```
Session Manager (Slice 6)
  ↓
Owns: Transcript + TranscriptService (Slice 2)
  ↓
Coordinates: Orchestrator results (Slice 5)
  ↓
Never touches: Router (3B), Agent (4), STT (1)
```

**Dependencies (Allowed):**
- ✅ Slice 2: Transcript, TranscriptService
- ✅ Slice 5: ExecutionSuccess, ExecutionRejected, ExecutionNoOp

**Dependencies (Forbidden):**
- ❌ Slice 1: STT, audio processing
- ❌ Slice 3B: Utterance router
- ❌ Slice 4: Editing agent
- ❌ APIs, storage, WebSockets

---

## SESSION MODEL (LOCKED)

### SessionState

**File:** `core/session/models.py`

```python
from dataclasses import dataclass
from typing import Optional
from core.transcript.models import Transcript

@dataclass(frozen=True)
class SessionState:
    """Immutable snapshot of session state.
    
    This is a value object - it represents state at a point in time.
    It does NOT contain service objects or mutable references.
    """
    session_id: str
    transcript: Optional[Transcript]  # None until first dictation
    is_active: bool  # False after close_session()
```

**Design Properties:**
- ✅ Immutable (frozen dataclass)
- ✅ Snapshot semantics (point-in-time view)
- ✅ No service objects stored
- ✅ No circular references
- ✅ Safe to return to callers

**Lifecycle States:**
```
Created → SessionState(id, transcript=None, is_active=True)
  ↓
After dictation → SessionState(id, transcript=Transcript(...), is_active=True)
  ↓
After edit → SessionState(id, transcript=Transcript(v+1, ...), is_active=True)
  ↓
After close → SessionState(id, transcript=final, is_active=False)
```

---

## SESSION MANAGER INTERFACE (CRITICAL)

**File:** `core/session/interface.py`

```python
from typing import Protocol
from core.session.models import SessionState
from core.transcript.service import TranscriptService
from core.transcript.models import Transcript

class SessionManager(Protocol):
    """Authority on session state and lifecycle.
    
    This is the ONLY interface through which session state can be accessed
    or modified. All session operations must go through this interface.
    """
    
    def create_session(self) -> SessionState:
        """Create a new session with no transcript.
        
        Returns:
            SessionState with:
            - session_id: Generated unique ID
            - transcript: None (no dictation yet)
            - is_active: True
        
        Guarantees:
            - Session ID is unique across all sessions
            - Session is immediately active
            - No transcript exists yet
        """
        ...
    
    def close_session(self, session_id: str) -> None:
        """Close a session, making it immutable forever.
        
        Args:
            session_id: The session to close
        
        Effects:
            - Session becomes inactive (is_active=False)
            - All future operations on this session are rejected
            - Transcript is frozen at current version
        
        Errors:
            - SessionNotFoundError if session doesn't exist
            - SessionAlreadyClosedError if already closed
        """
        ...
    
    def get_state(self, session_id: str) -> SessionState:
        """Get immutable snapshot of current session state.
        
        Args:
            session_id: The session to query
        
        Returns:
            SessionState (immutable snapshot)
        
        Errors:
            - SessionNotFoundError if session doesn't exist
        
        Guarantees:
            - Returns immutable snapshot (safe to share)
            - Snapshot is point-in-time (may be stale)
            - Never returns internal mutable state
        """
        ...
    
    def get_transcript_service(self, session_id: str) -> TranscriptService:
        """Get the TranscriptService for this session.
        
        Args:
            session_id: The session to query
        
        Returns:
            TranscriptService instance owned by this session
        
        Errors:
            - SessionNotFoundError if session doesn't exist
            - SessionClosedError if session is closed
        
        Guarantees:
            - Returns session-specific service instance
            - Service is isolated (no cross-session access)
            - Service operates on session's transcript only
        """
        ...
    
    def update_transcript(
        self, 
        session_id: str, 
        transcript: Transcript
    ) -> None:
        """Update session's transcript (called after successful edits).
        
        Args:
            session_id: The session to update
            transcript: New transcript version
        
        Effects:
            - Session's transcript is replaced with new version
            - Version must be higher than current version
        
        Errors:
            - SessionNotFoundError if session doesn't exist
            - SessionClosedError if session is closed
            - InvalidVersionError if version is not monotonically increasing
        
        Guarantees:
            - Transcript updates are atomic
            - No concurrent updates (enforced by policies)
            - Old transcript is never modified
        """
        ...
```

**Design Principles:**
- ✅ SessionManager is the single source of truth
- ✅ All state access goes through this interface
- ✅ Returns immutable snapshots (never internal state)
- ✅ Explicit error conditions
- ✅ Clear lifecycle transitions

---

## CONCURRENCY POLICIES (MUST BE EXPLICIT)

**File:** `core/session/policies.py`

### Rule A: Single Writer Per Session

**Only one edit execution at a time per session.**

```python
def can_execute_operation(session_id: str) -> bool:
    """Check if session can execute an operation.
    
    Returns False if:
    - Another operation is in progress
    - Session is closed
    - Session does not exist
    """
```

**Enforcement:**
- Lock per session (not global lock)
- Concurrent requests → second rejected immediately
- No queuing, no retries
- Caller must handle rejection

**Rationale:**
- Prevents race conditions during edits
- Ensures transcript version consistency
- Avoids complex queuing logic

### Rule B: Read Allowed Concurrently

**Multiple reads OK, even during writes.**

```python
def get_state(session_id: str) -> SessionState:
    """Returns snapshot - safe to call during writes.
    
    Snapshot may be slightly stale, but always consistent.
    """
```

**Guarantees:**
- Reads never block
- Reads return consistent snapshots
- Reads never see partial updates

### Rule C: No Cross-Session Access

**Session A cannot see Session B's data.**

```python
def validate_session_access(
    requested_session_id: str,
    accessor_session_id: str
) -> bool:
    """Validate session can only access itself."""
```

**Enforcement:**
- Session ID required for all operations
- No global transcript access
- No shared service instances
- No cross-session queries

### Rule D: Closed Sessions Are Immutable

**Any operation on closed session → rejected.**

```python
def validate_session_active(session_id: str) -> bool:
    """Check if session is active.
    
    Returns False if:
    - Session is closed (is_active=False)
    - Session does not exist
    """
```

**Effects:**
- `update_transcript()` → SessionClosedError
- `get_transcript_service()` → SessionClosedError
- `get_state()` → Returns state with is_active=False (allowed)

---

## INTEGRATION WITH SLICE 5 (CRITICAL)

### Execution Flow

```
1. Caller requests edit operation
   ↓
2. SessionManager provides TranscriptService
   ↓
3. ExecutionOrchestrator.execute(route, plan, transcript, service)
   ↓
4. Orchestrator returns ExecutionSuccess(new_transcript)
   ↓
5. SessionManager.update_transcript(session_id, new_transcript)
   ↓
6. Return success to caller
```

**Separation of Concerns:**

| Component | Responsibility |
|-----------|---------------|
| Slice 5 (Orchestrator) | Decides WHETHER update is allowed |
| Slice 6 (SessionManager) | Decides WHEN state update occurs |

**This separation must never be violated.**

**Key Rules:**
- ✅ Orchestrator never stores state
- ✅ SessionManager never validates edit logic
- ✅ SessionManager trusts Orchestrator's decision
- ✅ Orchestrator trusts SessionManager's isolation

---

## FAILURE MODES & HANDLING

### 1. Session Not Found

```python
class SessionNotFoundError(Exception):
    """Raised when session does not exist."""
    pass
```

**When:** Any operation on non-existent session  
**Effect:** Reject operation with clear error  
**No retries, no creation fallback**

### 2. Session Closed

```python
class SessionClosedError(Exception):
    """Raised when operation attempted on closed session."""
    pass
```

**When:** Write operation on closed session  
**Effect:** Reject operation with clear error  
**Reads still allowed (return is_active=False)**

### 3. No Transcript Yet

**When:** Edit operation before first dictation  
**Effect:** 
- Dictation → Allowed (creates transcript)
- Editing → Rejected by Orchestrator (Slice 5 validation)

**Slice 6 does not enforce this** - Slice 5 validates.

### 4. Concurrent Execution Attempt

```python
class ConcurrentOperationError(Exception):
    """Raised when concurrent operation attempted on same session."""
    pass
```

**When:** Second operation while first in progress  
**Effect:** Reject second operation immediately  
**No queuing, no retries** - caller must handle

---

## SESSION LIFECYCLE (AUTHORITATIVE)

```
START
  ↓
create_session()
  ↓
SessionState(id, transcript=None, is_active=True)
  ↓
(Waiting for dictation)
  ↓
[Dictation occurs]
  ↓
SessionState(id, transcript=Transcript(v0), is_active=True)
  ↓
[Edit cycles]
  ↓
SessionState(id, transcript=Transcript(v1), is_active=True)
SessionState(id, transcript=Transcript(v2), is_active=True)
...
  ↓
close_session(id)
  ↓
SessionState(id, transcript=Transcript(vN), is_active=False)
  ↓
IMMUTABLE FOREVER
```

**Lifecycle Properties:**
- ✅ Linear progression (no backwards transitions)
- ✅ Closed ≠ deleted (can be archived later)
- ✅ Closed sessions retain transcript
- ✅ Closed sessions reject all mutations
- ✅ Reads still allowed on closed sessions

---

## WHAT SLICE 6 INTENTIONALLY DOES NOT HANDLE (YET)

### Out of Scope (For Now)

❌ **Persistence** - DB, Redis, etc. (future: storage layer)  
❌ **Authentication** - Who is the user? (future: auth layer)  
❌ **Authorization** - Can user access session? (future: authz layer)  
❌ **Streaming state** - WebSocket updates (future: streaming layer)  
❌ **Multi-device sync** - Same session across devices (future: sync layer)  
❌ **Session expiration** - TTL, auto-cleanup (future: lifecycle policies)  
❌ **Audit logging** - Who did what when (future: audit layer)  
❌ **Undo/redo** - Version navigation (future: history layer)  

**These come after safety is proven.**

**Current Scope:** In-memory, single-instance, manual lifecycle.

---

## TEST PLAN (DESIGN)

### Test Structure

```
tests/slice6/
├── test_session_creation.py         (6 tests)
├── test_isolation.py                (8 tests)
├── test_concurrent_edit_rejection.py (6 tests)
├── test_closed_session_rejection.py  (7 tests)
├── test_state_update_flow.py        (8 tests)
└── test_lifecycle_transitions.py     (6 tests)
```

**Total:** ~41 tests

### Test Categories

#### 1. Session Creation (6 tests)
- ✅ Create session generates unique ID
- ✅ Created session has no transcript
- ✅ Created session is active
- ✅ Multiple sessions have different IDs
- ✅ get_state() returns correct initial state
- ✅ get_transcript_service() returns isolated service

#### 2. Isolation (8 tests)
- ✅ Session A cannot see Session B's transcript
- ✅ Session A's service cannot modify Session B
- ✅ Updating Session A doesn't affect Session B
- ✅ Closing Session A doesn't affect Session B
- ✅ Concurrent operations on different sessions allowed
- ✅ Each session has unique TranscriptService instance
- ✅ Service instances are not shared
- ✅ Transcript versions are independent

#### 3. Concurrent Edit Rejection (6 tests)
- ✅ Second edit during first edit → rejected
- ✅ Reads during write → allowed
- ✅ Write after write completes → allowed
- ✅ Rejection includes clear error message
- ✅ Failed operation doesn't corrupt state
- ✅ Successful operation after rejection works

#### 4. Closed Session Rejection (7 tests)
- ✅ update_transcript() on closed → SessionClosedError
- ✅ get_transcript_service() on closed → SessionClosedError
- ✅ get_state() on closed → returns is_active=False
- ✅ Cannot reopen closed session
- ✅ Closing already closed → SessionAlreadyClosedError
- ✅ Closing non-existent → SessionNotFoundError
- ✅ Transcript preserved after close

#### 5. State Update Flow (8 tests)
- ✅ Orchestrator success → update_transcript() succeeds
- ✅ Transcript version increments correctly
- ✅ get_state() reflects new transcript
- ✅ Old transcript never modified (immutability)
- ✅ Update with lower version → rejected
- ✅ Update with same version → rejected
- ✅ Update enforces monotonic version
- ✅ Snapshot returned is immutable

#### 6. Lifecycle Transitions (6 tests)
- ✅ create → active → closed (normal flow)
- ✅ Cannot transition back from closed
- ✅ Active session allows all operations
- ✅ Closed session rejects mutations
- ✅ Closed session allows reads
- ✅ Lifecycle is deterministic

### Test Assertions (Every Test Must Assert)

✅ **No cross-session leakage** - Session A never sees Session B  
✅ **Correct lifecycle transitions** - create → active → closed  
✅ **State updates only via manager** - No direct transcript modification  
✅ **Immutability preserved** - Original objects never modified  
✅ **Clear error messages** - All failures have reasons  
✅ **Deterministic behavior** - Same inputs → same outputs  

---

## IMPLEMENTATION CHECKLIST

### Phase 1: Models & Contracts (CURRENT)
- [ ] Create `core/session/models.py` (SessionState)
- [ ] Create `core/session/interface.py` (SessionManager protocol)
- [ ] Create `core/session/policies.py` (Concurrency rules)
- [ ] Create `core/session/README.md` (This document)

### Phase 2: Implementation
- [ ] Create `core/session/manager.py` (InMemorySessionManager)
- [ ] Implement session creation
- [ ] Implement session closing
- [ ] Implement state queries
- [ ] Implement transcript updates
- [ ] Implement concurrency enforcement

### Phase 3: Testing
- [ ] Implement all 41 tests
- [ ] Validate isolation
- [ ] Validate concurrency rules
- [ ] Validate lifecycle transitions
- [ ] Validate error handling

### Phase 4: Freeze
- [ ] All tests passing
- [ ] Create `SLICE6_FROZEN.md`
- [ ] Lock contracts and policies
- [ ] Document integration points

---

## FREEZE CRITERIA

Slice 6 can be frozen when:

✅ All 41 tests passing  
✅ Session isolation proven (no cross-session leakage)  
✅ Concurrency rules enforced (single writer, multiple readers)  
✅ Lifecycle transitions validated (create → active → closed)  
✅ Error handling complete (all failure modes handled)  
✅ Integration with Slice 5 tested (orchestrator results → state updates)  
✅ Immutability preserved (snapshots never leak internal state)  
✅ Deterministic behavior (same inputs → same outputs)  

**After freeze:** No hidden globals, no shared services, no implicit state.

---

## WHY SLICE 6 MATTERS

### Where Multi-User Bugs Usually Appear

❌ "User A edited User B's notes"  
❌ "Undo broke someone else's transcript"  
❌ "Race conditions during voice input"  
❌ "Session leaked across requests"  
❌ "Concurrent edits corrupted state"  

### How Slice 6 Prevents These

✅ **Session isolation** - One session = one isolated world  
✅ **Explicit ownership** - Each session owns its transcript  
✅ **Concurrency rules** - Single writer prevents races  
✅ **Immutable snapshots** - State never leaked  
✅ **Closed sessions** - Immutable forever after close  

**Most systems try to patch this later.**  
**You're designing it correctly upfront.**

---

## DESIGN PRINCIPLES (LOCKED)

1. **Session Isolation**
   - One session = one isolated world
   - No cross-session access
   - No shared services

2. **Explicit Lifecycle**
   - create → active → closed
   - Linear progression (no backwards)
   - Closed = immutable forever

3. **Concurrency Safety**
   - Single writer per session
   - Multiple readers allowed
   - No queuing, no retries

4. **Immutable Snapshots**
   - get_state() returns snapshot
   - Never return internal state
   - Safe to share with callers

5. **Clear Boundaries**
   - Slice 6 coordinates
   - Slice 6 never decides
   - Slice 5 validates edits
   - Slice 2 applies edits

6. **Fail-Fast**
   - Invalid operations → immediate rejection
   - Clear error messages
   - No silent failures

7. **No Magic**
   - No hidden globals
   - No shared state
   - No implicit creation
   - Explicit everywhere

---

**READY FOR IMPLEMENTATION PHASE.**

---

*End of Slice 6 Design*
