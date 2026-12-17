"""
Test AudioBuffer (STEP 2).

Validates:
- Window formation
- Multiple windows
- Exact boundaries
- Overflow handling
- Reset behavior
- Determinism
"""

import pytest
from streaming.audio_buffer import AudioBuffer, AudioBufferOverflow


# ============================================================
# Window Formation Tests
# ============================================================

def test_window_formation_single_chunk():
    """Test window emitted when single chunk reaches window size."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add chunk equal to window size
    buffer.add_chunk(b"x" * 100)
    
    assert buffer.has_window()
    window = buffer.pop_window()
    assert len(window) == 100
    assert window == b"x" * 100
    assert buffer.current_size() == 0


def test_window_formation_multiple_chunks():
    """Test window formed from accumulating multiple chunks."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add chunks that sum to window size
    buffer.add_chunk(b"a" * 30)
    assert not buffer.has_window()
    
    buffer.add_chunk(b"b" * 40)
    assert not buffer.has_window()
    
    buffer.add_chunk(b"c" * 30)
    assert buffer.has_window()
    
    window = buffer.pop_window()
    assert len(window) == 100
    assert window == b"a" * 30 + b"b" * 40 + b"c" * 30


def test_window_formation_larger_chunk():
    """Test window emitted when chunk exceeds window size."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add chunk larger than window
    buffer.add_chunk(b"x" * 150)
    
    assert buffer.has_window()
    window = buffer.pop_window()
    assert len(window) == 100
    
    # Remaining 50 bytes still in buffer
    assert buffer.current_size() == 50


# ============================================================
# Multiple Windows Tests
# ============================================================

def test_multiple_windows_sequential():
    """Test multiple windows emitted sequentially."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add 250 bytes (should produce 2 windows + 50 remainder)
    buffer.add_chunk(b"x" * 250)
    
    # First window
    assert buffer.has_window()
    window1 = buffer.pop_window()
    assert len(window1) == 100
    
    # Second window
    assert buffer.has_window()
    window2 = buffer.pop_window()
    assert len(window2) == 100
    
    # No third window (only 50 bytes remain)
    assert not buffer.has_window()
    assert buffer.current_size() == 50


def test_multiple_windows_incremental():
    """Test multiple windows from incremental additions."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=500)
    
    windows = []
    
    # Add 10 chunks of 20 bytes each (200 bytes total)
    for i in range(10):
        buffer.add_chunk(b"x" * 20)
        
        # Pop all available windows
        while buffer.has_window():
            windows.append(buffer.pop_window())
    
    # Should have 4 windows (4 * 50 = 200)
    assert len(windows) == 4
    for window in windows:
        assert len(window) == 50


# ============================================================
# Exact Boundary Tests
# ============================================================

def test_exact_boundary_single_chunk():
    """Test chunk exactly equal to window size."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    buffer.add_chunk(b"x" * 100)
    
    assert buffer.has_window()
    assert buffer.current_size() == 100
    
    window = buffer.pop_window()
    assert len(window) == 100
    assert buffer.current_size() == 0


def test_exact_boundary_multiple_windows():
    """Test chunk exactly equal to multiple windows."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add exactly 3 windows worth
    buffer.add_chunk(b"x" * 300)
    
    for i in range(3):
        assert buffer.has_window()
        window = buffer.pop_window()
        assert len(window) == 100
    
    assert not buffer.has_window()
    assert buffer.current_size() == 0


def test_exact_boundary_window_equals_max():
    """Test window size equal to max buffer size."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=100)
    
    buffer.add_chunk(b"x" * 100)
    
    assert buffer.has_window()
    window = buffer.pop_window()
    assert len(window) == 100


# ============================================================
# Overflow Handling Tests
# ============================================================

def test_overflow_single_large_chunk():
    """Test overflow when single chunk exceeds max buffer."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=200)
    
    with pytest.raises(AudioBufferOverflow):
        buffer.add_chunk(b"x" * 201)
    
    # Buffer should remain empty (no partial mutation)
    assert buffer.current_size() == 0


def test_overflow_accumulation():
    """Test overflow when accumulated chunks exceed max."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=200)
    
    buffer.add_chunk(b"x" * 100)
    buffer.add_chunk(b"y" * 50)
    
    # Total is now 150, next chunk of 51+ will overflow
    with pytest.raises(AudioBufferOverflow):
        buffer.add_chunk(b"z" * 51)
    
    # Buffer should be unchanged after failed add
    assert buffer.current_size() == 150


