"""
Test ConnectionContext and ConnectionState (STEP 3).

Validates:
- Initial state correctness
- Session immutability
- Valid state transitions
- Invalid transitions rejected
- Closed connection behavior
- Determinism
"""

import pytest
from streaming.connection import ConnectionState, ConnectionContext
from streaming.audio_buffer import AudioBuffer


# ============================================================
# Initial State Correctness Tests
# ============================================================

def test_initial_state_creation():
    """Test ConnectionContext can be created with valid initial state."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-123",
        session_id="sess-456",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    assert ctx.connection_id == "conn-123"
    assert ctx.session_id == "sess-456"
    assert ctx.state == ConnectionState.CONNECTING
    assert ctx.audio_buffer is buffer


def test_initial_state_active():
    """Test connection can be created in ACTIVE state."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    assert ctx.state == ConnectionState.ACTIVE
    assert ctx.can_accept_messages()


# ============================================================
# Session Immutability Tests
# ============================================================

def test_session_id_immutable():
    """Test session_id cannot be changed after creation."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-original",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    # Frozen dataclass should prevent mutation
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        ctx.session_id = "sess-modified"
    
    assert ctx.session_id == "sess-original"


def test_connection_id_immutable():
    """Test connection_id cannot be changed after creation."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-original",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        ctx.connection_id = "conn-modified"
    
    assert ctx.connection_id == "conn-original"


def test_state_immutable_direct_mutation():
    """Test state cannot be directly mutated."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        ctx.state = ConnectionState.CLOSED


# ============================================================
# Valid State Transitions Tests
# ============================================================

def test_transition_connecting_to_active():
    """Test valid transition: CONNECTING → ACTIVE."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    new_ctx = ctx.transition_to(ConnectionState.ACTIVE)
    
    assert new_ctx.state == ConnectionState.ACTIVE
    assert new_ctx.connection_id == ctx.connection_id
    assert new_ctx.session_id == ctx.session_id
    assert new_ctx.audio_buffer is ctx.audio_buffer
    
    # Original unchanged
    assert ctx.state == ConnectionState.CONNECTING


def test_transition_active_to_closing():
    """Test valid transition: ACTIVE → CLOSING."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    new_ctx = ctx.transition_to(ConnectionState.CLOSING)
    
    assert new_ctx.state == ConnectionState.CLOSING
    assert ctx.state == ConnectionState.ACTIVE


def test_transition_closing_to_closed():
    """Test valid transition: CLOSING → CLOSED."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSING,
        audio_buffer=buffer
    )
    
    new_ctx = ctx.transition_to(ConnectionState.CLOSED)
    
    assert new_ctx.state == ConnectionState.CLOSED
    assert new_ctx.is_closed()


def test_transition_connecting_to_closed():
    """Test valid transition: CONNECTING → CLOSED (connection failed)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    new_ctx = ctx.transition_to(ConnectionState.CLOSED)
    
    assert new_ctx.state == ConnectionState.CLOSED


def test_transition_active_to_closed():
    """Test valid transition: ACTIVE → CLOSED (abrupt close)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    new_ctx = ctx.transition_to(ConnectionState.CLOSED)
    
    assert new_ctx.state == ConnectionState.CLOSED


# ============================================================
# Invalid Transitions Rejected Tests
# ============================================================

def test_invalid_transition_active_to_connecting():
    """Test invalid transition: ACTIVE → CONNECTING (backwards)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    with pytest.raises(ValueError, match="Invalid state transition"):
        ctx.transition_to(ConnectionState.CONNECTING)


def test_invalid_transition_closed_to_active():
    """Test invalid transition: CLOSED → ACTIVE (reopening)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSED,
        audio_buffer=buffer
    )
    
    with pytest.raises(ValueError, match="Invalid state transition"):
        ctx.transition_to(ConnectionState.ACTIVE)


def test_invalid_transition_closing_to_active():
    """Test invalid transition: CLOSING → ACTIVE (backwards)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSING,
        audio_buffer=buffer
    )
    
    with pytest.raises(ValueError, match="Invalid state transition"):
        ctx.transition_to(ConnectionState.ACTIVE)


def test_invalid_transition_closed_to_closed():
    """Test invalid transition: CLOSED → CLOSED (terminal state)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSED,
        audio_buffer=buffer
    )
    
    with pytest.raises(ValueError, match="Invalid state transition"):
        ctx.transition_to(ConnectionState.CLOSED)


