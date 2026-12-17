"""
Audio buffering contracts for Slice 8.

PURE MECHANICAL BUFFER. No STT. No transcripts. No sessions.
"""


class AudioBufferOverflow(Exception):
    """Raised when audio buffer exceeds maximum capacity."""
    pass


class AudioBuffer:
    """
    Deterministic, window-based audio buffer.
    
    Accumulates audio chunks into fixed-size windows.
    Enforces strict backpressure via exceptions.
    
    NO STT. NO transcript mutation. NO business logic.
    """
    
    def __init__(self, window_size_bytes: int, max_buffer_bytes: int):
        """
        Initialize audio buffer.
        
        Args:
            window_size_bytes: Size of each window to emit
            max_buffer_bytes: Maximum buffer capacity (backpressure limit)
            
        Raises:
            ValueError: If window_size > max_buffer_bytes
        """
        if window_size_bytes <= 0:
            raise ValueError("window_size_bytes must be positive")
        if max_buffer_bytes <= 0:
            raise ValueError("max_buffer_bytes must be positive")
        if window_size_bytes > max_buffer_bytes:
            raise ValueError("window_size_bytes cannot exceed max_buffer_bytes")
        
        self._window_size = window_size_bytes
        self._max_size = max_buffer_bytes
        self._buffer = bytearray()
    
    def add_chunk(self, data: bytes) -> None:
        """
        Add audio chunk to buffer.
        
        Args:
            data: Audio bytes to buffer
            
        Raises:
            AudioBufferOverflow: If adding chunk would exceed max_buffer_bytes
        """
        if not isinstance(data, bytes):
            raise TypeError("data must be bytes")
        
        if len(data) == 0:
            return  # No-op for empty chunks
        
        # Check overflow BEFORE mutation
        if len(self._buffer) + len(data) > self._max_size:
            raise AudioBufferOverflow(
                f"Buffer overflow: current={len(self._buffer)}, "
                f"incoming={len(data)}, max={self._max_size}"
            )
        
        # Safe to append
        self._buffer.extend(data)
    
    def has_window(self) -> bool:
        """
        Check if buffer contains a complete window.
        
        Returns:
            True if buffer >= window_size_bytes
        """
        return len(self._buffer) >= self._window_size
    
    def pop_window(self) -> bytes:
        """
        Extract and remove one window from buffer.
        
        Returns:
            Window bytes (exactly window_size_bytes)
            
        Raises:
            ValueError: If no complete window available
        """
        if not self.has_window():
            raise ValueError(
                f"No complete window available: "
                f"buffer={len(self._buffer)}, window={self._window_size}"
            )
        
        # Extract window
        window = bytes(self._buffer[:self._window_size])
        
        # Remove window from buffer
        del self._buffer[:self._window_size]
        
        return window
    
    def reset(self) -> None:
        """Clear buffer completely."""
        self._buffer.clear()
    
    def current_size(self) -> int:
        """
        Get current buffer size in bytes.
        
        Returns:
            Number of bytes currently buffered
        """
        return len(self._buffer)
