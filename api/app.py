"""
FastAPI application entrypoint for Slice 7 (REST API Layer).

This is a thin HTTP adapter that routes requests to frozen domain slices.
NO business logic. NO state. NO policy enforcement.
"""

import os
import logging
from pathlib import Path

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from api.routers import health, sessions, dictation, editing, streaming, delete, legal, s3, transcripts, knowledge, search, chat, lexi, users, grievances, usage, notifications, stt, consent, preferences, capture
from api.routers import feedback as feedback_router
from api.routers import mailing_list as mailing_list_router
from core.middleware.logging import LoggingMiddleware
from api.routes import billing, webhooks, analytics
from auth import endpoints as auth_endpoints
from infra.supabase.client import init_supabase
from core.jobs import init_scheduler, shutdown_scheduler

logger = logging.getLogger(__name__)


# ============================================================================
# Track 6: Dependency providers moved to api/dependencies.py
# ============================================================================


# ============================================================================
# APPLICATION SETUP
# ============================================================================

def create_app() -> FastAPI:
    """
    Create and configure FastAPI application.

    Returns:
        Configured FastAPI app instance.
    """
    # Track 27 Phase 27.0 — Sentry crash reporting
    # Silently disabled when SENTRY_DSN is absent (local dev / CI)
    _sentry_dsn = os.getenv("SENTRY_DSN", "")
    if _sentry_dsn:
        sentry_sdk.init(
            dsn=_sentry_dsn,
            integrations=[StarletteIntegration(), FastApiIntegration()],
            traces_sample_rate=0.1,
            profiles_sample_rate=0.0,
            environment=os.getenv("APP_ENV", "production"),
            release=os.getenv("APP_VERSION", "1.0.0"),
        )
        logger.info("[OK] Sentry initialized (env=%s)", os.getenv("APP_ENV", "production"))

    app = FastAPI(
        title="Voice Notes API",
        description="REST API for voice-based note editing",
        version="1.0.0"
    )

    # Request tracing — correlation IDs on every request (Track 13 Phase 13.2)
    app.add_middleware(LoggingMiddleware)

    # CORS — N3: wildcard + credentials=True is invalid per CORS spec (browsers reject it).
    # Read explicit origins from env; fall back to wildcard (credentials disabled) for dev.
    _cors_origins_env = os.getenv("CORS_ORIGINS", "")
    _cors_origins = [o.strip() for o in _cors_origins_env.split(",") if o.strip()]
    _use_credentials = bool(_cors_origins)  # only set True when origins are explicit
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins if _cors_origins else ["*"],
        allow_credentials=_use_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Initialize Supabase client and job scheduler
    @app.on_event("startup")
    async def startup_event():
        init_supabase()
        logger.info("[OK] Supabase client initialized")
        
        # Track 10: Initialize analytics job scheduler
        init_scheduler()
        logger.info("[OK] Analytics job scheduler initialized")
    
    # Shutdown job scheduler + drain active WebSocket connections gracefully
    @app.on_event("shutdown")
    async def shutdown_event():
        import asyncio
        from streaming.websocket import get_active_websockets

        # Send close frame 1001 (going away) to all active WS connections
        active = list(get_active_websockets())
        if active:
            logger.info("[SHUTDOWN] Draining %d active WebSocket connection(s)…", len(active))
            async def _close(ws):
                try:
                    await ws.close(code=1001)
                except Exception:
                    pass
            await asyncio.gather(*(_close(ws) for ws in active), return_exceptions=True)
            await asyncio.sleep(5)  # grace period for in-flight audio to flush
            logger.info("[SHUTDOWN] WebSocket drain complete")

        shutdown_scheduler()
        logger.info("[OK] Analytics job scheduler shutdown")

    # --- Static legal pages (/terms and /privacy) ---
    _static_dir = Path(__file__).parent.parent / "static"

    @app.get("/terms", response_class=HTMLResponse, include_in_schema=False)
    async def terms_page():
        f = _static_dir / "terms.html"
        return HTMLResponse(content=f.read_text(encoding="utf-8") if f.exists() else "<h1>Terms coming soon</h1>")

    @app.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
    async def privacy_page():
        f = _static_dir / "privacy.html"
        return HTMLResponse(content=f.read_text(encoding="utf-8") if f.exists() else "<h1>Privacy Policy coming soon</h1>")

    @app.get("/privacy-technical", response_class=HTMLResponse, include_in_schema=False)
    async def privacy_technical_page():
        f = _static_dir / "privacy-technical.html"
        return HTMLResponse(content=f.read_text(encoding="utf-8") if f.exists() else "<h1>Technical Privacy Supplement coming soon</h1>")

    @app.get("/support", response_class=HTMLResponse, include_in_schema=False)
    async def support_page():
        f = _static_dir / "support.html"
        return HTMLResponse(content=f.read_text(encoding="utf-8") if f.exists() else "<h1>Support coming soon</h1>")

    # Register routers (order matters for OpenAPI docs)
    app.include_router(health.router, tags=["Health"])
    app.include_router(sessions.router, prefix="/sessions", tags=["Sessions"])
    app.include_router(dictation.router, tags=["Dictation"])
    app.include_router(editing.router, tags=["Editing"])
    app.include_router(streaming.router, tags=["Streaming"])
    
    # Track 8: Soft-delete management
    app.include_router(delete.router, tags=["Delete"])
    
    # Track 8 Phase 8.2: Legal consent system
    app.include_router(legal.router, tags=["Legal"])
    
    # Track 8 Phase 8.4: S3 presigned URLs
    app.include_router(s3.router, tags=["S3"])
    
    # Phase 2: Deepgram batch STT for non-English Premium
    app.include_router(stt.router, tags=["STT"])

    # Track 9 Phase 9.1: Transcript Service
    app.include_router(transcripts.router, tags=["Transcripts"])
    
    # Track 9 Phase 9.2: Knowledge Node Service
    app.include_router(knowledge.router, tags=["Knowledge"])
    
    # Track 9 Phase 9.3: Knowledge Search Engine
    app.include_router(search.router, tags=["Search"])
    
    # Track 9 Phase 9.4: Knowledge Agent Chat
    app.include_router(chat.router, tags=["Chat"])

    # Phase 21.0: Lexi Voice Assistant
    app.include_router(lexi.router, tags=["Lexi"])

    # Conversational Capture retention feature — type-A reflection (free-tier)
    app.include_router(capture.router, tags=["Capture"])

    # Track 25: User account management (DELETE /users/me hard delete)
    app.include_router(users.router, tags=["Users"])

    # Track 26: Legal compliance — grievances (Indian IT Rules 2021)
    app.include_router(grievances.router, tags=["Grievances"])
    
    # Track 23 Phase 23.1: In-app feedback
    app.include_router(feedback_router.router, tags=["Feedback"])

    # CP2: Mailing-list opt-in (+50 Lexi/month while subscribed)
    app.include_router(mailing_list_router.router, tags=["Mailing List"])
    
    # Bug Fix 2: Usage summary for UsageScreen
    app.include_router(usage.router, tags=["Usage"])

    # Track 10 Phase 10.2: Analytics Dashboard
    app.include_router(analytics.router, tags=["Analytics"])
    # Track 43 Phase 5: Founder cost analytics
    app.include_router(analytics.founder_router, tags=["Founder"])
    
    # Track 6: Register previously blocked routers
    app.include_router(auth_endpoints.router, tags=["Authentication"])
    app.include_router(billing.router, tags=["Billing"])
    app.include_router(webhooks.router, tags=["Webhooks"])
    app.include_router(webhooks.revenuecat_router, tags=["Webhooks"])

    # Track 42: Push Notifications
    app.include_router(notifications.router, tags=["Notifications"])

    # Path B Stage 3: Cryptographic consent
    app.include_router(consent.router, tags=["Consent"])

    # v1.0: User preferences (cross-device streak sync, Premium)
    app.include_router(preferences.router, tags=["Preferences"])

    return app


# Application instance (used by uvicorn)
app = create_app()
