"""
Conversational Capture — POST /capture/reflect tests (type-A MVP).

Covers docs/VOXARA_RETENTION_STRATEGY.md "LEAN MVP" (type A only):
  - Normal transcript → non-empty `reflect` (Groq call mocked).
  - FREE-TIER user is NOT 403'd (this is the retention hook, not a paid feature).
  - Over the daily cap → 200 with reflect=null (silent no-op, never an error).
  - Groq failure → reflect=null, NOT a 500 (capture flow must never break).
  - Auth is required (401/403 when the auth dependency is not satisfied).

Follows the CLAUDE.md Test Mock Pattern:
  - users-table mock data ALWAYS includes "id" (internal users.id resolution).
  - A stateful _make_supabase_admin_mock() with proper UUID resolution
    (mirrors tests/api/test_lexi.py / tests/test_key_escrow.py).
  - All tests run fully offline — no real DB, LLM, or Supabase calls.
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

# ---------------------------------------------------------------------------
# Path setup + heavy ML dependency mocks (before any local imports)
# ---------------------------------------------------------------------------
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

for _mod in [
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

INTERNAL_USER_ID = "11111111-2222-3333-4444-555555555555"

_BASE_PAYLOAD = {
    "transcript": "I keep putting off the conversation with my manager about the promotion.",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client():
    """FastAPI TestClient with the auth dependency overridden (authenticated)."""
    from fastapi.testclient import TestClient
    from api.app import create_app
    from api.dependencies import get_current_user_id

    app = create_app()
    uid = uuid4()

    async def _override() -> UUID:
        return uid

    app.dependency_overrides[get_current_user_id] = _override
    return TestClient(app, raise_server_exceptions=False), uid


def _make_unauth_client():
    """TestClient WITHOUT overriding auth — get_current_user_id rejects the request."""
    from fastapi.testclient import TestClient
    from api.app import create_app

    return TestClient(create_app(), raise_server_exceptions=False)


def _make_supabase_admin_mock(reflect_count_today: int = 0, internal_uid: str = INTERNAL_USER_ID):
    """
    Stateful admin mock supporting the exact chains capture.py uses.

    users:        .select("id").eq("supabase_user_id", ...).maybe_single().execute()
                  → {"id": internal_uid}   (CLAUDE.md: users mock MUST include "id")
    usage_events: .select("event_id", count="exact").eq(...).eq(...).gte(...).execute()
                  → .count = reflect_count_today
    usage_events: .insert({...}).execute()   (reflect_shown log; captured for asserts)
    """
    admin = MagicMock()
    admin.inserted_events = []

    def _table(name):
        chain = MagicMock()

        if name == "users":
            user_result = MagicMock()
            user_result.data = {"id": internal_uid}
            chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
                user_result
            )

        elif name == "usage_events":
            # Daily cap count: .select(..., count="exact").eq().eq().gte().execute()
            count_result = MagicMock()
            count_result.count = reflect_count_today
            chain.select.return_value.eq.return_value.eq.return_value.gte.return_value.execute.return_value = (
                count_result
            )

            # reflect_shown insert: .insert(rec).execute()
            def _insert(record, **kwargs):
                admin.inserted_events.append(record)
                ins_chain = MagicMock()
                ins_chain.execute.return_value = MagicMock(data=[record])
                return ins_chain

            chain.insert.side_effect = _insert

        return chain

    admin.table = _table
    return admin


def _patch_groq(reflect_text: str | None = "What's the actual deadline you're working against here?",
                raise_exc: bool = False):
    """
    Patch the module-internal _generate_reflect helper.

    reflect_text=None  → simulates an empty/None LLM reply.
    raise_exc=True     → simulates a Groq failure surfacing as None (the helper
                          swallows exceptions and returns None by contract).
    """
    async def _fake_generate(transcript: str):
        if raise_exc:
            return None
        return reflect_text

    return patch("api.routers.capture._generate_reflect", side_effect=_fake_generate)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestCaptureReflect:
    """POST /capture/reflect — type-A MVP."""

    def test_normal_transcript_returns_nonempty_reflect(self):
        """Happy path: 200 with a non-empty reflect string and reflect_type 'A'."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)

        with (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            _patch_groq("Is this a decision you've already made, or still an idea?"),
        ):
            resp = client.post(
                "/capture/reflect",
                json=_BASE_PAYLOAD,
                headers={"Authorization": "Bearer fake-token"},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"], f"expected non-empty reflect, got: {body!r}"
        assert body["reflect_type"] == "A"
        # Instrumentation: a reflect_shown event was logged with the right shape.
        assert any(
            e.get("event_type") == "reflect_shown" and e.get("credits_deducted") == 0
            and e.get("metadata", {}).get("reflect_type") == "A"
            for e in admin.inserted_events
        ), f"reflect_shown not logged: {admin.inserted_events!r}"

    def test_free_tier_user_not_403(self):
        """FREE-tier accessibility: never 403 (this is the retention hook, not Lexi)."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)

        # No plan patching at all — capture.py must not gate on plan.
        with (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            _patch_groq("What would make you feel ready to have that conversation?"),
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        assert resp.status_code != 403
        assert resp.json()["reflect"]

    def test_over_daily_cap_returns_null_reflect(self):
        """Over the per-user daily cap → 200 with reflect=null (silent no-op)."""
        client, _ = _make_client()
        # count == cap → over the cap
        admin = _make_supabase_admin_mock(reflect_count_today=30)

        groq_mock = AsyncMock(return_value="should not be called")
        with (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture._reflect_daily_cap", return_value=30),
            patch("api.routers.capture._generate_reflect", groq_mock),
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] is None
        assert body["reflect_type"] == "A"
        # Cost kill-switch: the Groq call must be skipped entirely when over-cap.
        groq_mock.assert_not_called()
        # And no reflect_shown event is logged for a no-op.
        assert admin.inserted_events == []

    def test_groq_failure_returns_null_not_500(self):
        """Groq failure → reflect=null, status 200 (never 500 — capture must not break)."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)

        with (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            _patch_groq(raise_exc=True),
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] is None
        assert body["reflect_type"] == "A"

    def test_empty_llm_reply_returns_null(self):
        """An empty/None LLM reply also degrades to reflect=null (not 500)."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)

        with (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            _patch_groq(reflect_text=None),
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        assert resp.json()["reflect"] is None

    def test_auth_required(self):
        """Without a valid auth context the endpoint rejects (401/403), not 200."""
        client = _make_unauth_client()

        resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code in (401, 403), resp.text


class TestGenerateReflectHelper:
    """Direct coverage of the _generate_reflect Groq wrapper (failure contract)."""

    def test_generate_reflect_swallows_exception_returns_none(self):
        """A raised Groq error must become None, never propagate."""
        import asyncio
        from api.routers import capture

        boom = MagicMock()
        boom.AsyncGroq.side_effect = RuntimeError("groq down")
        with patch.dict(sys.modules, {"groq": boom}):
            result = asyncio.run(capture._generate_reflect("a normal transcript here"))

        assert result is None


class TestPhraseFollowupQuestion:
    """Engine wording layer: raw open-gap → ONE natural question, fails SOFT to the gap."""

    @staticmethod
    def _fake_groq(content):
        """A fake `groq` module whose AsyncGroq().chat.completions.create returns `content`."""
        completion = MagicMock()
        completion.choices = [MagicMock()]
        completion.choices[0].message.content = content

        async def _create(*_a, **_k):
            return completion

        client = MagicMock()
        client.chat.completions.create = _create
        mod = MagicMock()
        mod.AsyncGroq.return_value = client
        return mod

    def test_phrases_gap_into_question_and_strips_quotes(self):
        """The raw gap becomes a real question; wrapping quotes are stripped."""
        import asyncio
        from api.routers import capture

        mod = self._fake_groq('"Where are you leaning on the equity split?"')
        with patch.dict(sys.modules, {"groq": mod}):
            out = asyncio.run(
                capture._phrase_followup_question(
                    "equity split with cofounder", "decision_pending", "a transcript"
                )
            )
        assert out == "Where are you leaning on the equity split?"

    def test_empty_gap_returns_empty_without_calling_groq(self):
        """A blank gap short-circuits — never constructs a client / spends a call."""
        import asyncio
        from api.routers import capture

        boom = MagicMock()
        boom.AsyncGroq.side_effect = RuntimeError("should not be constructed")
        with patch.dict(sys.modules, {"groq": boom}):
            out = asyncio.run(capture._phrase_followup_question("   ", "open_situation", "t"))
        assert out == ""
        boom.AsyncGroq.assert_not_called()

    def test_groq_failure_degrades_to_raw_gap(self):
        """A phrasing failure returns the raw gap (never null) — earned follow-up survives."""
        import asyncio
        from api.routers import capture

        boom = MagicMock()
        boom.AsyncGroq.side_effect = RuntimeError("groq down")
        with patch.dict(sys.modules, {"groq": boom}):
            out = asyncio.run(
                capture._phrase_followup_question(
                    "equity split with cofounder", "heavy_emotional", "t"
                )
            )
        assert out == "equity split with cofounder"

    def test_empty_llm_output_degrades_to_raw_gap(self):
        """An empty model response also degrades to the raw gap, not null."""
        import asyncio
        from api.routers import capture

        mod = self._fake_groq("")
        with patch.dict(sys.modules, {"groq": mod}):
            out = asyncio.run(
                capture._phrase_followup_question("the deadline", "open_situation", "t")
            )
        assert out == "the deadline"


class TestBridgeFollowup:
    """Cross-transcript bridge: connect today to prior turns; None on no material/error."""

    @staticmethod
    def _fake_groq(content):
        completion = MagicMock()
        completion.choices = [MagicMock()]
        completion.choices[0].message.content = content

        async def _create(*_a, **_k):
            return completion

        client = MagicMock()
        client.chat.completions.create = _create
        mod = MagicMock()
        mod.AsyncGroq.return_value = client
        return mod

    def test_bridges_prior_and_today(self):
        """Given a prior turn + today, returns ONE connecting question (quotes stripped)."""
        import asyncio
        from api.routers import capture

        mod = self._fake_groq('"You said you would eat pudding - did you?"')
        with patch.dict(sys.modules, {"groq": mod}):
            out = asyncio.run(
                capture._generate_bridge_followup(
                    "had a blast at the food corner today",
                    ["going to the party tomorrow, gonna stuff my face with pudding"],
                )
            )
        assert out == "You said you would eat pudding - did you?"

    def test_no_prior_returns_none_without_calling_groq(self):
        """No prior material → None, and never constructs a client."""
        import asyncio
        from api.routers import capture

        boom = MagicMock()
        boom.AsyncGroq.side_effect = RuntimeError("should not be called")
        with patch.dict(sys.modules, {"groq": boom}):
            out = asyncio.run(capture._generate_bridge_followup("today only", []))
        assert out is None
        boom.AsyncGroq.assert_not_called()

    def test_groq_failure_returns_none(self):
        """A bridge failure returns None so the caller falls back to gap/generic."""
        import asyncio
        from api.routers import capture

        boom = MagicMock()
        boom.AsyncGroq.side_effect = RuntimeError("groq down")
        with patch.dict(sys.modules, {"groq": boom}):
            out = asyncio.run(capture._generate_bridge_followup("today", ["yesterday"]))
        assert out is None


# ---------------------------------------------------------------------------
# Reflect-Back (#1) — POST /capture/reflect/answer
# ---------------------------------------------------------------------------

# Mocked secure fields (so we never touch real encryption/embedding). Mirrors what
# _build_secure_node_fields returns on the encrypted path: ciphertext-only at rest.
_SECURE_FIELDS = {
    "is_encrypted": True,
    "content": "[encrypted]",
    "title": "[encrypted]",
    "encrypted_content": "node_ct",
    "content_iv": "node_iv",
    "content_auth_tag": "node_tag",
    "embedding": [0.0, 0.0],
}

_ANSWER_PAYLOAD = {
    "original": {"encrypted_content": "o_ct", "encryption_iv": "o_iv", "encryption_auth_tag": "o_tag"},
    "reply": {"encrypted_content": "r_ct", "encryption_iv": "r_iv", "encryption_auth_tag": "r_tag"},
    "encryption_key": "dGVzdGtleQ==",
    "source_transcript_id": "transcript-abc",
}


def _make_answer_client():
    """Authenticated TestClient with the heavy embedding dependency stubbed out."""
    from fastapi.testclient import TestClient
    from api.app import create_app
    from api.dependencies import get_current_user_id
    from api.services.embedding_service import get_embedding_service

    app = create_app()
    uid = uuid4()

    async def _override() -> UUID:
        return uid

    app.dependency_overrides[get_current_user_id] = _override
    app.dependency_overrides[get_embedding_service] = lambda: MagicMock()
    return TestClient(app, raise_server_exceptions=False), uid


def _make_client_supabase_mock(node_insert_fails_after: int | None = None, cap_count: int = 0):
    """
    get_supabase_client mock for /capture/reflect/answer.

    knowledge_nodes:
      - .insert(rec).execute() → data=[{"id": "node-N"}] (tracked; raises after node_insert_fails_after)
      - cap count:        .select(...,count=exact).eq().eq().execute() → count=cap_count
      - create-if-missing:.select("id").eq().eq().eq().order().limit().execute() → data=[] (no existing original)
    knowledge_connections:
      - .insert(rec).execute() → data=[{"id": "conn-1"}] (tracked)
    """
    client = MagicMock()
    client.node_inserts = []
    client.conn_inserts = []
    state = {"node_n": 0}

    def _table(name):
        chain = MagicMock()
        if name == "knowledge_nodes":
            # cap count terminal (select.eq.eq.execute)
            chain.select.return_value.eq.return_value.eq.return_value.execute.return_value = MagicMock(count=cap_count)
            # create-if-missing terminal (select.eq.eq.eq.order.limit.execute) → no existing node
            chain.select.return_value.eq.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])

            def _insert(record, **kwargs):
                state["node_n"] += 1
                n = state["node_n"]
                if node_insert_fails_after is not None and n > node_insert_fails_after:
                    raise RuntimeError("node insert boom")
                client.node_inserts.append(record)
                ins = MagicMock()
                ins.execute.return_value = MagicMock(data=[{"id": f"node-{n}"}])
                return ins

            chain.insert.side_effect = _insert

        elif name == "knowledge_connections":
            def _cinsert(record, **kwargs):
                client.conn_inserts.append(record)
                ins = MagicMock()
                ins.execute.return_value = MagicMock(data=[{"id": "conn-1"}])
                return ins

            chain.insert.side_effect = _cinsert

        return chain

    client.table = _table
    return client


class TestCaptureReflectAnswer:
    """POST /capture/reflect/answer — Reflect-Back (#1) loop closure."""

    def _patches(self, admin, sb, max_nodes):
        return (
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture.get_supabase_client", return_value=sb),
            patch("api.routers.knowledge._get_max_nodes_for_user", return_value=max_nodes),
            patch("api.routers.knowledge._build_secure_node_fields", return_value=dict(_SECURE_FIELDS)),
        )

    def test_answer_creates_encrypted_thread_and_logs_events(self):
        """Happy path: 2 encrypted nodes + expands_on edge + the 3 usage events."""
        client, _ = _make_answer_client()
        admin = _make_supabase_admin_mock()
        sb = _make_client_supabase_mock()

        p1, p2, p3, p4 = self._patches(admin, sb, max_nodes=None)
        with p1, p2, p3, p4:
            resp = client.post(
                "/capture/reflect/answer", json=_ANSWER_PAYLOAD, headers={"Authorization": "Bearer x"}
            )

        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["reply_node_id"]
        assert body["original_node_id"]
        assert body["connection_id"]
        assert len(body["thread"]) == 2

        # Encrypt-at-rest: every persisted node is a ciphertext placeholder — never plaintext.
        assert sb.node_inserts and all(n["content"] == "[encrypted]" for n in sb.node_inserts)
        assert all(n["title"] == "[encrypted]" for n in sb.node_inserts)

        # Edge: reply EXPANDS_ON original, authored by AI.
        edge = sb.conn_inserts[0]
        assert edge["connection_type"] == "expands_on"
        assert edge["created_by"] == "ai"
        assert edge["from_node_id"] == body["reply_node_id"]
        assert edge["to_node_id"] == body["original_node_id"]
        assert "reflect" in edge["reasoning"].lower()  # fixed non-PII string

        # The 3 events land; reflect_answered closes the YC answer-rate gap.
        types = [e["event_type"] for e in admin.inserted_events]
        assert "reflect_answered" in types
        assert "reflect_link_created" in types
        assert "thread_viewed" in types
        answered = next(e for e in admin.inserted_events if e["event_type"] == "reflect_answered")
        assert answered["credits_deducted"] == 0
        assert answered["metadata"]["reflect_type"] == "A"
        assert answered["metadata"]["reply_node_id"] == body["reply_node_id"]

    def test_answer_node_cap_keeps_reply_skips_original(self):
        """At the cap: keep the reply node, skip original + edge (Reply is never punitive)."""
        client, _ = _make_answer_client()
        admin = _make_supabase_admin_mock()
        sb = _make_client_supabase_mock(cap_count=0)

        # current(0)+1 = 1 (ok) but current+2 = 2 > max(1) → create_original = False
        p1, p2, p3, p4 = self._patches(admin, sb, max_nodes=1)
        with p1, p2, p3, p4:
            resp = client.post("/capture/reflect/answer", json=_ANSWER_PAYLOAD)

        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["reply_node_id"]
        assert body["original_node_id"] is None
        assert body["connection_id"] is None
        assert len(body["thread"]) == 1
        assert len(sb.node_inserts) == 1   # only the reply
        assert sb.conn_inserts == []       # no edge

    def test_answer_original_failure_still_saves_reply(self):
        """Resilience: original/edge are best-effort — a failure there never loses the reply."""
        client, _ = _make_answer_client()
        admin = _make_supabase_admin_mock()
        sb = _make_client_supabase_mock(node_insert_fails_after=1)  # reply ok, original insert raises

        p1, p2, p3, p4 = self._patches(admin, sb, max_nodes=None)
        with p1, p2, p3, p4:
            resp = client.post("/capture/reflect/answer", json=_ANSWER_PAYLOAD)

        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["reply_node_id"]
        assert body["original_node_id"] is None
        assert body["connection_id"] is None
        # reflect_answered still logged (the reply — the valuable part — succeeded).
        assert any(e["event_type"] == "reflect_answered" for e in admin.inserted_events)

    def test_answer_auth_required(self):
        """Without auth the endpoint rejects (401/403), never 201."""
        client = _make_unauth_client()
        resp = client.post("/capture/reflect/answer", json=_ANSWER_PAYLOAD)
        assert resp.status_code in (401, 403), resp.text
