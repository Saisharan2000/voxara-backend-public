# Slice 8 — Streaming & WebSocket Layer

This package implements real-time streaming transport
on top of frozen REST and domain slices.

**Status:** Step 0 Complete — Skeleton Only  
**Implementation:** Pending

See [../SLICE8_DESIGN.md](../SLICE8_DESIGN.md) for architecture and constraints.

---

## 📦 Module Overview

This directory contains the streaming/WebSocket infrastructure that wraps the frozen REST API (Slice 7).

### Files in This Directory:

| File | Purpose | Status |
|------|---------|--------|
| `websocket.py` | FastAPI WebSocket endpoint handler | 🔴 Not implemented |
| `connection.py` | Connection lifecycle management | 🔴 Not implemented |
| `audio_buffer.py` | Audio windowing + buffering logic | 🔴 Not implemented |
| `message_types.py` | Protocol message type definitions | 🔴 Not implemented |
| `adapters.py` | REST → Streaming function adapters | 🔴 Not implemented |

---

## 🎯 Design Principles (LOCKED)

### 1. Streaming Wraps REST — Never Replaces It
```python
# ✅ CORRECT — Call existing REST logic
async def handle_command(session_id: str, text: str):
    # Use same function REST endpoint uses
    from api.routers.editing import process_edit_command
    result = process_edit_command(session_id, text)
    return result

# ❌ FORBIDDEN — Duplicate logic
async def handle_command(session_id: str, text: str):
    # Don't create alternate implementation
    transcript = get_transcript(session_id)  # ❌
    edited = apply_edit(transcript, text)     # ❌
    return edited
```

### 2. No Business Logic in Slice 8
```python
# ✅ CORRECT — Pure transport
async def handle_audio_chunk(data: bytes):
    buffer.append(data)
    if buffer.is_ready():
        await process_window(buffer.flush())

# ❌ FORBIDDEN — Logic in transport
async def handle_audio_chunk(data: bytes):
    transcript = transcribe(data)           # ❌ STT logic
    cleaned = clean_transcript(transcript)  # ❌ Post-processing
    return cleaned
```

### 3. One WebSocket = One Session
```python
# ✅ CORRECT — Strict binding
class Connection:
    def __init__(self, session_id: str):
        self.session_id = session_id  # Immutable

# ❌ FORBIDDEN — Session switching
class Connection:
    def set_session(self, session_id: str):  # ❌
        self.session_id = session_id
```

---

## 📡 Message Protocol Reference

### Client → Server

```python
# Audio chunk
{
    "type": "audio_chunk",
    "data": "<base64-encoded-audio>",
    "seq": 42  # Sequence number
}

# End of utterance (VAD signal)
{
    "type": "end_of_utterance"
}

# Voice command
{
    "type": "command",
    "text": "delete last sentence"
}

# Keep-alive
{
    "type": "ping"
}
```

### Server → Client

```python
# Partial transcript (in-progress)
{
    "type": "partial_transcript",
    "text": "hello wor",
    "is_final": False
}

# Final transcript
{
    "type": "final_transcript",
    "text": "hello world",
    "version": 3,
    "is_final": True
}

# Edit result
{
    "type": "edit_result",
    "status": "success",  # or "noop" or "rejected"
    "message": "...",
    "transcript": "...",
    "version": 4
}

# Error
{
    "type": "error",
    "code": "SESSION_CLOSED",
    "message": "Session already closed",
    "recoverable": False
}

# Keep-alive response
{
    "type": "pong"
}
```

---

## 🎙️ Audio Buffering Architecture

### Purpose
Convert streaming audio chunks → fixed-size windows for processing.

### Why Not Process Per-Packet?
- ❌ Excessive API calls (100s per second)
- ❌ Poor STT quality (too short segments)
- ❌ Context fragmentation
- ❌ Network overhead

### Buffer Strategy (LOCKED)

```python
# Pseudo-code design
class AudioBuffer:
    WINDOW_SIZE_MS = 1500      # 1.5 seconds
    MAX_BUFFER_SIZE_MB = 10    # Memory limit
    MAX_QUEUE_DEPTH = 5        # Pending windows
    
    def append(self, chunk: bytes):
        """Add audio chunk to buffer."""
        if self.is_full():
            raise BufferOverflowError("Buffer full")
        
        self._buffer.append(chunk)
        
        if self._should_flush():
            return self.flush()
        return None
    
    def _should_flush(self) -> bool:
        """Check if window is ready."""
        return (
            self._buffer.duration_ms >= self.WINDOW_SIZE_MS
            or self._end_of_utterance_received
        )
    
    def flush(self) -> bytes:
        """Return buffered audio and clear buffer."""
        window = b"".join(self._buffer)
        self._buffer.clear()
        return window
```

