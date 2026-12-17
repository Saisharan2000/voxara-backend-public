"""
Knowledge Search Engine

Implements hybrid search combining:
- Keyword search (PostgreSQL tsvector full-text search)
- Semantic search (pgvector cosine similarity)
- Hybrid search (Reciprocal Rank Fusion algorithm)

Part of Track 9 Phase 9.3 - Knowledge Search Engine
"""

from typing import List, Dict, Any, Optional
from uuid import UUID
from datetime import datetime, timezone
import logging

from supabase import Client

from api.services.embedding_service import get_embedding_service

logger = logging.getLogger(__name__)


class SearchEngine:
    """
    Unified search engine for transcripts and knowledge nodes.
    
    Supports three search modes:
    1. KEYWORD - Fast full-text search using PostgreSQL tsvector
    2. SEMANTIC - Conceptual search using pgvector cosine similarity
    3. HYBRID - Combined ranking using Reciprocal Rank Fusion (RRF)
    
    **RRF Score Ranges (Expected):**
    - Top result (rank 1): ~0.016
    - Top 5 results: 0.015 - 0.016
    - Top 10 results: 0.014 - 0.016
    - Top 20 results: 0.012 - 0.016
    
    **Score Interpretation:**
    - Scores < 0.01: Low relevance (filter out)
    - Scores 0.01 - 0.014: Moderate relevance
    - Scores > 0.014: High relevance
    
    **RRF Formula:** score = Σ(1 / (k + rank)) where k=60
    
    **Important:** RRF scores are rank-based, not similarity-based.
    Do NOT compare directly to cosine similarity scores (0-1 scale).
    Different search modes require different relevance thresholds.
    """
    
    # RRF constant (k=60 is standard from research literature)
    RRF_K = 60
    RRF_RELEVANCE_THRESHOLD = 0.01  # Below this = irrelevant

    # Recency re-ranking (diary retrieval): among equally-relevant matches, prefer
    # RECENT notes. This addresses the "asked about my recent TODOs, got old notes"
    # bug — retrieval had NO recency signal, so an old topically-similar note ranked
    # equal to a fresh one. The relevance FLOOR is untouched (recency changes ORDER
    # only), so an old-but-relevant note still surfaces for "…ever/of all time"
    # queries, just ranked below fresher ones. A note this many days old is weighted
    # 0.5 on the decay term; oldest notes keep RECENCY_FLOOR of their score.
    # Calibrated to the app's "strong recency bias, ~last 14 days" prompt intent.
    RECENCY_HALF_LIFE_DAYS = 30.0
    RECENCY_FLOOR = 0.4
    
    def __init__(self, supabase_client: Client):
        """
        Initialize SearchEngine.
        
        Args:
            supabase_client: Supabase client for database queries
        """
        self.client = supabase_client
        self.embedding_service = get_embedding_service()
    
    async def keyword_search(
        self,
        query: str,
        user_id: UUID,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Full-text keyword search across transcripts and knowledge nodes.
        
        Uses PostgreSQL tsvector with ts_rank for relevance scoring.
        Fast (<50ms) with GIN indexes on search_vector columns.
        
        Args:
            query: Search query string
            user_id: User performing the search
            limit: Maximum number of results (default 50)
        
        Returns:
            List of search results with scores, sorted by relevance
        """
        try:
            # Sanitise query for PostgREST filters — single quotes, commas,
            # parentheses, dots, newlines, and colons break the or_() / ilike() parser.
            # Also truncate to 200 chars — full conversation context from Lexi shouldn't
            # be used as a keyword search verbatim.
            safe_q = query.replace("\r", " ").replace("\n", " ")
            safe_q = safe_q.replace("'", "''").replace(",", " ").replace("(", " ").replace(")", " ").replace(".", " ").replace(":", " ")
            safe_q = " ".join(safe_q.split())  # collapse whitespace
            if len(safe_q) > 200:
                safe_q = safe_q[:200]

            # Transcripts are searched client-side via encrypted_search_terms.
            # Server cannot keyword-match encrypted transcript content.
            # Only knowledge nodes are searched server-side.

            # Search knowledge nodes - search content field
            _kn_cols = 'id, title, content, node_type, created_at, encrypted_content, content_iv, content_auth_tag, is_encrypted, encrypted_search_terms, search_terms_iv, search_terms_auth_tag'
            node_results_content = self.client.table('knowledge_nodes')\
                .select(_kn_cols)\
                .eq('user_id', str(user_id))\
                .eq('is_deleted', False)\
                .ilike('content', f'%{safe_q}%')\
                .order('created_at', desc=True)\
                .limit(limit)\
                .execute()

            # Search knowledge nodes - search title field
            node_results_title = self.client.table('knowledge_nodes')\
                .select(_kn_cols)\
                .eq('user_id', str(user_id))\
                .eq('is_deleted', False)\
                .ilike('title', f'%{safe_q}%')\
                .order('created_at', desc=True)\
                .limit(limit)\
                .execute()
            
            # Merge knowledge node results (deduplicate by id)
            seen_ids = set()
            node_results_data = []
            for result in node_results_content.data + node_results_title.data:
                if result['id'] not in seen_ids:
                    seen_ids.add(result['id'])
                    node_results_data.append(result)
            
            # Combine results (knowledge nodes only — transcripts searched client-side)
            results = []

            for n in node_results_data:
                results.append({
                    'id': n['id'],
                    'source_type': 'knowledge_node',
                    'title': n.get('title'),
                    'content': n['content'],
                    'node_type': n['node_type'],
                    'score': 1.0,  # TODO: Calculate ts_rank score via RPC
                    'created_at': n['created_at'],
                    'encrypted_content': n.get('encrypted_content'),
                    'encrypted_iv': n.get('content_iv'),
                    'encrypted_auth_tag': n.get('content_auth_tag'),
                    'is_encrypted': n.get('is_encrypted', False),
                    'encrypted_search_terms': n.get('encrypted_search_terms'),
                    'search_terms_iv': n.get('search_terms_iv'),
                    'search_terms_auth_tag': n.get('search_terms_auth_tag'),
                })
            
            # Sort by created_at (most recent first) since we don't have ts_rank yet
            results.sort(key=lambda x: x['created_at'], reverse=True)
            
            return results[:limit]
            
        except Exception as e:
            logger.error(f"Keyword search failed: {e}")
            raise
    
    async def semantic_search(
        self,
        query: str,
        user_id: UUID,
        limit: int = 50,
        similarity_threshold: float = 0.3
    ) -> List[Dict[str, Any]]:
        """
        Semantic search using vector embeddings and cosine similarity.
        
        Uses pgvector <=> operator for fast approximate nearest neighbor search.
        Returns conceptually similar results even if exact keywords don't match.
        
        Args:
            query: Search query string
            user_id: User performing the search
            limit: Maximum number of results (default 50)
            similarity_threshold: Minimum cosine similarity (0.0-1.0, default 0.3)
        
        Returns:
            List of search results with similarity scores, sorted by relevance
        """
        try:
            # Generate query embedding
            query_embedding = self.embedding_service.generate_embedding(query)
            
            # Format embedding as string for Supabase (pgvector format)
            embedding_str = '[' + ','.join(map(str, query_embedding)) + ']'
            
            # NOTE: Currently only searching knowledge_nodes for semantic search
            # Transcripts table does not have embedding column yet (would require migration)
            # Transcripts are still searchable via keyword_search mode
            
            # Search knowledge nodes by embedding similarity
            # Note: Supabase doesn't support pgvector operators directly in Python client
            # We'll use a workaround with RPC function or manual calculation
            
            # For MVP: Get all knowledge nodes and calculate similarity in Python
            # TODO: Replace with PostgreSQL RPC function for better performance
            
            # Order by recency so the 1000-row candidate cap is the MOST RECENT 1000,
            # not an arbitrary PostgREST-default subset (a note recorded yesterday
            # must not be silently excluded from scoring for a high-volume user).
            node_results = self.client.table('knowledge_nodes')\
                .select('id, title, content, node_type, embedding, created_at, source_transcript_id, encrypted_content, content_iv, content_auth_tag, is_encrypted, encrypted_search_terms, search_terms_iv, search_terms_auth_tag')\
                .eq('user_id', str(user_id))\
                .eq('is_deleted', False)\
                .not_.is_('embedding', 'null')\
                .order('created_at', desc=True)\
                .limit(1000)\
                .execute()
            
            results = []
            
            # Calculate cosine similarity for knowledge nodes
            for n in node_results.data:
                if n.get('embedding'):
                    doc_embedding = self._parse_embedding(n['embedding'])
                    similarity = self._cosine_similarity(query_embedding, doc_embedding)
                    
                    if similarity >= similarity_threshold:
                        results.append({
                            'id': n['id'],
                            'source_type': 'knowledge_node',
                            'title': n.get('title'),
                            'content': n['content'],
                            'node_type': n['node_type'],
                            'score': float(similarity),
                            'created_at': n['created_at'],
                            'source_transcript_id': n.get('source_transcript_id'),
                            'encrypted_content': n.get('encrypted_content'),
                            'encrypted_iv': n.get('content_iv'),
                            'encrypted_auth_tag': n.get('content_auth_tag'),
                            'is_encrypted': n.get('is_encrypted', False),
                            'encrypted_search_terms': n.get('encrypted_search_terms'),
                            'search_terms_iv': n.get('search_terms_iv'),
                            'search_terms_auth_tag': n.get('search_terms_auth_tag'),
                        })
            
            # Sort by similarity score (highest first)
            results.sort(key=lambda x: x['score'], reverse=True)
            
            return results[:limit]
            
        except Exception as e:
            logger.error(f"Semantic search failed: {e}")
            raise
    
    async def hybrid_search(
        self,
        query: str,
        user_id: UUID,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search using Reciprocal Rank Fusion (RRF) algorithm.
        
        Combines keyword and semantic search results using RRF:
        - Get top results from keyword search
        - Get top results from semantic search
        - Calculate RRF score: Σ(1 / (k + rank)) for each result
        - Merge and sort by RRF score
        
        RRF is proven to outperform individual search methods and simple
        score averaging. k=60 is the standard constant from research literature.
        
        Args:
            query: Search query string
            user_id: User performing the search
            limit: Maximum number of results (default 50)
        
        Returns:
            List of search results with RRF scores, sorted by relevance
        """
        try:
            # Get results from both search modes (retrieve more for better fusion)
            fetch_limit = min(limit * 2, 100)
            
            keyword_results = await self.keyword_search(query, user_id, fetch_limit)
            semantic_results = await self.semantic_search(query, user_id, fetch_limit)
            
            # Build ranking maps: {(source_type, id): rank}
            keyword_ranks = {
                (r['source_type'], r['id']): idx + 1
                for idx, r in enumerate(keyword_results)
            }
            
            semantic_ranks = {
                (r['source_type'], r['id']): idx + 1
                for idx, r in enumerate(semantic_results)
            }
            
            # Collect all unique results
            all_results = {}
            
            for r in keyword_results:
                key = (r['source_type'], r['id'])
                all_results[key] = r
            
            for r in semantic_results:
                key = (r['source_type'], r['id'])
                if key not in all_results:
                    all_results[key] = r
            
            # Calculate RRF scores
            rrf_scores = {}
            now = datetime.now(timezone.utc)

            for key, result in all_results.items():
                rrf_score = 0.0

                # Add keyword rank contribution
                if key in keyword_ranks:
                    rrf_score += 1.0 / (self.RRF_K + keyword_ranks[key])

                # Add semantic rank contribution
                if key in semantic_ranks:
                    rrf_score += 1.0 / (self.RRF_K + semantic_ranks[key])

                rrf_scores[key] = rrf_score
                # `score`/`rrf_score` stay PURE relevance — the agent's relevance floor
                # reads these, so recency must NOT bleed into whether a note qualifies.
                result['score'] = rrf_score
                result['rrf_score'] = rrf_score
                # Recency-weighted key drives ORDER only: fresh relevant notes rank
                # above equally-relevant stale ones; an old relevant note still passes
                # the floor and stays in the list, just lower.
                result['_ranked_score'] = rrf_score * self._recency_weight(
                    result.get('created_at'), now
                )

            # Sort by the recency-weighted score (highest first)
            sorted_results = sorted(
                all_results.values(),
                key=lambda x: x['_ranked_score'],
                reverse=True
            )
            
            logger.info(
                f"Hybrid search: {len(keyword_results)} keyword + "
                f"{len(semantic_results)} semantic → "
                f"{len(sorted_results)} unique results"
            )
            
            return sorted_results[:limit]
            
        except Exception as e:
            logger.error(f"Hybrid search failed: {e}")
            raise
    
    def _parse_embedding(self, embedding) -> List[float]:
        """
        Parse embedding from database format (string or list).
        
        Handles pgvector string format: '[0.1,0.2,0.3]' → [0.1, 0.2, 0.3]
        """
        if isinstance(embedding, list):
            return embedding
        
        if isinstance(embedding, str):
            import json
            try:
                return json.loads(embedding)
            except:
                # Handle pgvector format without quotes
                embedding = embedding.strip('[]')
                return [float(x) for x in embedding.split(',')]
        
        return []
    
    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """
        Calculate cosine similarity between two vectors.
        
        Cosine similarity = dot(A, B) / (||A|| * ||B||)
        Returns value between 0.0 (unrelated) and 1.0 (identical)
        """
        if len(vec1) != len(vec2):
            return 0.0
        
        # Calculate dot product
        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        
        # Calculate magnitudes
        magnitude1 = sum(a * a for a in vec1) ** 0.5
        magnitude2 = sum(b * b for b in vec2) ** 0.5
        
        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return dot_product / (magnitude1 * magnitude2)

    @classmethod
    def _recency_weight(cls, created_at: Any, now: Optional[datetime] = None) -> float:
        """Multiplicative recency factor in [RECENCY_FLOOR, 1.0].

        1.0 for a note recorded now, decaying with RECENCY_HALF_LIFE_DAYS half-life
        toward RECENCY_FLOOR for old notes. Used to re-rank (never filter) so diary
        retrieval prefers recent notes among equally-relevant matches. Robust to
        missing / string / naive-datetime created_at; any parse issue → 1.0 (no
        recency effect, never a crash).
        """
        if not created_at:
            return 1.0
        try:
            if isinstance(created_at, str):
                dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            elif isinstance(created_at, datetime):
                dt = created_at
            else:
                return 1.0
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            now = now or datetime.now(timezone.utc)
            age_days = max(0.0, (now - dt).total_seconds() / 86400.0)
        except Exception:
            return 1.0
        decay = 0.5 ** (age_days / cls.RECENCY_HALF_LIFE_DAYS)
        return cls.RECENCY_FLOOR + (1.0 - cls.RECENCY_FLOOR) * decay


# Global singleton instance
_search_engine: Optional[SearchEngine] = None


def get_search_engine() -> SearchEngine:
    """
    Get or create the global SearchEngine instance.
    
    Uses lazy initialization pattern for efficiency.
    """
    global _search_engine
    
    if _search_engine is None:
        from core.database.connection import get_supabase_client
        client = get_supabase_client()
        _search_engine = SearchEngine(client)
    
    return _search_engine


def reset_search_engine():
    """Reset the global SearchEngine instance (for testing)."""
    global _search_engine
    _search_engine = None
