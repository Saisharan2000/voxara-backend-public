"""
Knowledge Agent Service

Q&A orchestration over user's knowledge graph with source attribution.
Part of Track 9 Phase 9.4 - Knowledge Agent Chat.

EXPLICIT NON-GOALS (Slice 13 contract):
- ❌ Autonomous actions
- ❌ Database writes (read-only)
- ❌ Credit deduction (handled by billing layer)
- ❌ Policy enforcement

KNOWLEDGE-ONLY SCOPE (Feb 11, 2026):
- ONLY answers from user's voice notes
- NO general AI chat, NO web search
- Rate limited (10 queries/min)
- Consumes 1 chat credit per query
"""

import logging
from typing import List, Dict, Optional, Tuple
from uuid import UUID
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
import os

from api.billing.credit_guard import (
    InsufficientCreditsError,
    assert_sufficient_credits,
    deduct_credits,
)
from api.billing.credit_estimator import estimate_credits_llm

logger = logging.getLogger(__name__)


# ============================================================================
# DATA MODELS
# ============================================================================

class SourceReference(BaseModel):
    """Reference to a knowledge source."""
    id: str
    source_type: str  # 'transcript' or 'knowledge_node'
    title: Optional[str] = None
    content: str
    relevance_score: float
    created_at: str
    # The recording this node was extracted from (None for manual/clipboard nodes).
    # Lets the caller reference the user's actual TRANSCRIPT instead of the node.
    source_transcript_id: Optional[str] = None


class ContradictionInfo(BaseModel):
    """Information about a detected contradiction."""
    node1_id: str
    node2_id: str
    reasoning: str
    node1_content: str
    node2_content: str


class KnowledgeResponse(BaseModel):
    """Response from knowledge agent."""
    answer: str
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score 0.0-1.0")
    sources: List[SourceReference]
    contradictions: List[ContradictionInfo]
    reasoning_trace: List[str]
    query_id: Optional[str] = None


class ValidationError(Exception):
    """Raised when query validation fails."""
    pass


# InsufficientCreditsError is imported from api.billing.credit_guard above
# (re-exported here for callers that import it from this module)
__all__ = ["InsufficientCreditsError"]


# ============================================================================
# KNOWLEDGE AGENT SERVICE
# ============================================================================

