"""
Follow-up engine WIRING tests (SLICE 3) — POST /capture/reflect + opt-out.

Covers the flag-gated integration of the context-graph ThreadService into the
existing /capture/reflect path (directives/founding_context/followup_engine_design.md
"Slice 3 backend contract"):

  - FLAG ON + open-loop turn → reflect=<gap> + thread_id + intent.
  - FLAG ON + resolved/fleeting turn → reflect=null (still returns thread_id/intent).
  - FLAG ON + reply on a thread_id → records onto that thread; the per-thread turn
    cap still applies (capped thread → reflect=null).
  - FLAG OFF → the LEGACY one-shot path runs unchanged (engine never touched).
  - Engine error → FAILS OPEN: reflect=null, status 200 (never 500).
  - POST /capture/followup/opt-out → sets status, ownership-checked (404 when the
    node is unknown / owned by someone else), idempotent.

Everything runs fully offline — NO network, NO real DB, LLM, or embedding model.
Follows the CLAUDE.md Test Mock Pattern (users mock includes "id"; the follow-up
engine ThreadService is replaced with a fake that resolves the internal uid).

Run: python -m pytest tests/test_capture_followup_wiring.py -q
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

import pytest  # noqa: E402

INTERNAL_USER_ID = "11111111-2222-3333-4444-555555555555"

_BASE_PAYLOAD = {
    "transcript": "Running a fever, want to see a doctor at some point.",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client():
    """Authenticated FastAPI TestClient (auth dependency overridden)."""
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
    from fastapi.testclient import TestClient
    from api.app import create_app

    return TestClient(create_app(), raise_server_exceptions=False)


def _make_supabase_admin_mock(reflect_count_today: int = 0, internal_uid: str = INTERNAL_USER_ID):
    """
    Stateful admin mock matching the chains capture.py uses.

    users:        .select("id").eq("supabase_user_id", ...).maybe_single().execute()
                  → {"id": internal_uid}   (CLAUDE.md: users mock MUST include "id")
    usage_events: .select(..., count="exact").eq().eq().gte().execute() → count
                  .insert({...}).execute()  (captured for asserts)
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
            count_result = MagicMock()
            count_result.count = reflect_count_today
            chain.select.return_value.eq.return_value.eq.return_value.gte.return_value.execute.return_value = (
                count_result
            )

            def _insert(record, **kwargs):
                admin.inserted_events.append(record)
                ins_chain = MagicMock()
                ins_chain.execute.return_value = MagicMock(data=[record])
                return ins_chain

            chain.insert.side_effect = _insert
        return chain

    admin.table = _table
    return admin


class FakeThreadService:
    """
    Minimal stand-in for ThreadService used by _reflect_via_engine / opt-out.

    Records calls so tests can assert the wiring (record_message → attach/decide,
    reply path, opt-out). Returns plain dict "nodes" with a status + provenance so
    the real flag-off decide logic in the endpoint (should_ask/gap) is exercised
    via the values WE return from decide_follow_up.
    """

    def __init__(self):
        self.calls = []
        self.nodes_by_id = {}
        self._decide = (True, "did they see a doctor?")
        self._next_node = {"id": "thread-new", "status": "open", "provenance": ["m1"]}
        self._append_status = "open"
        self._prior = []  # prior-turn texts for the cross-transcript bridge (default: none)

    # -- engine surface used by the endpoint --
    async def record_message(self, user_id, role, text, source="voice", knowledge_node_id=None):
        self.calls.append(("record_message", role, text, source, knowledge_node_id))
        return "msg-1"

    async def attach_or_create(self, user_id, classification, message_id):
        self.calls.append(("attach_or_create", message_id))
        return dict(self._next_node)

    async def resume_or_merge(self, user_id, classification, message_id):
        self.calls.append(("resume_or_merge", message_id))
        return {"id": "thread-resumed", "status": "open", "provenance": [message_id]}

    async def _find_node_by_id(self, user_id, node_id):
        self.calls.append(("_find_node_by_id", node_id))
        return self.nodes_by_id.get(node_id)

    async def _append_provenance(self, node, message_id):
        self.calls.append(("_append_provenance", node["id"], message_id))
        prov = list(node.get("provenance") or [])
        prov.append(message_id)
        return {**node, "provenance": prov, "status": self._append_status}

    def decide_follow_up(self, node, classification):
        self.calls.append(("decide_follow_up", (node or {}).get("id")))
        return self._decide

    async def get_prior_context(self, node, exclude_message_id=None, limit=3):
        self.calls.append(("get_prior_context", (node or {}).get("id"), exclude_message_id))
        return list(self._prior)

    @staticmethod
    def _cap_for(intent):
        # Mirror the real per-thread cap: 1 for decision_pending / heavy_emotional, else 3.
        return 1 if intent in ("decision_pending", "heavy_emotional") else 3

    def opt_out_offerable(self, node):
        # Mirror the real helper: offerable once the topic recurs (provenance >1).
        return len((node or {}).get("provenance") or []) > 1

    async def opt_out(self, node):
        self.calls.append(("opt_out", node["id"]))
        return {**node, "status": "opted_out"}


