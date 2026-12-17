"""
Middleware package for backend_v2.

Contains middleware components for:
- ToS compliance checking
- Future: Authentication, rate limiting, etc.
"""

from .tos_middleware import ToSComplianceMiddleware, check_tos_compliance
from .logging import LoggingMiddleware

__all__ = ['ToSComplianceMiddleware', 'check_tos_compliance', 'LoggingMiddleware']