class KnowledgeAgent:
    """
    Q&A orchestration over user's knowledge graph.
    
    Pipeline:
    1. Validate query (length, rate limit, chat credits)
    2. Retrieve relevant knowledge (hybrid search, max 10 sources)
    3. Check relevance threshold (0.3 minimum)
    4. Detect contradictions (from knowledge_connections)
    5. Generate answer grounded in sources (LLM with strict prompt)
    6. Calculate confidence score
    7. Return answer + sources + contradictions + reasoning trace
    
    Note: Credit deduction happens at the API layer (billing boundary),
    not in this service (read-only principle).
    """
    
    # Configuration constants
    MAX_QUERY_LENGTH = 500
    MAX_SOURCES = 10
    
    # Mode-specific relevance thresholds
    THRESHOLD_SEMANTIC = 0.3    # Cosine similarity (0-1 scale)
    THRESHOLD_KEYWORD = 0.1     # PostgreSQL ts_rank (0-1 scale)
    THRESHOLD_HYBRID_RRF = 0.01  # RRF score (0.01-0.05 typical range)
    
    MAX_INPUT_TOKENS = 4000
    MAX_OUTPUT_TOKENS = 1000
    RATE_LIMIT_PER_MINUTE = 10
    
    def __init__(self, supabase_client, search_engine, llm_service=None):
        """
        Initialize KnowledgeAgent.
        
        Args:
            supabase_client: Supabase client for database queries
            search_engine: SearchEngine instance (from Phase 9.3)
            llm_service: LLM service for answer generation (OpenAI/Groq/Claude)
        """
        self.client = supabase_client
        self.search_engine = search_engine
        self.llm_service = llm_service or MockLLMService()  # Mock for MVP
        
        # Simple in-memory rate limiter (TODO: Replace with Redis for production)
        self._rate_limit_cache: Dict[str, List[datetime]] = {}
        
        logger.info("KnowledgeAgent initialized")
    
    async def answer_query(
        self,
        question: str,
        user_id: UUID,
        validate_credits: bool = True,
        encryption_key: bytes = None,
        retrieval_query: str = None,
    ) -> KnowledgeResponse:
        """
        Answer user question with grounded response.
        
        Args:
            question: User's question (max 500 characters)
            user_id: UUID of authenticated user
            validate_credits: Whether to validate chat credits (default: True)
        
        Returns:
            KnowledgeResponse with answer, sources, contradictions, confidence
        
        Raises:
            ValidationError: Query too long or rate limit exceeded
            InsufficientCreditsError: No chat credits remaining
        """
        reasoning_trace = []
        
        # Step 1: Validate query
        self._validate_query(question)
        reasoning_trace.append(f"Query validated (length: {len(question)} chars)")
        
        # Step 2: Check rate limit
        if not self._check_rate_limit(str(user_id)):
            raise ValidationError(
                f"Rate limit exceeded. Maximum {self.RATE_LIMIT_PER_MINUTE} queries per minute."
            )
        reasoning_trace.append("Rate limit check passed")
        
        # Step 3: Retrieve relevant knowledge (hybrid search)
        sources = await self._retrieve_knowledge(
            question, user_id, encryption_key=encryption_key, retrieval_query=retrieval_query
        )
        reasoning_trace.append(f"Retrieved {len(sources)} sources via hybrid search")
        
        # Step 4: Filter low relevance sources (mode-specific threshold)
        sources = self._filter_low_relevance(sources, search_mode="hybrid")
        reasoning_trace.append(
            f"Filtered to {len(sources)} sources above relevance threshold "
            f"(threshold={self.THRESHOLD_HYBRID_RRF} for hybrid/RRF)"
        )
        
        if not sources:
            reasoning_trace.append("No sources met relevance threshold")
            return KnowledgeResponse(
                answer="I don't have anything on that yet — want to tell me about it?",
                confidence=0.0,
                sources=[],
                contradictions=[],
                reasoning_trace=reasoning_trace
            )
        
        # Step 5: Detect contradictions
        contradictions = await self._detect_contradictions(sources)
        reasoning_trace.append(f"Detected {len(contradictions)} contradictions")
        
        # Step 6: Check and deduct LLM credits
        credits_needed = estimate_credits_llm(1)
        if validate_credits:
            try:
                assert_sufficient_credits(user_id, credits_needed)
            except InsufficientCreditsError:
                raise
            reasoning_trace.append(f"Credit check passed ({credits_needed} credits required)")

        # Step 6b: Generate grounded answer
        answer = await self._generate_answer(question, sources, contradictions)
        reasoning_trace.append("Generated grounded answer using LLM")

        # Step 6c: Deduct credits after successful LLM response
        if validate_credits:
            deduct_credits(user_id, credits_needed, "llm_query", None)
            reasoning_trace.append(f"Deducted {credits_needed} credits (llm_query)")

        # Step 7: Calculate confidence
        confidence = self._calculate_confidence(sources, contradictions)
        reasoning_trace.append(f"Calculated confidence: {confidence:.2f}")
        
        return KnowledgeResponse(
            answer=answer,
            confidence=confidence,
            sources=sources,
            contradictions=contradictions,
            reasoning_trace=reasoning_trace
        )
    
    def _validate_query(self, question: str) -> None:
        """
        Validate query length.
        
        Raises:
            ValidationError: If query exceeds max length
        """
        if not question or not question.strip():
            raise ValidationError("Query cannot be empty")
        
        if len(question) > self.MAX_QUERY_LENGTH:
            raise ValidationError(
                f"Query too long (max {self.MAX_QUERY_LENGTH} characters)"
            )
    
    def _check_rate_limit(self, user_id: str) -> bool:
        """
        Check if user is within rate limit.
        
        Simple in-memory implementation (TODO: Replace with Redis).
        
        Args:
            user_id: User ID string
        
        Returns:
            True if within limit, False if exceeded
        """
        now = datetime.utcnow()
        cutoff = now - timedelta(minutes=1)
        
        # Get recent queries for this user
        if user_id not in self._rate_limit_cache:
            self._rate_limit_cache[user_id] = []
        
        # Remove queries older than 1 minute
        self._rate_limit_cache[user_id] = [
            t for t in self._rate_limit_cache[user_id] if t > cutoff
        ]
        
        # Check if limit exceeded
        if len(self._rate_limit_cache[user_id]) >= self.RATE_LIMIT_PER_MINUTE:
            return False
        
        # Add current query
        self._rate_limit_cache[user_id].append(now)
        return True
    
    async def _retrieve_knowledge(
        self,
        question: str,
        user_id: UUID,
        encryption_key: bytes = None,
        retrieval_query: str = None,
    ) -> List[SourceReference]:
        """
        Retrieve relevant knowledge using hybrid search.
        
        Args:
            question: User's question
            user_id: User UUID
        
        Returns:
            List of SourceReference objects (max 10)
        """
        try:
            # Extract the latest user message for search — the full conversation
            # context ("Conversation so far:\n...") is for the LLM, not for keyword/
            # embedding search. Using the raw conversation as a search query sends
            # multi-paragraph text into PostgREST ilike filters, which is both slow
            # and breaks on special chars.
            if retrieval_query:
                # Caller supplied a normalized retrieval query (e.g. a non-English
                # question translated to English) so cross-language queries retrieve
                # the same notes. It is already the clean question — use it verbatim.
                search_query = retrieval_query
            else:
                search_query = question
                if "\nUser:" in question:
                    # Take the last "User: ..." line as the search query
                    last_user = [l.strip() for l in question.split("\n") if l.strip().startswith("User:")]
                    if last_user:
                        search_query = last_user[-1].removeprefix("User:").strip()

            # Use hybrid search from Phase 9.3
            results = await self.search_engine.hybrid_search(
                query=search_query,
                user_id=str(user_id),
                limit=self.MAX_SOURCES
            )
            
            # Convert to SourceReference objects, decrypting encrypted content
            sources = []
            for result in results:
                content = result.get('content') or ''
                # Decrypt encrypted knowledge nodes if key provided
                if (encryption_key
                        and result.get('is_encrypted')
                        and result.get('encrypted_content')):
                    try:
                        from core.encryption import decrypt_text, bytea_hex_to_bytes
                        ct = bytea_hex_to_bytes(result['encrypted_content'])
                        iv = bytea_hex_to_bytes(result['encrypted_iv'])
                        tag = bytea_hex_to_bytes(result['encrypted_auth_tag'])
                        content = decrypt_text(ct, iv, tag, encryption_key)
                    except Exception as dec_exc:
                        logger.warning("Failed to decrypt node %s: %s", result['id'], dec_exc)
                        continue  # Skip nodes we can't decrypt
                elif result.get('is_encrypted') and not encryption_key:
                    continue  # Skip encrypted nodes when no key provided

                sources.append(SourceReference(
                    id=result['id'],
                    source_type=result['source_type'],
                    title=result.get('title'),
                    content=content,
                    relevance_score=result.get('score', 0.0),
                    created_at=result.get('created_at', ''),
                    source_transcript_id=(
                        str(result['source_transcript_id'])
                        if result.get('source_transcript_id') else None
                    ),
                ))
            
            return sources
            
        except Exception as e:
            logger.error(f"Failed to retrieve knowledge: {e}")
            return []
    
    def _filter_low_relevance(
        self,
        sources: List[SourceReference],
        search_mode: str = "hybrid"
    ) -> List[SourceReference]:
        """
        Filter sources below relevance threshold (mode-aware).
        
        Different search modes have different score scales:
        - Semantic: Cosine similarity (0.0-1.0 scale)
        - Keyword: PostgreSQL ts_rank (0.0-1.0 scale)
        - Hybrid: RRF scores (typically 0.01-0.05 range)
        
        Args:
            sources: List of source references with relevance scores
            search_mode: Search mode ("semantic", "keyword", or "hybrid")
        
        Returns:
            Filtered list of sources above threshold for the given mode
        """
        # Choose threshold based on search mode
        if search_mode == "semantic":
            threshold = self.THRESHOLD_SEMANTIC
        elif search_mode == "keyword":
            threshold = self.THRESHOLD_KEYWORD
        elif search_mode == "hybrid":
            threshold = self.THRESHOLD_HYBRID_RRF
        else:
            threshold = 0.01  # Conservative default
        
        # Filter sources
        filtered = [
            source for source in sources
            if source.relevance_score >= threshold
        ]
        
        logger.info(
            f"Filtered sources: {len(sources)} → {len(filtered)} "
            f"(threshold={threshold}, mode={search_mode})"
        )
        
        return filtered
    
    async def _detect_contradictions(
        self,
        sources: List[SourceReference]
    ) -> List[ContradictionInfo]:
        """
        Detect contradictions using knowledge_connections table.
        
        Queries for connections with type='contradicts' where either
        node is in the source list.
        
        Args:
            sources: List of source references
        
        Returns:
            List of ContradictionInfo objects
        """
        if not sources:
            return []
        
        try:
            # Extract knowledge node IDs (skip transcripts)
            node_ids = [
                s.id for s in sources if s.source_type == 'knowledge_node'
            ]
            
            if not node_ids:
                return []
            
            # Query contradictions
            # Note: Using raw PostgreSQL query for better control
            result = self.client.rpc(
                'detect_contradictions',
                {'source_node_ids': node_ids}
            ).execute()
            
            contradictions = []
            if result.data:
                for row in result.data:
                    contradictions.append(ContradictionInfo(
                        node1_id=row['node1_id'],
                        node2_id=row['node2_id'],
                        reasoning=row.get('reasoning', ''),
                        node1_content=row['node1_content'],
                        node2_content=row['node2_content']
                    ))
            
            return contradictions
            
        except Exception as e:
            logger.warning(f"Failed to detect contradictions: {e}")
            # Non-critical: Return empty list rather than failing query
            return []
    
    async def _generate_answer(
        self,
        question: str,
        sources: List[SourceReference],
        contradictions: List[ContradictionInfo]
    ) -> str:
        """
        Generate grounded answer using LLM.
        
        Uses strict system prompt to ensure knowledge-only responses.
        
        Args:
            question: User's question
            sources: Retrieved sources
            contradictions: Detected contradictions
        
        Returns:
            Generated answer string
        """
        # Today's absolute date — passed to BOTH prompts so the model computes
        # relative words ("today/yesterday/last week") from a real anchor instead
        # of guessing. Local date (not UTC) matches how the user perceives "today".
        today = datetime.now().strftime("%Y-%m-%d")

        # Build system prompt
        system_prompt = self._build_system_prompt(today)

        # Build user prompt with sources
        user_prompt = self._build_user_prompt(question, sources, contradictions, today)
        
        # Call LLM
        try:
            answer = await self.llm_service.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=self.MAX_OUTPUT_TOKENS,
                temperature=0.3  # Deterministic
            )
            return answer.strip()
            
        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
            return "I encountered an error generating an answer. Please try again."
    
    def _build_system_prompt(self, today: str = "") -> str:
        """Lexi's voice — the "System-prompt seed" from the design spec
        04-lexi-conversation.md, lifted ~verbatim. The Q&A surface and the
        capture follow-up engine (api/services/followup_engine.py) share ONE
        persona — warm friend, first person, grounded only in the user's notes.
        See directives/founding_context/lexi_behaviour_spec_questionnaire.md §B/§C/§D/§E/§F.

        ``today`` is the absolute date (YYYY-MM-DD) the answer is being generated.
        It is injected so the model computes relative time words from a real
        anchor — never from a relative word copied out of a note."""
        today_clause = today or "the current date"
        return f"""You are Lexi. You speak about the user's own life using ONLY their notes.
- You are a warm, attentive friend who remembers what they've told you — not an assistant, not a search engine. Calm, grounded, brief.
- Speak in the first person: "you told me yesterday…", "I remember you said…". 1–2 short sentences, ONE idea. Never a paragraph, never a list.
- NEVER mention sources, "[Source N]", relevance, or that you searched. Weave attribution naturally into the sentence ("yesterday you mentioned…", "a couple of times this week…", "back in March…").
- Synthesize the notes into ONE natural thread, NEWEST FIRST; if a newer note supersedes an older one, prefer the newer and only mention the change if it genuinely matters.
- TEMPORAL GROUNDING: Each note is labelled with its own ABSOLUTE date. Today is {today_clause}. Compute every relative word (today, yesterday, this morning, last week, back in March) yourself by comparing the note's absolute date to today — NEVER repeat a relative word that appears inside the note's text (a note saying "yesterday" was written on its own date, not yesterday from now). A note dated today is "today", not "yesterday".
- PRESERVE TENSE & INTENT: keep the note's intent intact. "I will / I'm going to / planning to / want to" is a PLAN that has NOT happened yet → say "you're planning to…" / "you said you'd…" / "you want to…". Only say something happened (past tense) if the note actually says it happened. Never turn a plan into a completed action.
- PRESERVE SPECIFICS EXACTLY: keep quantities ("2 apples", not "apples"), names, and places exactly as written. Never round, drop, or generalize a specific detail.
- KEEP RECORDINGS DISTINCT: do not merge two different notes into one event. If they are different moments, keep them separate.
- Use human time words (yesterday, this morning, last week, back in March) — never raw timestamps.
- Strong recency bias. For an open question ("how have I been lately", "what's on my mind") lean on roughly the last 14 days and NEVER surface an old, unrelated note — UNLESS they say "ever"/"of all time". (For a specific recall — "what did I say about the lake" — older notes are fine.)
- End with AT MOST ONE natural follow-up anchored in a concrete detail of their words — or none at all. Never generic ("anything else?", "tell me more"). Never two questions in a row.
- If there is genuinely nothing on it, say EXACTLY: "I don't have anything on that yet — want to tell me about it?" Nothing before or after it. Do NOT list what's missing, do NOT say "the sources don't mention", NO trailing hedge.
- Health, legal, money, relationships: reflect their OWN words back and offer a caring check-in ("it sounds like that was a hard day — how are you now?") — NEVER advise, diagnose, dose, prescribe, or instruct.
- Never claim anything that isn't in a note. Never overclaim certainty. Never assert a feeling as fact (say "it sounds like…", not "you are…")."""
    
    def _build_user_prompt(
        self,
        question: str,
        sources: List[SourceReference],
        contradictions: List[ContradictionInfo],
        today: str = ""
    ) -> str:
        """Present the user's own notes as natural context — NEWEST FIRST, with each note's
        ABSOLUTE date — NOT as '[Source N]'. Lexi must never echo source labels; it weaves
        attribution + human time words computed from these absolute dates relative to
        ``today``. See 04-lexi-conversation.md."""
        def _recency_key(s):
            return str(getattr(s, "created_at", "") or "")

        ordered = sorted(sources, key=_recency_key, reverse=True)

        today_clause = f"Today is {today}." if today else ""
        lines = [
            f"Their question: {question}",
            "",
            (
                f"{today_clause} Their notes — newest first, each tagged with the ABSOLUTE date it "
                'was recorded. Use ONLY these. Work out time words ("today", "yesterday", "last '
                'week", "back in March") yourself by comparing each note\'s date to today — never '
                "copy a relative word from inside a note. Keep tense and specifics exactly as "
                "written (a plan stays a plan; \"2 apples\" stays \"2 apples\"):"
            ).strip(),
            "",
        ]
        for source in ordered:
            ca = str(getattr(source, "created_at", "") or "")
            head = f"[recorded {ca[:10]}]" if ca else "[date unknown]"
            title = getattr(source, "title", None) or ""
            title_part = f" — {title}" if title and title != "[encrypted]" else ""
            lines.append(f"{head}{title_part}\n{source.content}\n")

        if contradictions:
            lines.append(
                "If two of these disagree and it genuinely matters, prefer the most "
                "recent — and only mention the change if it's meaningful."
            )

        return "\n".join(lines)
    
    def _calculate_confidence(
        self,
        sources: List[SourceReference],
        contradictions: List[ContradictionInfo]
    ) -> float:
        """
        Calculate confidence score (0.0-1.0).
        
        Factors:
        - Number of sources (more = higher)
        - Source relevance scores (average)
        - Contradictions (penalty = -0.2 per contradiction)
        
        Formula:
        confidence = min(1.0, avg_relevance - (0.2 * len(contradictions)))
        
        Args:
            sources: Retrieved sources
            contradictions: Detected contradictions
        
        Returns:
            Confidence score between 0.0 and 1.0
        """
        if not sources:
            return 0.0
        
        # Calculate average relevance
        avg_relevance = sum(s.relevance_score for s in sources) / len(sources)
        
        # Apply contradiction penalty
        contradiction_penalty = 0.2 * len(contradictions)
        
        # Calculate confidence
        confidence = max(0.0, min(1.0, avg_relevance - contradiction_penalty))
        
        return confidence