def _classification(intent="open_situation"):
    c = MagicMock()
    c.intent = intent
    return c


def _patch_engine(fake_svc, classify_intent="open_situation", classify_raises=False):
    """Patch classify_turn + get_thread_service at the followup_engine module."""
    import api.services.followup_engine as fe

    if classify_raises:
        classify_mock = AsyncMock(side_effect=RuntimeError("classify boom"))
    else:
        classify_mock = AsyncMock(return_value=_classification(classify_intent))

    return (
        patch.object(fe, "classify_turn", classify_mock),
        patch.object(fe, "get_thread_service", return_value=fake_svc),
    )


def _patch_cohort(cohort="treatment"):
    """Force the A/B cohort gate (STEP 3b) so engine-path tests are deterministic.

    The engine path now runs only when FOLLOWUP_ENGINE_ENABLED is true AND the user
    is in the 'treatment' arm. The real get_or_assign_cohort hits the DB; here we
    pin it so these wiring tests exercise the engine path without a DB.
    """
    return patch(
        "api.routers.capture.get_or_assign_cohort",
        new=AsyncMock(return_value=cohort),
    )


# ===========================================================================
# FLAG OFF — legacy path unchanged (engine never touched)
# ===========================================================================


class TestFlagOff:
    def test_flag_off_runs_legacy_one_shot_path(self):
        """FLAG OFF → legacy reflect; thread_id/intent are null; engine untouched."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()

        p_classify, p_svc = _patch_engine(fake_svc)
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "false"}),
            _patch_cohort("treatment"),  # even treatment must stay legacy when the flag is OFF
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture._generate_reflect", new=AsyncMock(return_value="legacy Q?")),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] == "legacy Q?"
        assert body["reflect_type"] == "A"
        assert body.get("thread_id") is None
        assert body.get("intent") is None
        # The engine ThreadService was NEVER called on the legacy path.
        assert fake_svc.calls == []
        # Legacy instrumentation still fires (reflect_shown, not followup_shown).
        types = [e["event_type"] for e in admin.inserted_events]
        assert "reflect_shown" in types
        assert "followup_shown" not in types


# ===========================================================================
# FLAG ON — engine path
# ===========================================================================


class TestFlagOnEnginePath:
    def test_open_loop_returns_gap_thread_id_and_intent(self):
        """FLAG ON + open-loop → reflect=<gap>, thread_id, intent + followup_shown."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (True, "did they see a doctor?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] == "did they see a doctor?"
        assert body["thread_id"] == "thread-new"
        assert body["intent"] == "open_situation"
        # Wiring order: record_message → attach_or_create → decide_follow_up.
        kinds = [c[0] for c in fake_svc.calls]
        assert kinds[0] == "record_message"
        assert "attach_or_create" in kinds
        assert "decide_follow_up" in kinds
        # Engine instrumentation: followup_shown with {thread_id, intent}.
        ev = [e for e in admin.inserted_events if e["event_type"] == "followup_shown"]
        assert ev, f"followup_shown not logged: {admin.inserted_events!r}"
        assert ev[0]["credits_deducted"] == 0
        assert ev[0]["metadata"]["thread_id"] == "thread-new"
        assert ev[0]["metadata"]["intent"] == "open_situation"

    def test_bridge_path_consults_prior_context(self):
        """FLAG ON + a thread carrying prior turns → the engine pulls prior context to
        build a cross-transcript bridge, and still returns a follow-up (bridge → gap →
        generic all fail soft). Even a non-open-loop 'resolved' turn bridges."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._prior = ["going to the party tomorrow, gonna stuff my face with pudding"]
        fake_svc._decide = (True, "party")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="resolved")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post(
                "/capture/reflect",
                json={"transcript": "had a blast at the food corner today"},
            )

        assert resp.status_code == 200, resp.text
        # The engine consulted the thread's prior turns (the bridge material)…
        assert any(c[0] == "get_prior_context" for c in fake_svc.calls)
        # …and a follow-up is still returned (never dropped on the bridge path).
        assert resp.json()["reflect"] is not None

    def test_exhausted_thread_offers_one_generic(self):
        """FLAG ON + a NON-emotional thread that JUST hit its cap → ONE generic follow-up."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (False, None)  # decide_follow_up: capped, no specific ask
        fake_svc._next_node = {"id": "t-cap", "status": "open", "provenance": ["m1", "m2"]}  # turns=1
        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="decision_pending")  # cap=1 → turns==cap
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json={"transcript": "more on the same topic"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["reflect"] == "Anything else you'd like to add about this?"

    def test_exhausted_emotional_thread_stays_silent(self):
        """FLAG ON + a capped heavy_emotional thread → NO generic (stops kindly)."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (False, None)
        fake_svc._next_node = {"id": "t-emo", "status": "open", "provenance": ["m1", "m2"]}  # turns=1, cap=1
        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="heavy_emotional")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json={"transcript": "still grieving"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["reflect"] is None

    def test_thread_past_generic_tail_stays_silent(self):
        """FLAG ON + a thread already PAST cap (turns > cap) → silent — never loops."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (False, None)
        fake_svc._next_node = {"id": "t-done", "status": "open", "provenance": ["m1", "m2", "m3"]}  # turns=2 > cap=1
        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="decision_pending")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json={"transcript": "yet more on it"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["reflect"] is None

    def test_capture_records_note_less_never_the_transcript_id(self):
        """FK safety: request.node_id is the TRANSCRIPT id on a voice capture — NOT a
        knowledge_nodes id — and the knowledge_node is extracted async after save, so
        none exists at reflect time. record_message must therefore be called with
        knowledge_node_id=None (the turn is encrypted into text_enc), NEVER the
        transcript id. Passing it violated context_messages_knowledge_node_id_fkey
        (23503) and failed the whole engine open to {reflect: null} (no follow-up)."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (True, "did they see a doctor?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post(
                "/capture/reflect",
                json={**_BASE_PAYLOAD, "node_id": "transcript-abc"},
            )

        assert resp.status_code == 200, resp.text
        # record_message call tuple = (kind, role, text, source, knowledge_node_id).
        rec = [c for c in fake_svc.calls if c[0] == "record_message"]
        assert rec, "record_message was not called"
        assert rec[0][4] is None, "must NOT pass the transcript id as knowledge_node_id (FK 23503)"

    def test_opt_out_offerable_false_on_first_mention(self):
        """FLAG ON + brand-new thread (provenance==1) → opt_out_offerable=false."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        # A fresh single-message thread — has not recurred.
        fake_svc._next_node = {"id": "thread-new", "status": "open", "provenance": ["m1"]}
        fake_svc._decide = (True, "did they see a doctor?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        assert resp.json()["opt_out_offerable"] is False

    def test_opt_out_offerable_true_after_recurrence(self):
        """FLAG ON + reply on a recurred OPEN thread (provenance grows >1) → true."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        # Existing OPEN thread already with one message; the reply appends a second →
        # _append_provenance returns provenance length 2 → topic recurred.
        fake_svc.nodes_by_id["thread-rec"] = {
            "id": "thread-rec", "status": "open", "provenance": ["m1"],
        }
        fake_svc._decide = (True, "any update?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post(
                "/capture/reflect",
                json={"transcript": "still thinking about it", "thread_id": "thread-rec"},
            )

        assert resp.status_code == 200, resp.text
        assert resp.json()["opt_out_offerable"] is True

    def test_resolved_turn_returns_null_but_keeps_thread_and_intent(self):
        """FLAG ON + resolved/fleeting → reflect=null (no follow-up), no followup_shown."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc._decide = (False, None)  # decide_follow_up says don't ask

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="resolved")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json={"transcript": "yes, all good now."})

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] is None
        assert body["thread_id"] == "thread-new"
        assert body["intent"] == "resolved"
        # No follow-up shown → no followup_shown event.
        assert not any(e["event_type"] == "followup_shown" for e in admin.inserted_events)

    def test_reply_on_thread_records_and_respects_turn_cap(self):
        """FLAG ON + reply on an OPEN thread_id → appended; capped thread → reflect=null."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        # Client names an existing OPEN thread.
        fake_svc.nodes_by_id["thread-42"] = {
            "id": "thread-42", "status": "open", "provenance": ["m1", "m2", "m3", "m4"],
        }
        # The per-thread turn cap is exceeded → decide says do not ask.
        fake_svc._decide = (False, None)

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post(
                "/capture/reflect",
                json={"transcript": "still not great", "thread_id": "thread-42"},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        # Reply was recorded onto the named thread (append, not a fresh create).
        kinds = [c[0] for c in fake_svc.calls]
        assert "_find_node_by_id" in kinds
        assert "_append_provenance" in kinds
        assert "attach_or_create" not in kinds  # reply on existing open thread
        # Capped thread → no follow-up, but the thread_id round-trips back.
        assert body["reflect"] is None
        assert body["thread_id"] == "thread-42"

    def test_reply_on_closed_thread_resumes(self):
        """FLAG ON + reply naming an OPTED-OUT thread → resume_or_merge."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()
        fake_svc.nodes_by_id["thread-old"] = {
            "id": "thread-old", "status": "opted_out", "provenance": ["m1"],
        }
        fake_svc._decide = (True, "back on this — any update?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post(
                "/capture/reflect",
                json={"transcript": "actually, picking this back up", "thread_id": "thread-old"},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        kinds = [c[0] for c in fake_svc.calls]
        assert "resume_or_merge" in kinds
        assert body["thread_id"] == "thread-resumed"
        assert body["reflect"] == "back on this — any update?"

    def test_over_cap_blocks_engine_followup(self):
        """FLAG ON + over the daily cap → reflect=null even for an open loop."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=30)
        fake_svc = FakeThreadService()
        fake_svc._decide = (True, "did they see a doctor?")

        p_classify, p_svc = _patch_engine(fake_svc, classify_intent="open_situation")
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture._reflect_daily_cap", return_value=30),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] is None
        assert body["thread_id"] == "thread-new"  # thread still grew; just no ask
        assert not any(e["event_type"] == "followup_shown" for e in admin.inserted_events)

    def test_engine_error_fails_open_null_not_500(self):
        """FLAG ON + engine/classify error → FAILS OPEN: reflect=null, status 200."""
        client, _ = _make_client()
        admin = _make_supabase_admin_mock(reflect_count_today=0)
        fake_svc = FakeThreadService()

        p_classify, p_svc = _patch_engine(fake_svc, classify_raises=True)
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            _patch_cohort("treatment"),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_BASE_PAYLOAD)

        assert resp.status_code == 200, resp.text  # never 500
        body = resp.json()
        assert body["reflect"] is None


# ===========================================================================
# Opt-out endpoint
# ===========================================================================


class TestOptOut:
    def test_opt_out_sets_status(self):
        """Owned thread → opt_out sets status='opted_out'."""
        client, _ = _make_client()
        fake_svc = FakeThreadService()
        fake_svc.nodes_by_id["thread-1"] = {
            "id": "thread-1", "status": "open", "provenance": ["m1"],
        }

        import api.services.followup_engine as fe
        with patch.object(fe, "get_thread_service", return_value=fake_svc):
            resp = client.post("/capture/followup/opt-out", json={"thread_id": "thread-1"})

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "opted_out"
        assert body["thread_id"] == "thread-1"
        assert ("opt_out", "thread-1") in fake_svc.calls

    def test_opt_out_unknown_or_unowned_is_404(self):
        """Unknown / not-owned thread (lookup returns None) → 404, never opt_out."""
        client, _ = _make_client()
        fake_svc = FakeThreadService()  # nodes_by_id empty → _find_node_by_id returns None

        import api.services.followup_engine as fe
        with patch.object(fe, "get_thread_service", return_value=fake_svc):
            resp = client.post("/capture/followup/opt-out", json={"thread_id": "someone-elses"})

        assert resp.status_code == 404, resp.text
        # opt_out must NOT have been called for a node we don't own.
        assert not any(c[0] == "opt_out" for c in fake_svc.calls)

    def test_opt_out_idempotent(self):
        """Opting out an already-opted-out thread is a no-op that still returns opted_out."""
        client, _ = _make_client()
        fake_svc = FakeThreadService()
        fake_svc.nodes_by_id["thread-2"] = {
            "id": "thread-2", "status": "opted_out", "provenance": ["m1"],
        }

        import api.services.followup_engine as fe
        with patch.object(fe, "get_thread_service", return_value=fake_svc):
            resp = client.post("/capture/followup/opt-out", json={"thread_id": "thread-2"})

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "opted_out"

    def test_opt_out_auth_required(self):
        """Without auth the endpoint rejects (401/403), never 200."""
        client = _make_unauth_client()
        resp = client.post("/capture/followup/opt-out", json={"thread_id": "x"})
        assert resp.status_code in (401, 403), resp.text