### Backpressure Handling

```python
# When buffer is full
if buffer.is_full():
    await send_error({
        "type": "error",
        "code": "BUFFER_OVERFLOW",
        "message": "Audio buffer full, slow down",
        "recoverable": True
    })
```

---

## 🔊 Streaming Dictation Flow

### Architecture

```
WebSocket
   ↓ audio_chunk
AudioBuffer
   ↓ window ready (1.5s)
Slice 3A — dictation_pipeline()
   ↓
Slice 6 — update_transcript()
   ↓
Emit: partial_transcript
```

### Implementation Pattern

```python
# Pseudo-code design
async def handle_audio_chunk(conn: Connection, chunk: bytes):
    """
    Handle incoming audio chunk.
    
    NO LOGIC HERE — just buffering + delegation.
    """
    # Buffer audio
    window = conn.audio_buffer.append(chunk)
    
    if window is None:
        return  # Keep buffering
    
    # Window ready — call existing pipeline
    from api.dependencies import get_dictation_pipeline
    
    pipeline = get_dictation_pipeline()
    result = await pipeline.process(
        session_id=conn.session_id,
        audio_data=window
    )
    
    # Emit result
    await conn.send({
        "type": "partial_transcript",
        "text": result.text,
        "is_final": result.is_final,
        "version": result.version
    })
```

**Key Points:**
- ✅ Uses same pipeline as REST `/dictation`
- ✅ No STT logic in Slice 8
- ✅ No transcript mutation in Slice 8
- ✅ Session state via Slice 6 only

---

## ✏️ Streaming Edit Command Flow

### Architecture

```
WebSocket
   ↓ command message
Slice 7 — /edit logic (same function)
   ↓
Emit: edit_result
```

### Implementation Pattern

```python
# Pseudo-code design
async def handle_command(conn: Connection, text: str):
    """
    Handle edit command.
    
    NO LOGIC HERE — just call REST handler.
    """
    # Call same function REST uses
    from api.routers.editing import process_edit_internal
    
    try:
        result = process_edit_internal(
            session_id=conn.session_id,
            utterance=text
        )
        
        # Emit result
        await conn.send({
            "type": "edit_result",
            "status": result.status,
            "message": result.message,
            "transcript": result.transcript,
            "version": result.version
        })
    
    except SessionClosedError:
        await conn.send({
            "type": "error",
            "code": "SESSION_CLOSED",
            "message": "Cannot edit closed session",
            "recoverable": False
        })
        await conn.close()
```

**Key Points:**
- ✅ Calls same functions REST uses
- ✅ No "fast path" edits
- ✅ All validation/routing/planning/execution via frozen core
- ✅ No logic duplication

---

## 🔌 Connection Lifecycle

### State Machine

```
PENDING → ACTIVE → CLOSING → CLOSED
   ↓         ↓         ↓
  init    messages   cleanup
```

### Implementation Pattern

```python
# Pseudo-code design
class Connection:
    """
    Manages single WebSocket connection.
    
    One connection = One session (immutable binding).
    """
    
    def __init__(self, websocket: WebSocket, session_id: str):
        self.websocket = websocket
        self.session_id = session_id  # Immutable
        self.audio_buffer = AudioBuffer()
        self.state = ConnectionState.PENDING
    
    async def initialize(self):
        """Validate session and activate connection."""
        from core.session.manager import get_session_manager
        
        manager = get_session_manager()
        try:
            manager.get_state(self.session_id)
            self.state = ConnectionState.ACTIVE
        except SessionNotFoundError:
            await self.send_error("SESSION_NOT_FOUND")
            await self.close()
    
    async def send(self, message: dict):
        """Send message to client."""
        await self.websocket.send_json(message)
    
    async def close(self):
        """Close connection gracefully."""
        self.state = ConnectionState.CLOSING
        await self.websocket.close()
        self.state = ConnectionState.CLOSED
```

---

## 🚨 Error Handling

### Error Types (LOCKED)