def test_overflow_no_partial_mutation():
    """Test that overflow doesn't partially mutate buffer."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=100)
    
    buffer.add_chunk(b"a" * 80)
    original_size = buffer.current_size()
    
    try:
        buffer.add_chunk(b"b" * 30)  # Would exceed 100
    except AudioBufferOverflow:
        pass
    
    # Buffer should be exactly as before (no partial write)
    assert buffer.current_size() == original_size


def test_overflow_after_window_pop():
    """Test overflow logic after popping windows."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=150)
    
    buffer.add_chunk(b"x" * 120)
    buffer.pop_window()  # Remove 50, leaving 70
    
    # Should be able to add 80 more (70 + 80 = 150)
    buffer.add_chunk(b"y" * 80)
    assert buffer.current_size() == 150
    
    # But not 81
    with pytest.raises(AudioBufferOverflow):
        buffer.add_chunk(b"z" * 1)


# ============================================================
# Reset Behavior Tests
# ============================================================

def test_reset_clears_buffer():
    """Test reset clears buffer completely."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    buffer.add_chunk(b"x" * 250)
    assert buffer.current_size() == 250
    
    buffer.reset()
    
    assert buffer.current_size() == 0
    assert not buffer.has_window()


def test_reset_allows_reuse():
    """Test buffer can be reused after reset."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=200)
    
    buffer.add_chunk(b"a" * 100)
    buffer.reset()
    
    # Should work normally after reset
    buffer.add_chunk(b"b" * 75)
    assert buffer.current_size() == 75
    assert buffer.has_window()


def test_reset_empty_buffer():
    """Test reset on empty buffer is safe."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    buffer.reset()  # Should not error
    assert buffer.current_size() == 0


# ============================================================
# Determinism Tests
# ============================================================

def test_determinism_same_input_same_output():
    """Test same input sequence produces same windows."""
    def run_sequence():
        buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=500)
        buffer.add_chunk(b"a" * 50)
        buffer.add_chunk(b"b" * 30)
        buffer.add_chunk(b"c" * 40)
        window = buffer.pop_window()
        return window
    
    window1 = run_sequence()
    window2 = run_sequence()
    
    assert window1 == window2


def test_determinism_window_boundaries():
    """Test window boundaries are deterministic."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    # Add in different chunk patterns but same total
    buffer1 = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    buffer1.add_chunk(b"x" * 150)
    
    buffer2 = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    buffer2.add_chunk(b"x" * 50)
    buffer2.add_chunk(b"x" * 100)
    
    # Should produce identical windows
    window1 = buffer1.pop_window()
    window2 = buffer2.pop_window()
    
    assert window1 == window2
    assert buffer1.current_size() == buffer2.current_size()


def test_determinism_overflow_point():
    """Test overflow happens at same point consistently."""
    def test_overflow():
        buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=100)
        buffer.add_chunk(b"x" * 80)
        buffer.add_chunk(b"y" * 21)  # Should overflow
    
    with pytest.raises(AudioBufferOverflow):
        test_overflow()
    
    with pytest.raises(AudioBufferOverflow):
        test_overflow()


# ============================================================
# Edge Cases & Validation Tests
# ============================================================

def test_empty_chunk_is_noop():
    """Test adding empty chunk is no-op."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    buffer.add_chunk(b"")
    assert buffer.current_size() == 0


def test_pop_window_without_complete_window():
    """Test pop_window raises when no complete window."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    buffer.add_chunk(b"x" * 50)
    
    with pytest.raises(ValueError, match="No complete window available"):
        buffer.pop_window()


def test_constructor_validation():
    """Test constructor validates parameters."""
    # Zero window size
    with pytest.raises(ValueError, match="window_size_bytes must be positive"):
        AudioBuffer(window_size_bytes=0, max_buffer_bytes=100)
    
    # Zero max buffer
    with pytest.raises(ValueError, match="max_buffer_bytes must be positive"):
        AudioBuffer(window_size_bytes=100, max_buffer_bytes=0)
    
    # Window larger than max
    with pytest.raises(ValueError, match="window_size_bytes cannot exceed"):
        AudioBuffer(window_size_bytes=200, max_buffer_bytes=100)


def test_add_chunk_type_validation():
    """Test add_chunk validates input type."""
    buffer = AudioBuffer(window_size_bytes=100, max_buffer_bytes=1000)
    
    with pytest.raises(TypeError, match="data must be bytes"):
        buffer.add_chunk("not bytes")  # type: ignore


def test_current_size_accuracy():
    """Test current_size is always accurate."""
    buffer = AudioBuffer(window_size_bytes=50, max_buffer_bytes=500)
    
    assert buffer.current_size() == 0
    
    buffer.add_chunk(b"x" * 30)
    assert buffer.current_size() == 30
    
    buffer.add_chunk(b"y" * 40)
    assert buffer.current_size() == 70
    
    buffer.pop_window()
    assert buffer.current_size() == 20
    
    buffer.reset()
    assert buffer.current_size() == 0
