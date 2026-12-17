# SLICE 8 — STREAMING & WEBSOCKET ARCHITECTURE

**Status:** 🔒 **DESIGN LOCKED** — Implementation Pending  
**Date:** December 28, 2025  
**Purpose:** Real-time audio + commands on top of frozen core (Slices 1-7)

---

## 🎯 Core Principle (IMMUTABLE)

> **Streaming wraps REST — never replaces it**

Slice 8 is a **transport shell**, not a brain.

All intelligence remains in Slices 1–7.  
Slice 8 delivers data and returns results.  
**Nothing more.**

---

## ✅ What Slice 8 MUST Do

| Responsibility | Description |
|----------------|-------------|
| **WebSocket Management** | Maintain persistent connections |
| **Audio Streaming** | Accept streaming audio chunks |
| **Audio Buffering** | Buffer audio into safe windows (1-2s) |
| **Pipeline Triggering** | Call existing Slice 3A dictation pipeline |
| **Response Streaming** | Push partial/final transcripts, command results |
| **Session Binding** | Enforce session boundaries (1 WS = 1 Session) |
| **Backpressure** | Handle buffer overflow cleanly |

---

## ❌ What Slice 8 MUST NOT Do

| Forbidden Action | Why |
|------------------|-----|
| **Modify transcripts** | Slice 2 owns transcript structure |
| **Interpret commands** | Slice 3B/4 owns intent routing |
| **Call Slice 2 directly** | Breaks encapsulation |
| **Skip Slice 7** | REST is the single source of truth |
| **Introduce business rules** | Core is frozen |
| **Keep long-term state** | Slice 6 owns session state |
| **Perform STT** | Slice 1 owns STT |
| **Post-process** | Slice 2 owns text processing |
| **Route intents** | Slice 3B owns routing |
| **Plan edits** | Slice 4 owns planning |
| **Apply edits** | Slice 5 owns execution |

---

## 📁 File Structure (LOCKED)

```
backend_v2/
└── streaming/
    ├── README.md              # This architecture document
    ├── websocket.py           # WebSocket handler (FastAPI)
    ├── connection.py          # Connection lifecycle manager
    ├── audio_buffer.py        # Audio windowing + buffering
    ├── message_types.py       # Protocol message definitions
    └── adapters.py            # REST → Streaming adapters

tests/
└── streaming/
    ├── test_connection_lifecycle.py
    ├── test_audio_buffering.py
    ├── test_partial_transcripts.py
    ├── test_command_routing.py
    ├── test_backpressure.py
    └── test_session_binding.py
```

---

## 🔌 Import Rules (STRICT)

### ✅ Slice 8 MAY Import:
- **Slice 7** (REST handlers as callable services)
- **Slice 6** (SessionManager)
- **Slice 3A** (Dictation pipeline interface)

### 🚫 Slice 8 MUST NOT Import:
- **Slice 2** internals (Transcript/TranscriptSegment)
- **Slice 4** agent directly
- **Slice 5** orchestrator directly
- **Slice 1** STT provider directly

**Rule:** If REST doesn't call it, Streaming can't call it.

---

## 🔗 Connection Model

### One WebSocket = One Session

```
1. Client opens WebSocket
2. Client sends { "type": "init", "session_id": "<uuid>" }
3. Slice 8 validates session via Slice 6
4. Connection binds to session
5. All messages scoped to that session
```

### 🚫 Forbidden Patterns:
- ❌ Implicit session creation
- ❌ Anonymous streaming
- ❌ Cross-session messages
- ❌ Session switching mid-connection

---

## 📡 Message Protocol (LOCKED)

### Client → Server Messages

```json
// Audio streaming
{
  "type": "audio_chunk",
  "data": "<base64-encoded-audio>",
  "seq": 42
}

// Signal end of utterance (VAD)
{
  "type": "end_of_utterance"
}

// Voice command
{
  "type": "command",
  "text": "delete last sentence"
}

// Keep-alive
{
  "type": "ping"
}
```

### Server → Client Messages

```json
// Partial transcript (in-progress)
{
  "type": "partial_transcript",
  "text": "hello wor",
  "is_final": false
}

// Final transcript
{
  "type": "final_transcript",
  "text": "hello world",
  "version": 3,
  "is_final": true
}

// Edit command result
{
  "type": "edit_result",
  "status": "success" | "noop" | "rejected",
  "message": "...",
  "transcript": "...",
  "version": 4
}

// Error
{
  "type": "error",
  "code": "SESSION_CLOSED",
  "message": "Session already closed"
}

// Keep-alive response
{
  "type": "pong"
}
```

### Protocol Rules:
- ✅ All messages are explicit
- ✅ No implicit behavior
- ✅ All errors are typed
- ✅ Sequence numbers prevent reordering

---

