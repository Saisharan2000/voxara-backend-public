# Slice 8 Implementation Placeholders

**Note:** These files are design-only placeholders.  
**Implementation status:** 🔴 Not started  
**Next step:** Implement according to `streaming/README.md` design

---

## File Purpose Reference

### 1. `message_types.py`
**Purpose:** Protocol message type definitions (Pydantic models)

**Design:**
- ClientMessage types (audio_chunk, end_of_utterance, command, ping)
- ServerMessage types (partial_transcript, final_transcript, edit_result, error, pong)
- Error code enums
- Message validation

**Key Constraint:** All messages explicit, no implicit behavior

---

### 2. `audio_buffer.py`
**Purpose:** Audio windowing + buffering logic

**Design:**
- AudioBuffer class with fixed window size (1.5s)
- append() method with overflow detection
- flush() method for window processing
- Backpressure handling (reject when full)

**Key Constraint:** Never process per-packet, never mutate transcript

---

### 3. `connection.py`
**Purpose:** Connection lifecycle management

**Design:**
- Connection class (one connection = one session)
- State machine: PENDING → ACTIVE → CLOSING → CLOSED
- Session validation via Slice 6
- Message send/receive handling
- Graceful shutdown

**Key Constraint:** Immutable session binding, no session switching

---

### 4. `websocket.py`
**Purpose:** FastAPI WebSocket endpoint handler

**Design:**
- WebSocket route: `/ws`
- Message dispatcher (routes to handlers)
- Error handling and connection cleanup
- Integration with Slice 7 (REST handlers)

**Key Constraint:** No business logic, pure transport

---

### 5. `adapters.py`
**Purpose:** REST → Streaming function adapters

**Design:**
- Wrap REST handlers for WebSocket use
- Convert sync to async where needed
- Maintain identical behavior to REST endpoints

**Key Constraint:** Use same functions REST uses, no shortcuts

---

## Implementation Order

1. ✅ Design complete (README.md, TEST_PLAN.md)
2. ⏳ Implement `message_types.py` (protocol definitions)
3. ⏳ Implement `audio_buffer.py` (buffering logic)
4. ⏳ Implement `connection.py` (lifecycle management)
5. ⏳ Implement `websocket.py` (WebSocket handler)
6. ⏳ Implement `adapters.py` (REST wrappers)
7. ⏳ Write 41 tests (6 test files)
8. ⏳ Validate all tests pass
9. ⏳ Create `SLICE8_FROZEN.md`

---

## Design References

- **Architecture:** [streaming/README.md](README.md)
- **Test Plan:** [../tests/streaming/TEST_PLAN.md](../tests/streaming/TEST_PLAN.md)
- **Overall Design:** [../SLICE8_DESIGN.md](../SLICE8_DESIGN.md)

---

**Status:** 🟡 Design phase complete, awaiting implementation approval