def test_invalid_transition_connecting_to_closing():
    """Test invalid transition: CONNECTING → CLOSING (skipping ACTIVE)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    with pytest.raises(ValueError, match="Invalid state transition"):
        ctx.transition_to(ConnectionState.CLOSING)


# ============================================================
# Closed Connection Behavior Tests
# ============================================================

def test_closed_connection_cannot_accept_messages():
    """Test closed connection rejects messages."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSED,
        audio_buffer=buffer
    )
    
    assert not ctx.can_accept_messages()
    assert ctx.is_closed()


def test_closing_connection_cannot_accept_messages():
    """Test closing connection rejects messages."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CLOSING,
        audio_buffer=buffer
    )
    
    assert not ctx.can_accept_messages()
    assert not ctx.is_closed()
    assert ctx.is_closing_or_closed()


def test_active_connection_can_accept_messages():
    """Test active connection accepts messages."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    assert ctx.can_accept_messages()
    assert not ctx.is_closed()
    assert not ctx.is_closing_or_closed()


def test_connecting_connection_cannot_accept_messages():
    """Test connecting connection cannot accept messages yet."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    assert not ctx.can_accept_messages()


# ============================================================
# Determinism Tests
# ============================================================

def test_determinism_same_transition_sequence():
    """Test same transition sequence produces same states."""
    def run_sequence():
        buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
        ctx = ConnectionContext(
            connection_id="conn-1",
            session_id="sess-1",
            state=ConnectionState.CONNECTING,
            audio_buffer=buffer
        )
        ctx = ctx.transition_to(ConnectionState.ACTIVE)
        ctx = ctx.transition_to(ConnectionState.CLOSING)
        ctx = ctx.transition_to(ConnectionState.CLOSED)
        return ctx.state
    
    state1 = run_sequence()
    state2 = run_sequence()
    
    assert state1 == state2 == ConnectionState.CLOSED


def test_determinism_helper_methods():
    """Test helper methods are deterministic."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    # Same calls should return same results
    assert ctx.can_accept_messages() == True
    assert ctx.can_accept_messages() == True
    assert ctx.is_closed() == False
    assert ctx.is_closed() == False


def test_determinism_transition_creates_new_instance():
    """Test transitions create new instances (functional style)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx1 = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    ctx2 = ctx1.transition_to(ConnectionState.CLOSING)
    
    # Different instances
    assert ctx1 is not ctx2
    
    # Original unchanged
    assert ctx1.state == ConnectionState.ACTIVE
    assert ctx2.state == ConnectionState.CLOSING
    
    # Same identity fields
    assert ctx1.connection_id == ctx2.connection_id
    assert ctx1.session_id == ctx2.session_id


# ============================================================
# Audio Buffer Integration Tests
# ============================================================

def test_audio_buffer_reference_preserved():
    """Test audio buffer reference is preserved across transitions."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx1 = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.CONNECTING,
        audio_buffer=buffer
    )
    
    ctx2 = ctx1.transition_to(ConnectionState.ACTIVE)
    
    # Same buffer instance
    assert ctx1.audio_buffer is ctx2.audio_buffer
    assert ctx2.audio_buffer is buffer


def test_audio_buffer_mutations_visible():
    """Test audio buffer mutations are visible (mutable reference)."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    ctx = ConnectionContext(
        connection_id="conn-1",
        session_id="sess-1",
        state=ConnectionState.ACTIVE,
        audio_buffer=buffer
    )
    
    # Mutate buffer
    ctx.audio_buffer.add_chunk(b"test")
    
    assert ctx.audio_buffer.current_size() == 4


# ============================================================
# ConnectionState Enum Tests
# ============================================================

def test_connection_state_enum_values():
    """Test ConnectionState enum has expected values."""
    assert ConnectionState.CONNECTING.value == "CONNECTING"
    assert ConnectionState.ACTIVE.value == "ACTIVE"
    assert ConnectionState.CLOSING.value == "CLOSING"
    assert ConnectionState.CLOSED.value == "CLOSED"


def test_connection_state_from_string():
    """Test ConnectionState can be constructed from string."""
    assert ConnectionState("ACTIVE") == ConnectionState.ACTIVE
    assert ConnectionState("CLOSED") == ConnectionState.CLOSED
