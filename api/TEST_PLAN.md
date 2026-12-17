# SLICE 7 TEST PLAN

**Status:** DESIGN PHASE  
**Total Tests:** 34 tests across 6 test files  

---

## TEST STRUCTURE

```
tests/api/
├── test_sessions.py              (6 tests)
├── test_dictation.py             (5 tests)
├── test_editing.py               (8 tests)
├── test_transcript_read.py       (4 tests)
├── test_error_mapping.py         (7 tests)
└── test_session_isolation.py     (4 tests)
```

---

## TEST CATEGORIES

### 1. Session Management (`test_sessions.py`)

**Purpose:** Validate session creation and lifecycle via REST API

**Tests (6):**

1. **test_create_session_returns_session_id**
   ```python
   # POST /sessions
   response = client.post("/sessions")
   assert response.status_code == 201
   assert "session_id" in response.json()
   assert is_valid_uuid(response.json()["session_id"])
   assert response.json()["status"] == "active"
   ```

2. **test_create_session_includes_timestamp**
   ```python
   response = client.post("/sessions")
   assert "created_at" in response.json()
   # Validate ISO 8601 format
   ```

3. **test_close_session_succeeds**
   ```python
   # Create session
   create_response = client.post("/sessions")
   session_id = create_response.json()["session_id"]
   
   # Close session
   close_response = client.post(f"/sessions/{session_id}/close")
   assert close_response.status_code == 200
   assert close_response.json()["status"] == "closed"
   ```

4. **test_close_nonexistent_session_404**
   ```python
   response = client.post("/sessions/fake-uuid-12345/close")
   assert response.status_code == 404
   assert response.json()["error"] == "SESSION_NOT_FOUND"
   ```

5. **test_close_already_closed_session_409**
   ```python
   session_id = create_session()
   client.post(f"/sessions/{session_id}/close")
   
   # Try to close again
   response = client.post(f"/sessions/{session_id}/close")
   assert response.status_code == 409
   assert response.json()["error"] == "SESSION_ALREADY_CLOSED"
   ```

6. **test_multiple_sessions_have_different_ids**
   ```python
   ids = []
   for _ in range(5):
       response = client.post("/sessions")
       ids.append(response.json()["session_id"])
   
   assert len(ids) == len(set(ids))  # All unique
   ```

---

### 2. Dictation (`test_dictation.py`)

**Purpose:** Validate audio → transcript conversion via REST

**Tests (5):**

1. **test_dictation_creates_transcript**
   ```python
   session_id = create_session()
   
   # Upload audio
   with open("test_audio.wav", "rb") as audio:
       response = client.post(
           "/dictation",
           files={"audio": audio},
           headers={"X-Session-Id": session_id}
       )
   
   assert response.status_code == 200
   data = response.json()
   assert "transcript" in data
   assert data["transcript"]["version"] == 0
   assert len(data["transcript"]["segments"]) > 0
   ```

2. **test_dictation_requires_session_header**
   ```python
   with open("test_audio.wav", "rb") as audio:
       response = client.post(
           "/dictation",
           files={"audio": audio}
       )
   
   assert response.status_code == 422
   assert "X-Session-Id" in response.json()["message"]
   ```

3. **test_dictation_on_closed_session_409**
   ```python
   session_id = create_and_close_session()
   
   with open("test_audio.wav", "rb") as audio:
       response = client.post(
           "/dictation",
           files={"audio": audio},
           headers={"X-Session-Id": session_id}
       )
   
   assert response.status_code == 409
   assert response.json()["error"] == "SESSION_CLOSED"
   ```

4. **test_dictation_invalid_audio_format_422**
   ```python
   session_id = create_session()
   
   # Upload invalid file
   response = client.post(
           "/dictation",
           files={"audio": ("test.txt", b"not audio", "text/plain")},
           headers={"X-Session-Id": session_id}
       )
   
   assert response.status_code == 422
   ```

5. **test_dictation_increments_version**
   ```python
   session_id = create_session()
   
   # First dictation
   response1 = client.post("/dictation", ...)
   assert response1.json()["transcript"]["version"] == 0
   
   # Second dictation
   response2 = client.post("/dictation", ...)
   assert response2.json()["transcript"]["version"] == 1
   ```

---

### 3. Editing (`test_editing.py`)

**Purpose:** Validate voice edit commands via REST

**Tests (8):**

1. **test_edit_success_returns_new_transcript**
   ```python
   session_id = create_session_with_transcript()
   
   response = client.post(
       "/edit",
       json={"utterance": "delete the last sentence"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 200
   data = response.json()
   assert data["status"] == "success"
   assert "transcript" in data
   assert data["transcript"]["version"] > 0
   ```

