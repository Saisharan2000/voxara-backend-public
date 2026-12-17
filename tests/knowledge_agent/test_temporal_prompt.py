"""
Lexi temporal-reasoning prompt grounding tests.

Regression guard for the bug where Lexi:
  (1) said "yesterday" for a note recorded today (wrong date),
  (2) turned "I will go" (a plan) into "you go/went" (done),
  (3) blurred "2 apples" into "apples".

Root-cause fix: the prompt builders feed the model each note's ABSOLUTE date
plus today's date, and instruct it to compute relative words itself, preserve
tense/intent, and preserve specifics. These tests assert that grounding is
present in the rendered prompts.

Tests exercise the pure prompt builders directly (no DB / LLM / network).
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock

# Path setup (mirror tests/api/test_lexi.py)
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from api.services.knowledge_agent import KnowledgeAgent, SourceReference  # noqa: E402


def _agent() -> KnowledgeAgent:
    """A KnowledgeAgent with mocked collaborators — only the prompt builders are exercised."""
    return KnowledgeAgent(
        supabase_client=MagicMock(),
        search_engine=MagicMock(),
        llm_service=MagicMock(),
    )


def _grocery_source() -> SourceReference:
    """The exact note from the observed bug, recorded 'today' (2026-06-28)."""
    return SourceReference(
        id="node-1",
        source_type="knowledge_node",
        title=None,
        content="I will go to grocery store to buy 2 apples",
        relevance_score=0.9,
        created_at="2026-06-28T10:15:00+00:00",
    )


# ---------------------------------------------------------------------------
# User prompt — absolute dates + today reach the model
# ---------------------------------------------------------------------------

def test_user_prompt_includes_today():
    agent = _agent()
    prompt = agent._build_user_prompt(
        "what will I buy from the grocery store?",
        [_grocery_source()],
        contradictions=[],
        today="2026-06-28",
    )
    assert "Today is 2026-06-28." in prompt


def test_user_prompt_renders_note_absolute_date():
    agent = _agent()
    prompt = agent._build_user_prompt(
        "what will I buy from the grocery store?",
        [_grocery_source()],
        contradictions=[],
        today="2026-06-28",
    )
    # The note's own absolute recording date must be visible to the model.
    assert "2026-06-28" in prompt
    assert "recorded 2026-06-28" in prompt


def test_user_prompt_preserves_specifics_and_tense_instruction():
    agent = _agent()
    prompt = agent._build_user_prompt(
        "what will I buy from the grocery store?",
        [_grocery_source()],
        contradictions=[],
        today="2026-06-28",
    )
    # The verbatim note (with "2 apples" and "I will go") must be passed through unaltered.
    assert "I will go to grocery store to buy 2 apples" in prompt
    # And the instruction must tell the model to keep tense + specifics.
    lowered = prompt.lower()
    assert "tense" in lowered
    assert "2 apples" in prompt  # quantity called out as an example to preserve


def test_user_prompt_instructs_compute_relative_from_today():
    agent = _agent()
    prompt = agent._build_user_prompt(
        "what's on my mind?",
        [_grocery_source()],
        contradictions=[],
        today="2026-06-28",
    )
    lowered = prompt.lower()
    # Must instruct the model NOT to copy relative words from inside the note.
    assert "never copy a relative word" in lowered or "copy a relative word from inside" in lowered


# ---------------------------------------------------------------------------
# System prompt — temporal / tense / specifics rules present
# ---------------------------------------------------------------------------

def test_system_prompt_injects_today():
    agent = _agent()
    sys_prompt = agent._build_system_prompt("2026-06-28")
    assert "2026-06-28" in sys_prompt
    assert "Today is 2026-06-28" in sys_prompt


def test_system_prompt_has_temporal_rule():
    agent = _agent()
    sys_prompt = agent._build_system_prompt("2026-06-28").lower()
    assert "absolute date" in sys_prompt
    # Must forbid repeating a relative word from the note text.
    assert "never repeat a relative word" in sys_prompt


def test_system_prompt_has_tense_rule():
    agent = _agent()
    sys_prompt = agent._build_system_prompt("2026-06-28").lower()
    assert "preserve tense" in sys_prompt
    assert "plan" in sys_prompt
    # A plan must not be reported as completed.
    assert "completed action" in sys_prompt or "has not happened" in sys_prompt


def test_system_prompt_has_specifics_rule():
    agent = _agent()
    sys_prompt = agent._build_system_prompt("2026-06-28")
    assert "2 apples" in sys_prompt  # exact quantity-preservation example
    assert "preserve specifics" in sys_prompt.lower()


def test_system_prompt_keeps_existing_no_source_rule():
    """Additive change — existing voice rules must still be present."""
    agent = _agent()
    sys_prompt = agent._build_system_prompt("2026-06-28")
    assert "[Source N]" in sys_prompt
    assert "I don't have anything on that yet — want to tell me about it?" in sys_prompt


def test_system_prompt_works_without_today():
    """Graceful fallback when no date is supplied (default arg)."""
    agent = _agent()
    sys_prompt = agent._build_system_prompt()
    assert "the current date" in sys_prompt
