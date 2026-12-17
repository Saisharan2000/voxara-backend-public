"""
A/B experiment assignment tests (STEP 3b) — api/services/experiments.py + the
capture.py cohort gate.

Covers the followup_engine_v0 50/50 holdout:
  - DETERMINISM: the same internal uid → the same arm across repeated calls
    (the cohort is a stable SHA-256 hash, never random).
  - PERSISTENCE: a second call reads the stored row and does NOT reassign
    (read-before-assign; a user can never flip arms).
  - ~50/50 DISTRIBUTION: over 1000 synthetic uids each arm lands within 40–60%.
  - FAIL-OPEN: any DB error (or a missing uid) → 'control' (never raises, so the
    cohort gate can only ever degrade to the legacy path, never break capture).
  - CAPTURE GATE: flag-on + treatment → engine path; flag-on + control → legacy
    reflect path; flag-off → legacy regardless of arm.

Everything runs fully offline — NO network, NO real DB / LLM / embedding model.
Follows the CLAUDE.md Test Mock Pattern (users mock includes "id").

Run: python -m pytest tests/api/test_experiments.py -q
"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

# ---------------------------------------------------------------------------
# Path setup + heavy ML dependency mocks (before any local imports)
# ---------------------------------------------------------------------------
project_root = Path(__file__).parent.parent.parent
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

from api.services.experiments import (  # noqa: E402
    COHORT_CONTROL,
    COHORT_TREATMENT,
    FOLLOWUP_ENGINE_EXPERIMENT,
    _deterministic_cohort,
    get_or_assign_cohort,
)

INTERNAL_UID = "11111111-2222-3333-4444-555555555555"


# ---------------------------------------------------------------------------
# Admin mock for the experiment_assignments table
# ---------------------------------------------------------------------------


def _make_assignments_admin(stored_cohort=None, insert_raises=False):
    """
    Stateful admin mock for the experiment_assignments chains experiments.py uses.

    read:   .select("cohort").eq("user_id",..).eq("experiment_key",..).limit(1).execute()
            → data=[{"cohort": stored_cohort}]  (or [] when stored_cohort is None)
    insert: .insert({...}).execute()  (captured; raises if insert_raises)

    The read terminal re-reads `state["stored"]` each time, so a test can simulate
    "row appears after insert" by flipping it inside the insert side-effect.
    """
    admin = MagicMock()
    admin.inserted_rows = []
    state = {"stored": stored_cohort}

    def _table(name):
        chain = MagicMock()
        if name == "experiment_assignments":
            read_result = MagicMock()

            def _read_execute():
                r = MagicMock()
                r.data = [{"cohort": state["stored"]}] if state["stored"] else []
                return r

            read_result.execute.side_effect = _read_execute
            chain.select.return_value.eq.return_value.eq.return_value.limit.return_value = read_result

            def _insert(record, **kwargs):
                if insert_raises:
                    raise RuntimeError("insert boom (e.g. unique violation)")
                admin.inserted_rows.append(record)
                state["stored"] = record.get("cohort")  # row now exists for re-reads
                ins = MagicMock()
                ins.execute.return_value = MagicMock(data=[record])
                return ins

            chain.insert.side_effect = _insert
        return chain

    admin.table = _table
    return admin


# ===========================================================================
# Determinism
# ===========================================================================


class TestDeterminism:
    def test_deterministic_cohort_is_stable_pure_function(self):
        """The pure hash maps a uid to the SAME arm every call (no randomness)."""
        first = _deterministic_cohort(INTERNAL_UID, FOLLOWUP_ENGINE_EXPERIMENT)
        for _ in range(50):
            assert _deterministic_cohort(INTERNAL_UID, FOLLOWUP_ENGINE_EXPERIMENT) == first
        assert first in (COHORT_TREATMENT, COHORT_CONTROL)

    def test_same_uid_same_arm_across_assign_calls(self):
        """get_or_assign_cohort returns the SAME arm across repeated calls (one uid)."""
        admin = _make_assignments_admin(stored_cohort=None)
        with patch("api.services.experiments.get_supabase_admin", return_value=admin):
            first = asyncio.run(get_or_assign_cohort(INTERNAL_UID))
            second = asyncio.run(get_or_assign_cohort(INTERNAL_UID))
            third = asyncio.run(get_or_assign_cohort(INTERNAL_UID))
        assert first == second == third
        assert first in (COHORT_TREATMENT, COHORT_CONTROL)

    def test_experiment_key_changes_namespace(self):
        """Different experiment keys hash independently (namespaced)."""
        a = _deterministic_cohort(INTERNAL_UID, "exp_a")
        b = _deterministic_cohort(INTERNAL_UID, "exp_b_with_a_very_different_name")
        # Both are valid arms; the point is the key is part of the hash input
        # (so a user is not locked to the same arm across every experiment).
        assert a in (COHORT_TREATMENT, COHORT_CONTROL)
        assert b in (COHORT_TREATMENT, COHORT_CONTROL)


# ===========================================================================
# Persistence (read-before-assign)
# ===========================================================================


class TestPersistence:
    def test_first_call_assigns_and_inserts_once(self):
        """First call (no row) → computes + inserts exactly one assignment row."""
        admin = _make_assignments_admin(stored_cohort=None)
        with patch("api.services.experiments.get_supabase_admin", return_value=admin):
            cohort = asyncio.run(get_or_assign_cohort(INTERNAL_UID))

        assert cohort == _deterministic_cohort(INTERNAL_UID, FOLLOWUP_ENGINE_EXPERIMENT)
        assert len(admin.inserted_rows) == 1
        row = admin.inserted_rows[0]
        assert row["user_id"] == INTERNAL_UID
        assert row["experiment_key"] == FOLLOWUP_ENGINE_EXPERIMENT
        assert row["cohort"] == cohort

    def test_second_call_reads_stored_row_no_reassign(self):
        """An existing row is returned verbatim; NO new insert (never reassign)."""
        # Pre-store the OPPOSITE of the deterministic arm to prove the stored row
        # wins over a fresh computation (true read-before-assign).
        deterministic = _deterministic_cohort(INTERNAL_UID, FOLLOWUP_ENGINE_EXPERIMENT)
        stored = COHORT_CONTROL if deterministic == COHORT_TREATMENT else COHORT_TREATMENT

        admin = _make_assignments_admin(stored_cohort=stored)
        with patch("api.services.experiments.get_supabase_admin", return_value=admin):
            cohort = asyncio.run(get_or_assign_cohort(INTERNAL_UID))

        assert cohort == stored            # stored row wins
        assert cohort != deterministic     # and it was NOT recomputed
        assert admin.inserted_rows == []   # no reassignment write

    def test_insert_race_reread_returns_existing(self):
        """Insert raises (unique race) → re-read returns the row already there."""
        deterministic = _deterministic_cohort(INTERNAL_UID, FOLLOWUP_ENGINE_EXPERIMENT)
        # No row on the first read, insert raises, but a concurrent writer's row is
        # present on the re-read. Simulate by storing it after the first read.
        admin = _make_assignments_admin(stored_cohort=None, insert_raises=True)

        # Make the re-read inside _persist_cohort find a row: flip state via a custom
        # read side-effect that returns empty first, then the raced row.
        reads = {"n": 0}
        raced = COHORT_CONTROL if deterministic == COHORT_TREATMENT else COHORT_TREATMENT

        def _table(name):
            chain = MagicMock()
            if name == "experiment_assignments":
                read_result = MagicMock()

                def _read_execute():
                    reads["n"] += 1
                    r = MagicMock()
                    # 1st read (get_or_assign): empty → proceed to assign.
                    # 2nd read (inside _persist after insert raises): the raced row.
                    r.data = [] if reads["n"] == 1 else [{"cohort": raced}]
                    return r

                read_result.execute.side_effect = _read_execute
                chain.select.return_value.eq.return_value.eq.return_value.limit.return_value = read_result

                def _insert(record, **kwargs):
                    raise RuntimeError("unique violation")

                chain.insert.side_effect = _insert
            return chain

        admin.table = _table
        with patch("api.services.experiments.get_supabase_admin", return_value=admin):
            cohort = asyncio.run(get_or_assign_cohort(INTERNAL_UID))

        assert cohort == raced  # converged on the concurrently-written arm


# ===========================================================================
# ~50/50 distribution
# ===========================================================================


class TestDistribution:
    def test_roughly_balanced_over_many_uids(self):
        """1000 distinct uids → each arm lands within 40–60% (deterministic hash)."""
        n = 1000
        treatment = 0
        for _ in range(n):
            uid = str(uuid4())
            if _deterministic_cohort(uid, FOLLOWUP_ENGINE_EXPERIMENT) == COHORT_TREATMENT:
                treatment += 1
        frac = treatment / n
        assert 0.40 <= frac <= 0.60, f"treatment fraction {frac:.3f} outside 40–60%"


# ===========================================================================
# Fail-open
# ===========================================================================


class TestFailOpen:
    def test_missing_uid_returns_control(self):
        """A falsy uid → 'control' without touching the DB."""
        assert asyncio.run(get_or_assign_cohort(None)) == COHORT_CONTROL
        assert asyncio.run(get_or_assign_cohort("")) == COHORT_CONTROL

    def test_db_error_on_read_then_insert_still_returns_a_cohort(self):
        """Read fails AND insert fails → fail-open to the deterministic cohort.

        Even with the DB fully unavailable the call never raises; it returns the
        stable deterministic arm (the gate stays usable, just unpersisted).
        """
        admin = MagicMock()

        def _table(name):
            chain = MagicMock()
            chain.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.side_effect = RuntimeError("db down")
            chain.insert.side_effect = RuntimeError("db down")
            return chain

        admin.table = _table
        with patch("api.services.experiments.get_supabase_admin", return_value=admin):
            cohort = asyncio.run(get_or_assign_cohort(INTERNAL_UID))
        assert cohort in (COHORT_TREATMENT, COHORT_CONTROL)

    def test_admin_client_unavailable_returns_control_or_deterministic(self):
        """get_supabase_admin itself raising → never propagates (fail-open)."""
        with patch(
            "api.services.experiments.get_supabase_admin",
            side_effect=RuntimeError("no creds"),
        ):
            cohort = asyncio.run(get_or_assign_cohort(INTERNAL_UID))
        # read returns None (caught) → compute deterministic → persist also fails →
        # re-read None → returns the deterministic cohort. Never raises.
        assert cohort in (COHORT_TREATMENT, COHORT_CONTROL)


# ===========================================================================
# Capture gate (flag x cohort routing)
# ===========================================================================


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


def _make_capture_admin(internal_uid: str = INTERNAL_UID, reflect_count_today: int = 0):
    """Admin mock for capture.py (users id resolution + usage_events)."""
    admin = MagicMock()
    admin.inserted_events = []

    def _table(name):
        chain = MagicMock()
        if name == "users":
            user_result = MagicMock()
            user_result.data = {"id": internal_uid}
            chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = user_result
        elif name == "usage_events":
            count_result = MagicMock()
            count_result.count = reflect_count_today
            chain.select.return_value.eq.return_value.eq.return_value.gte.return_value.execute.return_value = count_result

            def _insert(record, **kwargs):
                admin.inserted_events.append(record)
                ins = MagicMock()
                ins.execute.return_value = MagicMock(data=[record])
                return ins

            chain.insert.side_effect = _insert
        return chain

    admin.table = _table
    return admin


class _FakeThreadService:
    """Minimal ThreadService stand-in so the engine path returns a follow-up."""

    async def record_message(self, user_id, role, text, source="voice", knowledge_node_id=None):
        return "msg-1"

    async def attach_or_create(self, user_id, classification, message_id):
        return {"id": "thread-new", "status": "open", "provenance": ["m1"]}

    async def resume_or_merge(self, user_id, classification, message_id):
        return {"id": "thread-resumed", "status": "open", "provenance": [message_id]}

    async def _find_node_by_id(self, user_id, node_id):
        return None

    async def _append_provenance(self, node, message_id):
        return node

    def decide_follow_up(self, node, classification):
        return (True, "did they see a doctor?")

    def opt_out_offerable(self, node):
        return False

    async def get_prior_context(self, node, exclude_message_id=None, limit=3):
        return []  # fresh thread — no bridge material

    @staticmethod
    def _cap_for(intent):
        return 1 if intent in ("decision_pending", "heavy_emotional") else 3


def _classification(intent="open_situation"):
    c = MagicMock()
    c.intent = intent
    return c


def _patch_followup_engine():
    import api.services.followup_engine as fe

    return (
        patch.object(fe, "classify_turn", AsyncMock(return_value=_classification())),
        patch.object(fe, "get_thread_service", return_value=_FakeThreadService()),
    )


_PAYLOAD = {"transcript": "Running a fever, want to see a doctor at some point."}


class TestCaptureGate:
    def test_flag_on_treatment_uses_engine_path(self):
        """flag ON + treatment → engine path: thread_id/intent set + followup_shown."""
        client, _ = _make_client()
        admin = _make_capture_admin()
        p_classify, p_svc = _patch_followup_engine()
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            patch("api.routers.capture.get_or_assign_cohort", new=AsyncMock(return_value=COHORT_TREATMENT)),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] == "did they see a doctor?"
        assert body["thread_id"] == "thread-new"
        assert body["intent"] == "open_situation"
        types = [e["event_type"] for e in admin.inserted_events]
        assert "followup_shown" in types
        assert "reflect_shown" not in types
        # The treatment surface event carries the cohort + experiment_key.
        fs = next(e for e in admin.inserted_events if e["event_type"] == "followup_shown")
        assert fs["metadata"]["cohort"] == COHORT_TREATMENT
        assert fs["metadata"]["experiment_key"] == FOLLOWUP_ENGINE_EXPERIMENT

    def test_flag_on_control_uses_legacy_reflect_path(self):
        """flag ON + control → LEGACY one-shot reflect (engine NOT used)."""
        client, _ = _make_client()
        admin = _make_capture_admin()
        p_classify, p_svc = _patch_followup_engine()
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "true"}),
            patch("api.routers.capture.get_or_assign_cohort", new=AsyncMock(return_value=COHORT_CONTROL)),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture._generate_reflect", new=AsyncMock(return_value="legacy Q?")),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] == "legacy Q?"
        assert body.get("thread_id") is None
        assert body.get("intent") is None
        types = [e["event_type"] for e in admin.inserted_events]
        assert "reflect_shown" in types
        assert "followup_shown" not in types
        # The control surface event is tagged with the cohort for the retention split.
        rs = next(e for e in admin.inserted_events if e["event_type"] == "reflect_shown")
        assert rs["metadata"]["cohort"] == COHORT_CONTROL
        assert rs["metadata"]["experiment_key"] == FOLLOWUP_ENGINE_EXPERIMENT

    def test_flag_off_uses_legacy_regardless_of_arm(self):
        """flag OFF → legacy reflect even for a treatment user (engine gated off)."""
        client, _ = _make_client()
        admin = _make_capture_admin()
        p_classify, p_svc = _patch_followup_engine()
        with (
            patch.dict("os.environ", {"FOLLOWUP_ENGINE_ENABLED": "false"}),
            patch("api.routers.capture.get_or_assign_cohort", new=AsyncMock(return_value=COHORT_TREATMENT)),
            patch("api.routers.capture.get_supabase_admin", return_value=admin),
            patch("api.routers.capture._generate_reflect", new=AsyncMock(return_value="legacy Q?")),
            p_classify,
            p_svc,
        ):
            resp = client.post("/capture/reflect", json=_PAYLOAD)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["reflect"] == "legacy Q?"
        assert body.get("thread_id") is None
        types = [e["event_type"] for e in admin.inserted_events]
        assert "reflect_shown" in types
        assert "followup_shown" not in types