2. **test_edit_rejected_returns_400**
   ```python
   session_id = create_session_with_transcript()
   
   response = client.post(
       "/edit",
       json={"utterance": "delete something"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 400
   data = response.json()
   assert data["status"] == "rejected"
   assert "reason" in data
   assert "user_message" in data
   ```

3. **test_edit_noop_returns_200**
   ```python
   session_id = create_session_with_transcript()
   
   response = client.post(
       "/edit",
       json={"utterance": "this is dictation"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 200
   data = response.json()
   assert data["status"] == "noop"
   assert "reason" in data
   ```

4. **test_edit_requires_session_header**
   ```python
   response = client.post(
       "/edit",
       json={"utterance": "delete something"}
   )
   
   assert response.status_code == 422
   ```

5. **test_edit_on_closed_session_409**
   ```python
   session_id = create_and_close_session()
   
   response = client.post(
       "/edit",
       json={"utterance": "delete something"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 409
   ```

6. **test_edit_empty_utterance_422**
   ```python
   session_id = create_session()
   
   response = client.post(
       "/edit",
       json={"utterance": ""},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 422
   ```

7. **test_edit_calls_slices_in_order**
   ```python
   # Mock all domain slices
   with patch('api.dependencies.get_utterance_router') as mock_router, \
        patch('api.dependencies.get_editing_agent') as mock_agent, \
        patch('api.dependencies.get_execution_orchestrator') as mock_orch:
       
       client.post("/edit", json={"utterance": "test"}, headers=...)
       
       # Verify call order
       assert mock_router.called
       assert mock_agent.called
       assert mock_orch.called
   ```

8. **test_edit_rejected_does_not_modify_transcript**
   ```python
   session_id = create_session_with_transcript()
   
   # Get initial transcript
   initial = client.get("/transcript", headers={"X-Session-Id": session_id})
   initial_version = initial.json()["transcript"]["version"]
   
   # Try edit that will be rejected
   client.post("/edit", json={"utterance": "ambiguous"}, headers=...)
   
   # Check transcript unchanged
   current = client.get("/transcript", headers={"X-Session-Id": session_id})
   assert current.json()["transcript"]["version"] == initial_version
   ```

---

### 4. Transcript Read (`test_transcript_read.py`)

**Purpose:** Validate transcript retrieval via REST

**Tests (4):**

1. **test_get_transcript_returns_current_state**
   ```python
   session_id = create_session_with_transcript()
   
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 200
   data = response.json()
   assert "transcript" in data
   assert "session_status" in data
   assert data["session_status"] == "active"
   ```

2. **test_get_transcript_before_dictation_returns_null**
   ```python
   session_id = create_session()
   
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 200
   assert response.json()["transcript"] is None
   ```

3. **test_get_transcript_requires_session_header**
   ```python
   response = client.get("/transcript")
   
   assert response.status_code == 422
   ```

4. **test_get_transcript_on_closed_session_succeeds**
   ```python
   session_id = create_session_with_transcript()
   client.post(f"/sessions/{session_id}/close")
   
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 200
   assert response.json()["session_status"] == "closed"
   assert response.json()["transcript"] is not None
   ```

---

### 5. Error Mapping (`test_error_mapping.py`)

**Purpose:** Validate domain exception → HTTP error mapping

**Tests (7):**

1. **test_session_not_found_maps_to_404**
   ```python
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": "fake-uuid"}
   )
   
   assert response.status_code == 404
   assert response.json()["error"] == "SESSION_NOT_FOUND"
   ```

2. **test_session_closed_maps_to_409**
   ```python
   session_id = create_and_close_session()
   
   response = client.post(
       "/edit",
       json={"utterance": "test"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 409
   assert response.json()["error"] == "SESSION_CLOSED"
   ```

3. **test_concurrent_operation_maps_to_409**
   ```python
   # Simulate concurrent operation error from domain
   with patch('api.dependencies.get_session_manager') as mock_mgr:
       mock_mgr.return_value.update_transcript.side_effect = \
           ConcurrentOperationError("...")
       
       response = client.post("/edit", ...)
       assert response.status_code == 409
   ```

4. **test_invalid_request_shape_maps_to_422**
   ```python
   # Missing required field
   response = client.post("/edit", json={})
   assert response.status_code == 422
   
   # Invalid type
   response = client.post("/edit", json={"utterance": 123})
   assert response.status_code == 422
   ```