## 🎙️ Audio Buffering Strategy (CRITICAL)

### File: `streaming/audio_buffer.py`

### Rules (IMMUTABLE):
1. **Buffer audio in fixed windows** (e.g. 1-2 seconds)
2. **Never process per packet** (prevents excessive API calls)
3. **Never mutate transcript here** (Slice 2 owns structure)
4. **Enforce buffer limits** (prevent memory explosion)

### Flow:
```
audio_chunk →
  AudioBuffer.append() →
    [buffering...] →
      window ready? →
        YES: flush to pipeline →
        NO: continue buffering
```

### Buffer Configuration:
```python
# Design parameters (to be implemented)
WINDOW_SIZE_MS = 1500      # 1.5 seconds
MAX_BUFFER_SIZE_MB = 10    # 10 MB limit
MAX_QUEUE_DEPTH = 5        # Max pending windows
```

### Backpressure Behavior:
- Buffer full → reject new audio chunks
- Queue full → send warning to client
- Overflow → close connection with error

---

## 🔊 Streaming Dictation Flow

```
┌─────────────┐
│ WebSocket   │
│ audio_chunk │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│AudioBuffer  │
│ (1-2s win)  │
└──────┬──────┘
       │
       ▼ window ready
┌─────────────┐
│ Slice 3A    │
│ Dictation   │
│ Pipeline    │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Slice 6     │
│ update_     │
│ transcript  │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Emit:       │
│ partial_    │
│ transcript  │
└─────────────┘
```

### Key Guarantees:
- ✅ Uses **exact same pipeline** as REST `/dictation`
- ✅ No alternate STT logic
- ✅ Session state updated via Slice 6 only
- ✅ No transcript mutations outside Slice 2

---

## ✏️ Streaming Edit Command Flow

```
┌─────────────┐
│ WebSocket   │
│ command msg │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Slice 7     │
│ /edit logic │
│ (same fn)   │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Emit:       │
│ edit_result │
└─────────────┘
```

### Key Guarantees:
- ✅ Calls **same functions** REST uses
- ✅ No "fast path" edits
- ✅ All validation, routing, planning, execution via frozen core
- ✅ No logic duplication

---

## ⚡ Backpressure & Safety

### Backpressure Rules (ENFORCED):

| Condition | Action |
|-----------|--------|
| **Buffer full** | Reject new audio_chunk with error message |
| **Client floods** | Close connection after N violations |
| **Processing lags** | Send warning message to client |
| **Queue depth exceeded** | Drop oldest window + warn client |

### 🚫 Forbidden Behaviors:
- ❌ Silently dropping audio
- ❌ Unbounded queue growth
- ❌ Blocking event loop
- ❌ Implicit backoff

### Safety Limits:
```python
# Design parameters
MAX_AUDIO_CHUNK_KB = 256        # Single chunk size limit
MAX_BUFFER_WINDOWS = 5          # Max buffered windows
FLOOD_THRESHOLD = 100           # Messages per second
PROCESSING_TIMEOUT_S = 10       # Max time per window
```

---

## 🚨 Error Handling

### Error Types (LOCKED):

| Error Code | HTTP Equiv | Behavior |
|------------|------------|----------|
| `SESSION_NOT_FOUND` | 404 | Close connection |
| `SESSION_CLOSED` | 409 | Close connection |
| `PROTOCOL_VIOLATION` | 400 | Close connection |
| `BUFFER_OVERFLOW` | 429 | Reject message, keep conn |
| `PROCESSING_ERROR` | 500 | Send error, keep conn |
| `FLOOD_DETECTED` | 429 | Close connection |

### Connection Closure Rules:
- **Close connection** on:
  - Protocol violation
  - Session invalidation
  - Repeated flooding
  - Fatal errors

- **Keep connection** on:
  - Transient processing errors
  - Buffer warnings
  - Recoverable failures

### Error Message Format:
```json
{
  "type": "error",
  "code": "SESSION_CLOSED",
  "message": "Human-readable description",
  "recoverable": false
}
```

---

## 🧪 Test Plan (DESIGN ONLY)

### Test Files (6 files):

#### 1. `test_connection_lifecycle.py` (8 tests)
- Connection establishment with valid session_id
- Connection rejection with invalid session_id
- Connection closure on session close
- Protocol violation handling
- Ping/pong keep-alive
- Connection timeout
- Graceful shutdown
- Concurrent connections to different sessions

#### 2. `test_audio_buffering.py` (7 tests)
- Audio chunk accumulation
- Window flush on size threshold
- Window flush on end_of_utterance
- Buffer overflow rejection
- Sequence number ordering
- Out-of-order chunk handling
- Empty chunk rejection

#### 3. `test_partial_transcripts.py` (6 tests)
- Partial transcript emission during dictation
- Final transcript emission on completion
- Transcript version increment
- No transcript mutation outside Slice 2
- Correct session isolation
- Transcript read after streaming

