# Streaming Layer — Test Plan

**Slice 8 Testing Strategy**  
**Total Tests:** 41 tests across 6 files  
**Purpose:** Validate transport layer correctness without logic duplication

---

## 🎯 Test Design Principles

### Critical Assertions (EVERY TEST):
- ✅ **No transcript mutation without Slice 7** — Slice 8 never touches Transcript objects
- ✅ **Session isolation** — No cross-session data leakage
- ✅ **No cross-connection leakage** — WebSocket boundaries respected
- ✅ **Deterministic behavior** — Same input → same output
- ✅ **All Slice 7 functions called** — No shortcuts to frozen slices
- ✅ **Frozen slices remain untouched** — Zero modifications to Slices 1-7

---

## 📁 Test File 1: `test_connection_lifecycle.py`

**Purpose:** Validate WebSocket connection establishment, validation, and cleanup.

### Tests (8):

#### 1. `test_connection_with_valid_session_succeeds`
- Open WebSocket with valid session_id
- Assert connection accepted
- Assert session binding established

#### 2. `test_connection_with_invalid_session_rejected`
- Open WebSocket with non-existent session_id
- Assert connection rejected with `SESSION_NOT_FOUND`
- Assert connection closed immediately

#### 3. `test_connection_closure_on_session_close`
- Establish connection
- Close session via REST
- Send message over WebSocket
- Assert connection closed with `SESSION_CLOSED`

#### 4. `test_protocol_violation_closes_connection`
- Send malformed message (missing "type" field)
- Assert `PROTOCOL_VIOLATION` error sent
- Assert connection closed

#### 5. `test_ping_pong_keep_alive`
- Send `{"type": "ping"}`
- Assert `{"type": "pong"}` received
- Assert connection remains active

#### 6. `test_connection_timeout`
- Establish connection
- Wait beyond timeout threshold
- Assert connection closed gracefully

#### 7. `test_graceful_shutdown`
- Establish connection
- Trigger server shutdown
- Assert all connections closed cleanly
- Assert no data loss

#### 8. `test_concurrent_connections_to_different_sessions`
- Open 3 WebSocket connections (3 different sessions)
- Assert all connections independent
- Assert no cross-connection interference

---

## 📁 Test File 2: `test_audio_buffering.py`

**Purpose:** Validate audio chunk buffering, windowing, and overflow handling.

### Tests (7):

#### 1. `test_audio_chunk_accumulation`
- Send 10 small audio chunks (< window size)
- Assert chunks accumulated in buffer
- Assert no processing triggered

#### 2. `test_window_flush_on_size_threshold`
- Send audio chunks totaling 1.5 seconds
- Assert buffer flushes to pipeline
- Assert partial transcript emitted

#### 3. `test_window_flush_on_end_of_utterance`
- Send audio chunks (< window size)
- Send `{"type": "end_of_utterance"}`
- Assert buffer flushes immediately
- Assert final transcript emitted

#### 4. `test_buffer_overflow_rejection`
- Fill buffer to max capacity
- Send additional chunk
- Assert `BUFFER_OVERFLOW` error sent
- Assert chunk rejected, connection alive

#### 5. `test_sequence_number_ordering`
- Send chunks with seq: 1, 2, 4, 3
- Assert chunks reordered correctly
- Assert processing in sequence order

#### 6. `test_out_of_order_chunk_handling`
- Send chunk with seq: 10
- Send chunk with seq: 5 (missing 6-9)
- Assert error for gap detection
- Assert connection closed

#### 7. `test_empty_chunk_rejection`
- Send `{"type": "audio_chunk", "data": ""}`
- Assert `PROTOCOL_VIOLATION` error
- Assert chunk rejected

---

## 📁 Test File 3: `test_partial_transcripts.py`

**Purpose:** Validate real-time transcript streaming via dictation pipeline.

### Tests (6):

#### 1. `test_partial_transcript_emission_during_dictation`
- Send audio chunks (windowed)
- Assert `partial_transcript` messages emitted
- Assert `is_final: false`

#### 2. `test_final_transcript_emission_on_completion`
- Send audio chunks
- Send `end_of_utterance`
- Assert `final_transcript` emitted
- Assert `is_final: true`

