"""
Request Tracing / Logging Middleware
Track 13 Phase 13.2 — SC13.2.1 through SC13.2.7

Adds a correlation ID to every request so that a single user action
(e.g. record voice note) can be traced across:
  mobile app → FastAPI → Deepgram/OpenAI

The correlation ID is:
  • Read from the incoming X-Correlation-ID header (if set by the mobile client).
  • Generated fresh (req_<12-hex-chars>) when the header is absent.
  • Stored on request.state.correlation_id for use inside route handlers.
  • Written back to the response X-Correlation-ID header so the client can match
    its own outbound log entry to the backend log entry (SC13.2.2).
"""

import uuid
import time
import logging

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from typing import Callable

# Use the root "api" logger so output is visible alongside other backend logs
logger = logging.getLogger("api.request")


class LoggingMiddleware(BaseHTTPMiddleware):
    """
    Distributed tracing middleware.

    Per-request lifecycle:
      received  → log method + path + correlation_id
      processed → log status_code + duration_ms + correlation_id
      error*    → log exception + correlation_id  (*via exception_handler)
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # ── Correlation ID ───────────────────────────────────────────────────
        correlation_id: str = (
            request.headers.get("X-Correlation-ID")
            or f"req_{uuid.uuid4().hex[:12]}"
        )
        request.state.correlation_id = correlation_id

        # ── Log inbound request (SC13.2.5) ───────────────────────────────────
        logger.info(
            "request_received",
            extra={
                "correlation_id": correlation_id,
                "method": request.method,
                "path": request.url.path,
                "query": str(request.query_params) or None,
                "client": request.client.host if request.client else None,
            },
        )

        # ── Call next handler ─────────────────────────────────────────────────
        start_ms = time.monotonic()
        try:
            response: Response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            # SC13.2.6 — error logs include stack traces and correlation IDs
            logger.error(
                "request_error",
                exc_info=True,
                extra={
                    "correlation_id": correlation_id,
                    "method": request.method,
                    "path": request.url.path,
                },
            )
            raise

        duration_ms = round((time.monotonic() - start_ms) * 1000, 1)

        # ── Log outbound response (SC13.2.5) ─────────────────────────────────
        level = logging.WARNING if response.status_code >= 400 else logging.INFO
        logger.log(
            level,
            "request_processed",
            extra={
                "correlation_id": correlation_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        # ── Propagate correlation ID to client (SC13.2.2) ────────────────────
        response.headers["X-Correlation-ID"] = correlation_id

        return response
