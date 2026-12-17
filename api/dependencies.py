"""
Dependency injection for Slice 7.

Provides singleton instances of frozen domain slices.
All real state lives in Slice 6 (SessionManager).
"""
from fastapi import Depends
from uuid import UUID
from core.session.manager import InMemorySessionManager
from core.orchestrator.orchestrator import RuleBasedExecutionOrchestrator
from core.routing.rule_based_router import RuleBasedUtteranceRouter
from core.agents.editing.rule_based_agent import RuleBasedEditingAgent

# Track 6: Billing dependencies (Stripe removed — Phase 12.0)
from api.billing.service import BillingService
from api.persistence.billing_repo import BillingRepository

# Platform Billing imports (Slice 12 Rework)
from api.billing.platform_adapter import PlatformBillingAdapter
from api.billing.google_play_verifier import GooglePlayVerifier
from api.billing.apple_receipt_verifier import AppleReceiptVerifier
from api.billing_boundary.deduplicator import InMemoryEventDeduplicator

# Slice 11 Orchestrator (for billing state transitions)
from api.jobs.orchestrator import StateTransitionOrchestrator, create_orchestrator
from api.jobs.billing_fact_consumer import BillingFactConsumer

import os

from api.middleware.auth import get_current_user


# ============================================================================
# AUTH DEPENDENCIES (shared across all routers)
# ============================================================================

async def get_current_user_id(
    current_user: dict = Depends(get_current_user),
) -> UUID:
    """
    Real auth dependency — validates Bearer token via Supabase and returns user UUID.

    Replaces all per-router `get_current_user_id()` stubs that returned a hardcoded UUID.
    Routes declare:  user_id: UUID = Depends(get_current_user_id)
    """
    return UUID(current_user["user_id"])


async def get_current_user_id_str(
    current_user: dict = Depends(get_current_user),
) -> str:
    """String variant used by routers whose handlers accept a plain str user_id."""
    return current_user["user_id"]


# Singleton instances (OK for adapters - no mutable shared state)
_session_manager = InMemorySessionManager()
_orchestrator = RuleBasedExecutionOrchestrator()
_state_transition_orchestrator = create_orchestrator()  # Slice 11 billing orchestrator
_router = RuleBasedUtteranceRouter()
_editing_agent = RuleBasedEditingAgent()

# Singleton PersistentSessionManager — shared between the streaming router
# and the streaming adapters so session ownership lookups always work.
from auth.session_persistence import PersistentSessionManager as _PSM
_persistent_session_manager = _PSM()


def get_persistent_session_manager() -> _PSM:
    """
    Get the shared PersistentSessionManager singleton.

    Both the WebSocket streaming router (which creates sessions) and the
    streaming adapters (which look up session ownership) MUST use this
    same instance — otherwise ownership checks always return None.
    """
    return _persistent_session_manager


def get_session_manager() -> InMemorySessionManager:
    """
    Get session manager instance (Slice 6).
    
    Returns:
        Singleton SessionManager instance.
    """
    return _session_manager


def get_orchestrator() -> RuleBasedExecutionOrchestrator:
    """
    Get execution orchestrator instance (Slice 5).
    
    Returns:
        Singleton RuleBasedExecutionOrchestrator instance.
    """
    return _orchestrator


def get_state_transition_orchestrator() -> StateTransitionOrchestrator:
    """
    Get state transition orchestrator instance (Slice 11).
    
    Returns:
        Singleton StateTransitionOrchestrator instance for billing state transitions.
    """
    return _state_transition_orchestrator


def get_billing_fact_consumer(
    orchestrator: StateTransitionOrchestrator = Depends(get_state_transition_orchestrator)
) -> BillingFactConsumer:
    """
    Get billing fact consumer instance.
    
    Consumes BillingFacts from Slice 12 and forwards to Slice 11 orchestrator.
    """
    return BillingFactConsumer(orchestrator=orchestrator)


def get_router() -> RuleBasedUtteranceRouter:
    """
    Get utterance router instance (Slice 3B).
    
    Returns:
        Singleton RuleBasedUtteranceRouter instance.
    """
    return _router


def get_editing_agent() -> RuleBasedEditingAgent:
    """
    Get editing agent instance (Slice 4).
    
    Returns:
        Singleton RuleBasedEditingAgent instance.
    """
    return _editing_agent


# Track 6: Billing dependency providers (Phase 12.0 — Stripe removed)
def get_billing_repo() -> BillingRepository:
    """Get the singleton Billing repository."""
    return BillingRepository()


def get_billing_service(
    billing_repo: BillingRepository = Depends(get_billing_repo),
    orchestrator: StateTransitionOrchestrator = Depends(get_state_transition_orchestrator),
) -> BillingService:
    """Get the singleton Billing service (RevenueCat-backed, Stripe removed)."""
    return BillingService(
        billing_repo=billing_repo,
        orchestrator=orchestrator,
    )


# Platform Billing dependency providers (Slice 12 Rework)
def get_platform_billing_adapter() -> PlatformBillingAdapter:
    """
    Get the singleton Platform Billing Adapter.
    
    Handles Android (Google Play) and iOS (Apple App Store) receipt verification.
    """
    # Google Play verifier
    package_name = os.getenv("GOOGLE_PLAY_PACKAGE_NAME", "com.voicenotesai.app")
    google_verifier = GooglePlayVerifier(package_name=package_name)
    
    # Apple receipt verifier
    apple_secret = os.getenv("APPLE_SHARED_SECRET", "")
    apple_sandbox = os.getenv("APPLE_USE_SANDBOX", "true").lower() == "true"
    apple_verifier = AppleReceiptVerifier(
        shared_secret=apple_secret,
        sandbox=apple_sandbox
    )
    
    # Deduplicator (reuse existing pattern)
    deduplicator = InMemoryEventDeduplicator(ttl_hours=72)
    
    return PlatformBillingAdapter(
        google_verifier=google_verifier,
        apple_verifier=apple_verifier,
        deduplicator=deduplicator
    )

