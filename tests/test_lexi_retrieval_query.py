"""
Unit test for cross-language retrieval normalization (Lexi).

Verifies that KnowledgeAgent._retrieve_knowledge searches with the supplied
`retrieval_query` (a non-English question translated to English) when given, and
falls back to the original question otherwise. This is what makes the SAME question
in different languages retrieve the SAME notes — hybrid search's keyword half can't
cross languages, so the retrieval query is normalized to English while the answer
still generates in the user's language.
"""

import asyncio
from unittest.mock import MagicMock

from api.services.knowledge_agent import KnowledgeAgent


class _FakeSearchEngine:
    """Records the query hybrid_search was called with; returns no results."""

    def __init__(self):
        self.last_query = None

    async def hybrid_search(self, query, user_id, limit):
        self.last_query = query
        return []


def _agent():
    return KnowledgeAgent(supabase_client=MagicMock(), search_engine=_FakeSearchEngine())


def test_retrieval_query_overrides_question_for_search():
    agent = _agent()
    asyncio.run(
        agent._retrieve_knowledge(
            question="¿Dame una actualización sobre mis últimas notas?",
            user_id="user-1",
            retrieval_query="Give me an update on my latest notes",
        )
    )
    # Search ran on the English-normalized query, NOT the Spanish original.
    assert agent.search_engine.last_query == "Give me an update on my latest notes"


def test_falls_back_to_question_when_no_override():
    agent = _agent()
    asyncio.run(agent._retrieve_knowledge(question="what did I note yesterday?", user_id="user-1"))
    assert agent.search_engine.last_query == "what did I note yesterday?"


def test_conversation_wrapper_uses_last_user_line_when_no_override():
    """Backward-compatible: with no override, the existing 'last User: line' extraction
    still drives search (so conversation context isn't fed verbatim to the search)."""
    agent = _agent()
    wrapped = "Conversation so far:\nUser: hi\nLexi: hello\n\nUser: find my budget note"
    asyncio.run(agent._retrieve_knowledge(question=wrapped, user_id="user-1"))
    assert agent.search_engine.last_query == "find my budget note"
