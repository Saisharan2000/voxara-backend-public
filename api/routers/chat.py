"""
Chat API Router

REST endpoints for knowledge agent chat.
Part of Track 9 Phase 9.4 - Knowledge Agent Chat.

Endpoints:
- POST /chat - Answer question using knowledge graph
- GET /chat/health - Health check
"""

import logging
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.services.knowledge_agent import (
    get_knowledge_agent,
    KnowledgeResponse,
    ValidationError,
    InsufficientCreditsError
)
from api.billing.credit_guard import (
    assert_sufficient_credits,
    deduct_credits,
    InsufficientCreditsError as CreditGuardInsufficientError,
)
from api.errors import ApiError
from core.database.connection import get_supabase_client
from api.services.search_engine import get_search_engine
from api.dependencies import get_current_user_id  # real auth — validates Bearer token
from api.entitlements.feature_gate import gate_feature
from api.entitlements.models import FeatureId, EnforcementSurface
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


# ============================================================================
# REQUEST/RESPONSE MODELS
# ============================================================================

class ChatRequest(BaseModel):
    """Request model for chat endpoint."""
    question: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="User's question (max 500 characters)",
        example="What did I learn about Python?"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "question": "What are the key concepts from my meeting notes?"
            }
        }


class ChatResponse(BaseModel):
    """Response model for chat endpoint."""
    answer: str = Field(..., description="Generated answer grounded in sources")
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score (0.0-1.0)"
    )
    sources: list = Field(..., description="List of source references")
    contradictions: list = Field(..., description="List of detected contradictions")
    reasoning_trace: list[str] = Field(
        ...,
        description="Step-by-step reasoning trace"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "answer": "Based on [Source 1], Python is used for web development and data science.",
                "confidence": 0.85,
                "sources": [
                    {
                        "id": "uuid",
                        "source_type": "knowledge_node",
                        "title": "Python Uses",
                        "content": "Python is great for web dev",
                        "relevance_score": 0.92,
                        "created_at": "2026-02-12T10:00:00Z"
                    }
                ],
                "contradictions": [],
                "reasoning_trace": [
                    "Query validated (length: 32 chars)",
                    "Rate limit check passed",
                    "Retrieved 3 sources via hybrid search",
                    "Detected 0 contradictions",
                    "Generated grounded answer using LLM",
                    "Calculated confidence: 0.85"
                ]
            }
        }


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    agent_ready: bool
    rate_limit_per_minute: int
    max_query_length: int


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post(
    "",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Answer question using knowledge graph",
    description="""
    Ask a question and get an answer grounded in your voice notes.
    
    **Features:**
    - Hybrid search retrieval (keyword + semantic)
    - Source attribution (citations)
    - Contradiction detection
    - Confidence scoring
    - Knowledge-only responses (no general AI chat)
    
    **Limits:**
    - Max query length: 500 characters
    - Max sources: 10
    - Rate limit: 10 queries/minute
    - Consumes 1 chat credit per query
    
    **Errors:**
    - 400: Invalid query (too long, empty)
    - 402: Insufficient chat credits
    - 429: Rate limit exceeded
    """
)
async def chat_query(
    request: ChatRequest,
    user_id: UUID = Depends(get_current_user_id)
) -> ChatResponse:
    """
    Answer user question using knowledge graph.
    
    Args:
        request: Chat request with question
        user_id: Authenticated user ID (from JWT)
    
    Returns:
        ChatResponse with answer, sources, contradictions, confidence
    
    Raises:
        HTTPException 400: Invalid query
        HTTPException 402: Insufficient credits
        HTTPException 429: Rate limit exceeded
        HTTPException 500: Internal server error
    """
    # Slice 11: Feature entitlement gate — DOCUMENT_QA requires Starter+
    gate_feature(user_id, FeatureId.DOCUMENT_QA, EnforcementSurface.REST)

    try:
        # Get dependencies
        supabase_client = get_supabase_client()
        search_engine = get_search_engine()
        agent = get_knowledge_agent(supabase_client, search_engine)

        # Resolve internal users.id from Supabase auth UID
        user_row = await run_sync(
            lambda: supabase_client.table('users')
            .select('id')
            .eq('supabase_user_id', str(user_id))
            .limit(1)
            .execute()
        )
        if not user_row.data:
            raise HTTPException(status_code=404, detail="User profile not found")
        internal_user_id = UUID(user_row.data[0]['id'])

        # Credit pre-check: verify user has ≥1 credit before hitting the LLM
        # Note: assert_sufficient_credits expects Supabase auth UUID (resolves internally)
        try:
            await run_sync(assert_sufficient_credits, user_id, 1)
        except CreditGuardInsufficientError as e:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=str(e),
            )
        except ApiError as e:
            raise HTTPException(status_code=e.status_code, detail=e.message)

        # Answer query
        logger.info(f"Processing chat query for user {internal_user_id}: {request.question[:50]}...")
        response = await agent.answer_query(
            question=request.question,
            user_id=internal_user_id,
            validate_credits=False  # N2: pre-check + deduction handled by this router; avoid double-deduct
        )

        # Credit deduction: 1 credit per successful chat query
        # Note: deduct_credits expects Supabase auth UUID (resolves internally)
        try:
            await run_sync(deduct_credits, user_id, 1, "chat_query", None)
            logger.info(f"Deducted 1 chat credit for user {user_id}")
        except Exception as deduct_err:
            # Log but do not fail the request — user already received answer
            logger.error(f"Credit deduction failed (non-fatal) for user {user_id}: {deduct_err}")

        # Convert to API response
        return ChatResponse(
            answer=response.answer,
            confidence=response.confidence,
            sources=[s.dict() for s in response.sources],
            contradictions=[c.dict() for c in response.contradictions],
            reasoning_trace=response.reasoning_trace
        )
    
    except ValidationError as e:
        logger.warning(f"Validation error for user {user_id}: {e}")
        
        # Check if it's a rate limit error
        if "rate limit" in str(e).lower():
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=str(e)
            )
        
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    
    except InsufficientCreditsError as e:
        logger.warning(f"Insufficient credits for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=str(e)
        )
    
    except Exception as e:
        logger.error(f"Chat query failed for user {user_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred processing your question. Please try again."
        )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Health check for chat service",
    description="Check if chat service is operational and get configuration."
)
async def chat_health() -> HealthResponse:
    """
    Health check for chat service.
    
    Returns current configuration and service status.
    """
    try:
        # Try to get agent (will fail if not properly initialized)
        supabase_client = get_supabase_client()
        search_engine = get_search_engine()
        agent = get_knowledge_agent(supabase_client, search_engine)
        
        return HealthResponse(
            status="healthy",
            agent_ready=True,
            rate_limit_per_minute=agent.RATE_LIMIT_PER_MINUTE,
            max_query_length=agent.MAX_QUERY_LENGTH
        )
    
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return HealthResponse(
            status="unhealthy",
            agent_ready=False,
            rate_limit_per_minute=0,
            max_query_length=0
        )