#### 4. `test_command_routing.py` (7 tests)
- Command message routing to Slice 7
- Edit success result propagation
- Edit rejection result propagation
- Edit noop result propagation
- Command on closed session error
- No command logic in Slice 8
- Command result format validation

#### 5. `test_backpressure.py` (6 tests)
- Buffer full rejection
- Flood detection and connection close
- Processing timeout handling
- Queue depth limit enforcement
- Warning message emission
- Backpressure recovery

#### 6. `test_session_binding.py` (7 tests)
- One WebSocket = One Session enforcement
- No cross-connection leakage
- Session validation on init
- Session state isolation
- Concurrent sessions independence
- No session switching mid-connection
- Session cleanup on disconnect

**Total: 41 tests**

### Test Assertions (CRITICAL):
- ✅ No transcript mutation without Slice 7
- ✅ Session isolation (no cross-talk)
- ✅ No cross-connection leakage
- ✅ Deterministic behavior (same input → same output)
- ✅ All Slice 7 functions called (no shortcuts)
- ✅ Frozen slices remain untouched

---

## 🔒 Freeze Rule for Slice 8

### After Implementation + Tests Pass:

**Create:** `SLICE8_FROZEN.md`

### From Then On:

| Action | Allowed? |
|--------|----------|
| Add new message types | ❌ NO — requires unfreeze |
| Change buffer strategy | ❌ NO — requires unfreeze |
| Add business logic | ❌ **NEVER** |
| Add shortcuts to Slice 2/4/5 | ❌ **NEVER** |
| Fix bugs in transport | ✅ YES — if no behavior change |
| Update dependencies | ✅ YES — if no API change |
| Add logging | ✅ YES — if read-only |
| Performance optimization | ✅ YES — if behavior identical |

### Freeze Integrity:
- Slice 8 becomes **pure transport infrastructure**
- No logic creep
- No intelligence added
- No shortcut paths

---

## 🧠 Why This Architecture Works

### 1. REST Remains Single Source of Truth
- All logic in REST handlers
- Streaming calls same functions
- No divergence possible

### 2. Streaming Is Delivery, Not Logic
- Transport layer only
- No business rules
- Pure I/O

### 3. Easy to Extend
Add new clients without touching core:
- Mobile apps
- Web apps
- Voice assistants
- CLI tools
- IoT devices

### 4. Deterministic & Testable
- Fixed message protocol
- Explicit error handling
- No hidden state
- Reproducible behavior

### 5. Safe by Design
- Frozen core can't be bypassed
- Session isolation enforced
- Backpressure prevents overload
- Errors are explicit

---

## 📋 Implementation Checklist

### Phase 1: Core Infrastructure
- [ ] `message_types.py` — Protocol definitions
- [ ] `audio_buffer.py` — Buffering + windowing
- [ ] `connection.py` — Connection lifecycle
- [ ] `websocket.py` — FastAPI WebSocket handler
- [ ] `adapters.py` — REST → Streaming adapters

### Phase 2: Testing
- [ ] 6 test files (41 tests total)
- [ ] All tests passing
- [ ] Freeze integrity validated

### Phase 3: Freeze
- [ ] Create `SLICE8_FROZEN.md`
- [ ] Document frozen contract
- [ ] Lock down message protocol
- [ ] Lock down buffer strategy

---

## 🚧 Design Constraints (IMMUTABLE)

### Hard Constraints:
1. **No logic in Slice 8** — Transport only
2. **No direct Slice 2/4/5 calls** — Use Slice 7
3. **No session state storage** — Use Slice 6
4. **No STT in Slice 8** — Use Slice 3A
5. **No shortcuts** — All paths through frozen core
6. **Explicit errors** — No silent failures
7. **Fixed protocol** — No ad-hoc messages
8. **Buffer limits** — No unbounded growth

### Soft Constraints (Tunable During Design):
- Buffer window size (1-2s)
- Max queue depth (5 windows)
- Flood thresholds (100 msg/s)
- Timeout values (10s processing)

---

## 🎓 Design Principles Summary

| Principle | Implication |
|-----------|-------------|
| **Streaming wraps REST** | No logic duplication |
| **Transport shell, not brain** | All intelligence in Slices 1-7 |
| **One WebSocket = One Session** | Clear boundaries |
| **Explicit messages** | No implicit behavior |
| **Buffer, don't block** | Backpressure handling |
| **Fail loudly** | Explicit errors |
| **No logic creep** | Freeze discipline |

---

**Status:** ✅ Design Complete — Ready for Implementation  
**Next Step:** Implement Phase 1 (Core Infrastructure)  
**Final Step:** Create `SLICE8_FROZEN.md` after all tests pass