| Code | Meaning | Action |
|------|---------|--------|
| `SESSION_NOT_FOUND` | Invalid session_id | Close connection |
| `SESSION_CLOSED` | Session already closed | Close connection |
| `PROTOCOL_VIOLATION` | Invalid message format | Close connection |
| `BUFFER_OVERFLOW` | Audio buffer full | Reject message |
| `PROCESSING_ERROR` | Pipeline error | Send error, keep conn |
| `FLOOD_DETECTED` | Too many messages | Close connection |

### Implementation Pattern

```python
# Pseudo-code design
async def send_error(conn: Connection, code: str, message: str, recoverable: bool):
    """Send error message to client."""
    await conn.send({
        "type": "error",
        "code": code,
        "message": message,
        "recoverable": recoverable
    })
    
    if not recoverable:
        await conn.close()
```

---

## ⚡ Backpressure Strategy

### Limits (LOCKED)

```python
# Design constants
MAX_AUDIO_CHUNK_KB = 256       # Single chunk size
MAX_BUFFER_WINDOWS = 5         # Buffered windows
FLOOD_THRESHOLD = 100          # Messages per second
PROCESSING_TIMEOUT_S = 10      # Max processing time
```

### Enforcement

```python
# Pseudo-code design
class Connection:
    def __init__(self):
        self.message_count = 0
        self.last_reset = time.time()
    
    async def check_flood(self):
        """Detect and handle message flooding."""
        now = time.time()
        if now - self.last_reset > 1.0:
            self.message_count = 0
            self.last_reset = now
        
        self.message_count += 1
        
        if self.message_count > FLOOD_THRESHOLD:
            await self.send_error("FLOOD_DETECTED")
            await self.close()
```

---

## 🧪 Testing Strategy

See: [../tests/streaming/README.md](../tests/streaming/README.md)

**Test Coverage:**
- Connection lifecycle (8 tests)
- Audio buffering (7 tests)
- Partial transcripts (6 tests)
- Command routing (7 tests)
- Backpressure (6 tests)
- Session binding (7 tests)

**Total: 41 tests**

**Assertions:**
- ✅ No transcript mutation without Slice 7
- ✅ Session isolation
- ✅ No cross-connection leakage
- ✅ Deterministic behavior
- ✅ All Slice 7 functions called (no shortcuts)
- ✅ Frozen slices remain untouched

---

## 📋 Implementation Checklist

### Phase 1: Core Files
- [ ] `message_types.py` — Protocol definitions (Pydantic models)
- [ ] `audio_buffer.py` — Buffering + windowing
- [ ] `connection.py` — Connection lifecycle
- [ ] `websocket.py` — FastAPI WebSocket handler
- [ ] `adapters.py` — REST → Streaming adapters

### Phase 2: Integration
- [ ] Connect to Slice 7 (REST handlers)
- [ ] Connect to Slice 6 (SessionManager)
- [ ] Connect to Slice 3A (Dictation pipeline)

### Phase 3: Testing
- [ ] 6 test files (41 tests)
- [ ] All tests passing
- [ ] Freeze integrity validated

### Phase 4: Freeze
- [ ] Create `SLICE8_FROZEN.md`
- [ ] Document frozen contract

---

## 🔒 Freeze Rules (POST-IMPLEMENTATION)

After implementation + tests pass:

### ✅ Allowed Changes:
- Bug fixes (if behavior unchanged)
- Performance optimizations (if behavior identical)
- Logging additions (if read-only)
- Dependency updates (if no API change)

### ❌ Forbidden Changes:
- New message types (requires unfreeze)
- Buffer strategy changes (requires unfreeze)
- Business logic additions (**NEVER**)
- Shortcuts to Slice 2/4/5 (**NEVER**)
- Session state storage (**NEVER**)
- STT logic (**NEVER**)

---

## 🎓 Key Takeaways

1. **Slice 8 is transport, not brain** — All logic in Slices 1-7
2. **Streaming wraps REST** — No divergence possible
3. **One WebSocket = One Session** — Clear boundaries
4. **Buffer, don't block** — Backpressure prevents overload
5. **Fail loudly** — Explicit errors
6. **No logic creep** — Freeze discipline

---

**Status:** ✅ Design Complete  
**Next:** Implement `message_types.py` → `audio_buffer.py` → `connection.py` → `websocket.py` → `adapters.py`  
**Final:** Create `SLICE8_FROZEN.md` after all tests pass
