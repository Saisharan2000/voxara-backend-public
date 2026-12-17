# SLICE 7: REST API LAYER

**Status:** DESIGN PHASE  
**Date:** December 28, 2024  

---

## PURPOSE (LOCKED)

Expose frozen core functionality (Slices 1–6) via HTTP without adding business logic.

**Slice 7 is:**
- ✅ An I/O boundary
- ✅ A translator (HTTP ↔ domain)
- ✅ A traffic cop

**Slice 7 is NOT:**
- ❌ A decision maker
- ❌ A planner
- ❌ A validator of business rules
- ❌ A state owner

**Core Principle:** If logic feels "smart", it's in the wrong layer.

---

## MENTAL MODEL (CRITICAL)

### REST is a Command Dispatcher, Not a Workflow Engine

Each endpoint should:
1. Validate request shape
2. Fetch session
3. Call exactly one domain operation
4. Return response

**No endpoint should:**
- ❌ Span multiple domain actions
- ❌ Contain branching logic
- ❌ Apply retries
- ❌ Cache domain objects
- ❌ Add heuristics

---

## RESPONSIBILITIES

### What Slice 7 MUST Do

✅ **Parse HTTP requests** - Extract data from HTTP  
✅ **Validate request shape** - Check types, required fields, length limits (NOT meaning)  
✅ **Call frozen slices in correct order** - Orchestrate domain operations  
✅ **Map domain results → HTTP responses** - Translate domain types to HTTP  
✅ **Enforce request/session boundaries** - Session ID in headers  
✅ **Be stateless** - No state except request context  

### What Slice 7 MUST NOT Do

❌ **Edit transcripts** - That's Slice 2/6's job  
❌ **Generate plans** - That's Slice 4's job  
❌ **Apply policies** - That's Slice 5's job  
❌ **Manage session state** - That's Slice 6's job  
❌ **Interpret natural language** - That's Slice 3B/4's job  
❌ **Add heuristics** - Business logic stays in frozen slices  
❌ **Cache domain objects** - Stateless adapter  

---

## SESSION HANDLING (CRITICAL)

### Sessions Are Explicit, Never Implicit

**Every request** (except `/sessions/create`) **must include:**

```
X-Session-Id: <uuid>
```

**Slice 7:**
- ✅ Validates header exists
- ✅ Passes session_id to Slice 6
- ❌ Does NOT store session state itself

---

## API ENDPOINTS (MINIMAL & SAFE)

### 1. Session Management

#### POST /sessions
- Create new session
- Returns: session_id, status, created_at
- Status: 201 Created

#### POST /sessions/{session_id}/close
- Close session (make immutable)
- Returns: session_id, status
- Status: 200 OK

### 2. Dictation (Audio → Transcript)

#### POST /dictation
- Convert audio to transcript segment
- Headers: X-Session-Id required
- Body: multipart/form-data with audio file
- Flow: HTTP → Slice 3A → Slice 6 → HTTP
- Status: 200 OK

### 3. Edit Command (Voice → Edit)

#### POST /edit
- Execute voice edit command
- Headers: X-Session-Id required
- Body: `{"utterance": "delete the last sentence"}`
- Flow: HTTP → Slice 3B → Slice 4 → Slice 5 → Slice 6 → HTTP
- Status: 200 OK (success/noop), 400 Bad Request (rejected)

**CRITICAL:** Must call slices in exact order (3B → 4 → 5 → 6)

### 4. Read Transcript

#### GET /transcript
- Get current transcript for session
- Headers: X-Session-Id required
- Flow: HTTP → Slice 6 → HTTP
- Status: 200 OK

### 5. Health Check

#### GET /health
- Health check (no domain calls)
- Returns: `{"status": "ok"}`
- Status: 200 OK

---

## HTTP ↔ DOMAIN MAPPING (LOCKED)

| Domain Result | HTTP Status | Response Body |
|--------------|-------------|---------------|
| ExecutionSuccess | 200 OK | `{"status": "success", "transcript": {...}}` |
| ExecutionNoOp | 200 OK | `{"status": "noop", "reason": "..."}` |
| ExecutionRejected | 400 Bad Request | `{"status": "rejected", "reason": "...", "user_message": "..."}` |
| SessionNotFoundError | 404 Not Found | `{"error": "SESSION_NOT_FOUND", "message": "..."}` |
| SessionClosedError | 409 Conflict | `{"error": "SESSION_CLOSED", "message": "..."}` |
| Invalid request | 422 Unprocessable | `{"error": "INVALID_REQUEST", "message": "..."}` |
| Internal error | 500 Internal Error | `{"error": "INTERNAL_ERROR", "message": "..."}` |

---

## ERROR HANDLING

### Fail Fast, Fail Explicit, Fail Boring

**Error Response:**
```json
{
  "error": "ERROR_CODE",
  "message": "User-friendly explanation"
}
```

**Rules:**
- ❌ Never expose stack traces
- ❌ Never expose internal IDs (except session_id)
- ✅ Always include error code + message
- ✅ Use domain error messages (don't invent new ones)

---

## FILE STRUCTURE

```
api/
├── __init__.py
├── app.py                    # FastAPI app setup
├── dependencies.py           # Dependency injection
├── routers/
│   ├── __init__.py
│   ├── sessions.py           # Session endpoints
│   ├── dictation.py          # Dictation endpoint
│   ├── editing.py            # Edit endpoint
│   ├── transcript.py         # Read transcript
│   └── health.py             # Health check
├── schemas/
│   ├── __init__.py
│   ├── request.py            # Request models
│   └── response.py           # Response models
└── README.md                 # This file
```

---

## TEST PLAN

```
tests/api/
├── test_sessions.py              (6 tests)
├── test_dictation.py             (5 tests)
├── test_editing.py               (8 tests)
├── test_transcript_read.py       (4 tests)
├── test_error_mapping.py         (7 tests)
└── test_session_isolation.py     (4 tests)
```

**Total:** ~34 tests

---

## DESIGN PRINCIPLES (LOCKED)

1. **Thin Adapter** - No business logic in API layer
2. **Stateless** - No state except request context
3. **Explicit Sessions** - X-Session-Id header required
4. **Strict Flow** - Call slices in exact order, no short-circuiting
5. **Domain Errors** - Map domain exceptions, use domain messages
6. **Clear Boundaries** - One endpoint = one domain operation
7. **Fail Fast** - Validate early, reject immediately

---

## WHY REST FIRST

✅ Easier to test  
✅ Easier to reason about  
✅ Forces clean boundaries  
✅ Reuses same core  

**Streaming/WebSockets will later wrap the same calls, not replace them.**

---

**READY FOR IMPLEMENTATION PHASE.**