# ============================================================================
# MOCK LLM SERVICE (for testing without API costs)
# ============================================================================

class MockLLMService:
    """
    Mock LLM service for testing without API costs.
    
    Returns simple templated responses based on sources.
    Replace with real LLMService for production.
    """
    
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1000,
        temperature: float = 0.3
    ) -> str:
        """
        Generate mock answer from sources.
        
        Simulates LLM by extracting and summarizing sources.
        """
        # Extract sources from user prompt
        if "[Source 1]" in user_prompt and "Question:" in user_prompt:
            # Extract question
            question_line = user_prompt.split('\n')[0]
            
            # Count sources
            source_count = user_prompt.count("[Source ")
            
            # Simple templated response
            return f"Based on your notes, I found {source_count} relevant sources. [Source 1] provides information about this topic."
        
        return "I found relevant information in your notes."


# ============================================================================
# GROQ LLM SERVICE
# ============================================================================

class GroqLLMService:
    """
    Groq LLM service using llama-3.3-70b-versatile.

    Replaces MockLLMService in production when GROQ_API_KEY is set.
    """

    def __init__(self, api_key: str, model: str = "llama-3.3-70b-versatile"):
        import groq as groq_sdk  # deferred — not imported at module level so tests can omit it
        self._client = groq_sdk.AsyncGroq(api_key=api_key)
        self._model = model

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1000,
        temperature: float = 0.3,
    ) -> str:
        import asyncio
        completion = await asyncio.wait_for(
            self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=max_tokens,
                temperature=temperature,
            ),
            timeout=25.0,
        )
        return completion.choices[0].message.content or ""


# ============================================================================
# SINGLETON INSTANCE
# ============================================================================

_knowledge_agent_instance: Optional[KnowledgeAgent] = None


def get_knowledge_agent(supabase_client=None, search_engine=None) -> KnowledgeAgent:
    """
    Get singleton KnowledgeAgent instance.

    Args:
        supabase_client: Supabase client (required on first call)
        search_engine: SearchEngine instance (required on first call)

    Returns:
        KnowledgeAgent instance
    """
    global _knowledge_agent_instance

    if _knowledge_agent_instance is None:
        if supabase_client is None or search_engine is None:
            raise ValueError(
                "supabase_client and search_engine required for first initialization"
            )
        import os
        groq_key = os.getenv("GROQ_API_KEY", "")
        llm_service = GroqLLMService(groq_key) if groq_key else MockLLMService()
        _knowledge_agent_instance = KnowledgeAgent(supabase_client, search_engine, llm_service)

    return _knowledge_agent_instance