#### 3. `test_transcript_version_increment`
- Stream audio (generates transcript v1)
- Stream more audio (generates transcript v2)
- Assert version incremented correctly
- Assert version tracked via Slice 6

#### 4. `test_no_transcript_mutation_outside_slice2`
- Mock Transcript object (Slice 2)
- Stream audio via WebSocket
- Assert Transcript object never modified in Slice 8
- Assert all changes via Slice 6 only

#### 5. `test_correct_session_isolation`
- Open 2 WebSocket connections (2 sessions)
- Stream audio to session 1
- Assert session 2 transcript unchanged
- Assert no cross-session pollution

#### 6. `test_transcript_read_after_streaming`
- Stream audio via WebSocket
- Call REST `GET /sessions/{id}/transcript`
- Assert transcript matches streamed content
- Assert same state in REST and WebSocket

---

## 📁 Test File 4: `test_command_routing.py`

**Purpose:** Validate edit command routing through Slice 7 (no shortcuts).

### Tests (7):

#### 1. `test_command_routing_to_slice7`
- Mock Slice 7 edit handler
- Send `{"type": "command", "text": "delete last"}`
- Assert Slice 7 handler called with correct args
- Assert no direct Slice 4/5 calls

#### 2. `test_edit_success_result_propagation`
- Send command that succeeds
- Assert `edit_result` emitted with `status: "success"`
- Assert transcript and version included

#### 3. `test_edit_rejection_result_propagation`
- Send ambiguous command
- Assert `edit_result` emitted with `status: "rejected"`
- Assert rejection message included

#### 4. `test_edit_noop_result_propagation`
- Send non-command utterance
- Assert `edit_result` emitted with `status: "noop"`
- Assert no transcript change

#### 5. `test_command_on_closed_session_error`
- Close session via REST
- Send command via WebSocket
- Assert `SESSION_CLOSED` error
- Assert connection closed

#### 6. `test_no_command_logic_in_slice8`
- Inspect Slice 8 code paths (static analysis)
- Assert no intent classification in Slice 8
- Assert no edit planning in Slice 8
- Assert no edit execution in Slice 8

#### 7. `test_command_result_format_validation`
- Send command
- Assert result matches schema:
  ```json
  {
    "type": "edit_result",
    "status": "success|noop|rejected",
    "message": "...",
    "transcript": "...",
    "version": int
  }
  ```

---

## 📁 Test File 5: `test_backpressure.py`

**Purpose:** Validate buffer limits, flood detection, and error recovery.

### Tests (6):

#### 1. `test_buffer_full_rejection`
- Fill buffer to max capacity
- Send additional chunk
- Assert `BUFFER_OVERFLOW` error
- Assert chunk rejected
- Assert connection remains open

#### 2. `test_flood_detection_and_connection_close`
- Send 150 messages in 1 second (> threshold)
- Assert `FLOOD_DETECTED` error
- Assert connection closed

#### 3. `test_processing_timeout_handling`
- Mock pipeline with 15s processing time (> timeout)
- Send audio chunk
- Assert `PROCESSING_ERROR` after timeout
- Assert connection remains open (recoverable)

#### 4. `test_queue_depth_limit_enforcement`
- Send 10 audio windows (buffer queue depth = 5)
- Assert oldest windows dropped
- Assert warning sent to client
- Assert no unbounded queue growth

#### 5. `test_warning_message_emission`
- Trigger buffer near-full condition
- Assert warning message sent:
  ```json
  {
    "type": "warning",
    "code": "BUFFER_NEAR_FULL",
    "message": "Audio buffer 80% full, slow down"
  }
  ```

#### 6. `test_backpressure_recovery`
- Fill buffer to 100%
- Stop sending audio
- Wait for processing to complete
- Assert buffer drains
- Assert new chunks accepted again

---

## 📁 Test File 6: `test_session_binding.py`

**Purpose:** Validate one WebSocket = one session invariant.

### Tests (7):

#### 1. `test_one_websocket_one_session_enforcement`
- Open WebSocket with session A
- Attempt to send message for session B
- Assert rejected (connection bound to session A)

#### 2. `test_no_cross_connection_leakage`
- Open 2 WebSockets (sessions A, B)
- Stream audio to session A
- Assert session B receives no messages
- Assert no data leakage

