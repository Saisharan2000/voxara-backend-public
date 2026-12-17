"""
API-level error types (Slice 7 boundary contract).

These are neutral errors that upper layers (Slice 8, clients) can handle
without knowing business domain semantics.
"""


class ApiError(Exception):
    """
    Neutral API-level error.
    
    Used as boundary contract between Slice 7 and upper layers.
    Carries semantic code + user-facing message without exposing domain logic.
    """
    
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)
    
    def to_dict(self):
        """Convert to JSON-serializable dict."""
        return {
            "error": self.code,
            "message": self.message
        }