5. **test_execution_rejected_maps_to_400**
   ```python
   # Domain returns ExecutionRejected
   response = client.post(
       "/edit",
       json={"utterance": "ambiguous command"},
       headers={"X-Session-Id": session_id}
   )
   
   assert response.status_code == 400
   assert response.json()["status"] == "rejected"
   ```

6. **test_internal_error_maps_to_500**
   ```python
   with patch('api.dependencies.get_session_manager') as mock:
       mock.side_effect = Exception("Unexpected error")
       
       response = client.post("/sessions")
       assert response.status_code == 500
       assert response.json()["error"] == "INTERNAL_ERROR"
   ```

7. **test_errors_do_not_expose_stack_traces**
   ```python
   # Cause internal error
   with patch(...) as mock:
       mock.side_effect = Exception("Internal details")
       
       response = client.post("/sessions")
       
       # Response should not contain stack trace
       assert "Traceback" not in str(response.json())
       assert "Exception" not in response.json().get("message", "")
   ```

---

### 6. Session Isolation (`test_session_isolation.py`)

**Purpose:** Validate session isolation via REST API

**Tests (4):**

1. **test_different_sessions_isolated**
   ```python
   session_a = create_session_with_transcript()
   session_b = create_session_with_transcript()
   
   # Edit session A
   client.post(
       "/edit",
       json={"utterance": "delete all"},
       headers={"X-Session-Id": session_a}
   )
   
   # Check session B unchanged
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": session_b}
   )
   assert len(response.json()["transcript"]["segments"]) > 0
   ```

2. **test_wrong_session_header_returns_404**
   ```python
   session_a = create_session_with_transcript()
   
   # Try to access with wrong session ID
   response = client.get(
       "/transcript",
       headers={"X-Session-Id": "different-uuid"}
   )
   
   assert response.status_code == 404
   ```

3. **test_concurrent_requests_different_sessions**
   ```python
   session_a = create_session_with_transcript()
   session_b = create_session_with_transcript()
   
   # Concurrent edits on different sessions
   with ThreadPoolExecutor() as executor:
       future_a = executor.submit(edit_session, session_a)
       future_b = executor.submit(edit_session, session_b)
       
       result_a = future_a.result()
       result_b = future_b.result()
   
   # Both should succeed
   assert result_a.status_code == 200
   assert result_b.status_code == 200
   ```

4. **test_session_header_required_for_all_operations**
   ```python
   operations = [
       ("POST", "/dictation", {"files": ...}),
       ("POST", "/edit", {"json": {"utterance": "test"}}),
       ("GET", "/transcript", {}),
   ]
   
   for method, endpoint, kwargs in operations:
       response = client.request(method, endpoint, **kwargs)
       assert response.status_code == 422
       assert "X-Session-Id" in response.json()["message"]
   ```

---

## TEST EXECUTION

### Run All API Tests

```bash
cd backend_v2
.\venv\Scripts\Activate.ps1
python -m pytest tests/api/ -v
```

### Run Specific Test File

```bash
python -m pytest tests/api/test_editing.py -v
```

### Run Single Test

```bash
python -m pytest tests/api/test_editing.py::test_edit_success_returns_new_transcript -v
```

---

## EXPECTED OUTPUT

```
======================== test session starts =========================
collected 34 items

tests/api/test_sessions.py::... PASSED [  2%]
tests/api/test_sessions.py::... PASSED [  5%]
... (all 34 tests)
========================== 34 passed in 0.40s ====================
```

---

## CRITICAL VALIDATION POINTS

### HTTP → Domain Mapping

Every test must validate:
- Correct HTTP status codes
- Correct request validation
- Correct domain slice calls
- Correct error mapping

### Session Isolation

Every test must validate:
- X-Session-Id header enforced
- Session A operations don't affect Session B
- Closed sessions reject writes
- Closed sessions allow reads

### Error Handling

Every test must validate:
- Domain errors map to correct HTTP status
- Error responses include error code + message
- No stack traces in responses
- No internal details exposed

### Domain Integration

Every test must validate:
- API calls frozen slices in correct order
- API doesn't add business logic
- API doesn't modify domain objects
- API is stateless

---

## FREEZE CRITERIA

All 34 tests must pass before freezing Slice 7:

✅ All 6 session tests passing  
✅ All 5 dictation tests passing  
✅ All 8 editing tests passing  
✅ All 4 transcript read tests passing  
✅ All 7 error mapping tests passing  
✅ All 4 session isolation tests passing  

**Total: 34/34 tests passing = READY TO FREEZE**

---

*End of Test Plan*