#### 3. `test_session_validation_on_init`
- Open WebSocket with session_id
- Assert session validated via Slice 6
- Assert validation called exactly once

#### 4. `test_session_state_isolation`
- Open 2 WebSockets (sessions A, B)
- Modify session A transcript via WebSocket
- Read session B transcript via REST
- Assert session B unchanged

#### 5. `test_concurrent_sessions_independence`
- Open 5 WebSocket connections (5 sessions)
- Stream audio to all simultaneously
- Assert all sessions independent
- Assert no race conditions

#### 6. `test_no_session_switching_mid_connection`
- Open WebSocket with session A
- Send message with different session_id
- Assert rejected with `PROTOCOL_VIOLATION`
- Assert connection remains bound to session A

#### 7. `test_session_cleanup_on_disconnect`
- Open WebSocket
- Stream audio (creates buffer state)
- Close WebSocket
- Assert buffer cleared
- Assert no memory leak

---

## 🧪 Test Utilities

### Fixtures (Shared Across All Tests)

```python
@pytest.fixture
async def websocket_client():
    """Create WebSocket test client."""
    from fastapi.testclient import TestClient
    from streaming.websocket import create_streaming_app
    
    app = create_streaming_app()
    client = TestClient(app)
    return client

@pytest.fixture
def session_id():
    """Create test session via REST."""
    from api.dependencies import get_session_manager
    manager = get_session_manager()
    return manager.create_session().session_id

@pytest.fixture
def audio_chunk():
    """Generate test audio chunk (1KB)."""
    import base64
    audio_data = b"\x00" * 1024  # Dummy audio
    return base64.b64encode(audio_data).decode()
```

### Mocking Strategy

```python
# Mock Slice 7 handlers (to test routing)
@pytest.fixture
def mock_edit_handler(monkeypatch):
    from api.routers import editing
    
    mock = Mock(return_value={
        "status": "success",
        "transcript": "...",
        "version": 2
    })
    
    monkeypatch.setattr(editing, "process_edit_internal", mock)
    return mock

# Mock dictation pipeline (to test buffering)
@pytest.fixture
def mock_dictation_pipeline(monkeypatch):
    from core.dictation import pipeline
    
    mock = AsyncMock(return_value=TranscriptResult(
        text="hello world",
        is_final=True
    ))
    
    monkeypatch.setattr(pipeline, "process", mock)
    return mock
```

---

## 📊 Test Coverage Targets

| Component | Target Coverage | Critical Paths |
|-----------|----------------|----------------|
| **Connection lifecycle** | 100% | Init, close, errors |
| **Audio buffering** | 100% | Append, flush, overflow |
| **Message routing** | 100% | All message types |
| **Error handling** | 100% | All error codes |
| **Backpressure** | 100% | Buffer limits, flood detection |
| **Session binding** | 100% | Validation, isolation |

---

## ✅ Test Success Criteria

### All Tests Must:
1. **Pass independently** — No test order dependencies
2. **Pass concurrently** — Thread-safe implementation
3. **Pass deterministically** — No flaky tests
4. **Assert frozen slice integrity** — Zero Slice 1-7 modifications
5. **Assert no logic duplication** — All business logic via Slice 7
6. **Assert session isolation** — No cross-session leakage
7. **Assert explicit errors** — No silent failures

### Acceptance Criteria:
- ✅ All 41 tests passing
- ✅ No frozen slice violations
- ✅ No logic in Slice 8
- ✅ 100% error code coverage
- ✅ Backpressure handling validated
- ✅ Session boundaries enforced

---

## 🔒 Post-Test Freeze

After all tests pass:

1. **Create `SLICE8_FROZEN.md`**
2. **Document frozen contract:**
   - Message protocol (locked)
   - Buffer strategy (locked)
   - Error codes (locked)
   - Session binding rules (locked)
3. **Lock down architecture:**
   - No new message types without unfreeze
   - No logic additions (NEVER)
   - No shortcuts to Slice 2/4/5 (NEVER)

---

**Status:** ✅ Test Plan Complete  
**Next:** Implement streaming layer → Run tests → Freeze  
**Target:** 41/41 tests passing before freeze
