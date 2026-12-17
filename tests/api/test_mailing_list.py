"""
CP2 — Mailing-list opt-in tests.

Covers:
  • POST   /mailing-list/subscribe   → upsert + 200
  • DELETE /mailing-list/subscribe   → unsubscribe + 200
  • GET    /mailing-list/status      → {subscribed: bool}
  • _consume_lexi_quota +50 bonus    → active subscriber's monthly cap is +50;
                                        non-subscriber unchanged; unlimited plan untouched.

All tests run fully offline — no real DB / Supabase. Mock pattern mirrors
tests/api/test_lexi.py and test_feedback.py.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

# Path + heavy ML dependency mocks (before any local imports)
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
for _mod in (
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

from fastapi.testclient import TestClient  # noqa: E402
from api.app import create_app             # noqa: E402
from api.dependencies import get_current_user_id  # noqa: E402
from api.entitlements.models import PlanId  # noqa: E402

TEST_AUTH_UID = uuid4()
INTERNAL_UID = str(uuid4())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_client():
    """TestClient with auth overridden to TEST_AUTH_UID."""
    app = create_app()

    async def _override() -> UUID:
        return TEST_AUTH_UID

    app.dependency_overrides[get_current_user_id] = _override
    return TestClient(app, raise_server_exceptions=False)


def _supabase_for_router(status_rows=None):
    """
    Mock supabase client for the mailing_list router.

    - users:                       resolve internal_user_id
    - mailing_list_subscribers:    upsert / update / select(status) chains
    *status_rows* drives GET /status: list of rows (truthy = subscribed) or [].
    """
    mock = MagicMock()

    user_result = MagicMock()
    user_result.data = [{"id": INTERNAL_UID}]

    status_result = MagicMock()
    status_result.data = status_rows if status_rows is not None else []

    ok_result = MagicMock()
    ok_result.data = [{"id": str(uuid4())}]

    # Memoize per-table mocks so the router and the test inspect the SAME object
    # (table.side_effect would otherwise mint a fresh mock on every .table() call).
    _tables: dict = {}

    def _make_table(name):
        tbl = MagicMock()
        if name == "users":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = user_result
        elif name == "mailing_list_subscribers":
            # upsert(...).execute()
            tbl.upsert.return_value.execute.return_value = ok_result
            # update(...).eq(...).execute()
            tbl.update.return_value.eq.return_value.execute.return_value = ok_result
            # select(...).eq(...).is_(...).limit(...).execute()
            tbl.select.return_value.eq.return_value.is_.return_value.limit.return_value.execute.return_value = status_result
        return tbl

    def _table(name):
        if name not in _tables:
            _tables[name] = _make_table(name)
        return _tables[name]

    mock.table.side_effect = _table
    return mock


# ---------------------------------------------------------------------------
# Endpoint tests
# ---------------------------------------------------------------------------

class TestMailingListEndpoints:

    def test_subscribe_returns_200_and_upserts(self):
        supabase = _supabase_for_router()
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.post("/mailing-list/subscribe", json={"email": "user@example.com"})

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["subscribed"] is True

        # Verify the upsert payload: email set, opted_in_at set, unsubscribed_at cleared.
        upsert_call = supabase.table("mailing_list_subscribers").upsert.call_args
        record = upsert_call[0][0]
        assert record["email"] == "user@example.com"
        assert record["user_id"] == INTERNAL_UID
        assert record["unsubscribed_at"] is None
        assert record["opted_in_at"] is not None

    def test_subscribe_rejects_invalid_email(self):
        supabase = _supabase_for_router()
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.post("/mailing-list/subscribe", json={"email": "not-an-email"})
        assert resp.status_code == 422, resp.text

    def test_unsubscribe_sets_unsubscribed_at(self):
        supabase = _supabase_for_router()
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.delete("/mailing-list/subscribe")

        assert resp.status_code == 200, resp.text
        assert resp.json()["subscribed"] is False

        update_call = supabase.table("mailing_list_subscribers").update.call_args
        update_payload = update_call[0][0]
        assert update_payload["unsubscribed_at"] is not None

    def test_status_subscribed_true_when_active_row(self):
        supabase = _supabase_for_router(status_rows=[{"opted_in_at": "2026-06-27T00:00:00Z", "unsubscribed_at": None}])
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.get("/mailing-list/status")
        assert resp.status_code == 200, resp.text
        assert resp.json()["subscribed"] is True

    def test_status_subscribed_false_when_no_row(self):
        supabase = _supabase_for_router(status_rows=[])
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.get("/mailing-list/status")
        assert resp.status_code == 200, resp.text
        assert resp.json()["subscribed"] is False

    def test_subscribe_404_when_no_user_profile(self):
        supabase = MagicMock()
        no_user = MagicMock()
        no_user.data = []
        supabase.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = no_user
        with patch("api.routers.mailing_list.get_supabase_client", return_value=supabase):
            client = _make_client()
            resp = client.post("/mailing-list/subscribe", json={"email": "user@example.com"})
        assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# +50 Lexi bonus tests (api.routers.lexi._consume_lexi_quota)
# ---------------------------------------------------------------------------

def _admin_mock_for_quota(subscriber_rows):
    """
    Mock get_supabase_admin() for _consume_lexi_quota.

    Captures the p_limit handed to the consume_lexi_quota RPC so tests can assert
    the +50 bonus was (or wasn't) applied. *subscriber_rows* drives the
    mailing_list_subscribers lookup: non-empty list = active subscriber.
    """
    admin = MagicMock()
    captured = {}

    sub_result = MagicMock()
    sub_result.data = subscriber_rows

    # POWER_UNLIMITED runs a daily fair-use count on usage_events first — give it
    # a real integer count (0) so the >= comparison doesn't choke on a MagicMock.
    daily_result = MagicMock()
    daily_result.count = 0

    def _table(name):
        tbl = MagicMock()
        if name == "mailing_list_subscribers":
            (tbl.select.return_value.eq.return_value.is_.return_value
                .not_.is_.return_value.limit.return_value.execute.return_value) = sub_result
        elif name == "usage_events":
            (tbl.select.return_value.eq.return_value.eq.return_value
                .gte.return_value.execute.return_value) = daily_result
        return tbl

    admin.table.side_effect = _table

    rpc_exec = MagicMock()
    rpc_exec.data = 1  # one slot consumed, under cap → allowed

    def _rpc(fn_name, params):
        if fn_name == "consume_lexi_quota":
            captured["p_limit"] = params.get("p_limit")
        return MagicMock(execute=MagicMock(return_value=rpc_exec))

    admin.rpc = MagicMock(side_effect=_rpc)
    return admin, captured


class TestLexiBonus:

    def test_active_subscriber_gets_plus_50(self):
        """STUDENT base 50 + active mailing-list opt-in → effective cap 100 passed to RPC."""
        from api.routers.lexi import _consume_lexi_quota

        admin, captured = _admin_mock_for_quota(subscriber_rows=[{"opted_in_at": "2026-06-27T00:00:00Z"}])
        with patch("api.routers.lexi.get_supabase_admin", return_value=admin):
            allowed, used, limit = _consume_lexi_quota(INTERNAL_UID, PlanId.STUDENT)

        assert allowed is True
        assert captured["p_limit"] == 100   # 50 base + 50 bonus
        assert limit == 100

    def test_non_subscriber_no_bonus(self):
        """No active row → base STUDENT cap (50) unchanged."""
        from api.routers.lexi import _consume_lexi_quota

        admin, captured = _admin_mock_for_quota(subscriber_rows=[])
        with patch("api.routers.lexi.get_supabase_admin", return_value=admin):
            allowed, used, limit = _consume_lexi_quota(INTERNAL_UID, PlanId.STUDENT)

        assert allowed is True
        assert captured["p_limit"] == 50
        assert limit == 50

    def test_free_plan_subscriber_gets_plus_50(self):
        """FREE base 30 + opt-in → 80 (free-tier growth lever)."""
        from api.routers.lexi import _consume_lexi_quota

        admin, captured = _admin_mock_for_quota(subscriber_rows=[{"opted_in_at": "2026-06-27T00:00:00Z"}])
        with patch("api.routers.lexi.get_supabase_admin", return_value=admin):
            allowed, used, limit = _consume_lexi_quota(INTERNAL_UID, PlanId.FREE)

        assert captured["p_limit"] == 80   # 30 base + 50 bonus
        assert limit == 80

    def test_unlimited_plan_no_bonus_and_no_subscriber_query(self):
        """POWER_UNLIMITED base limit is None → +50 must NOT be added; no subscriber lookup."""
        from api.routers.lexi import _consume_lexi_quota

        admin, captured = _admin_mock_for_quota(subscriber_rows=[{"opted_in_at": "2026-06-27T00:00:00Z"}])
        with patch("api.routers.lexi.get_supabase_admin", return_value=admin):
            allowed, used, limit = _consume_lexi_quota(INTERNAL_UID, PlanId.POWER_UNLIMITED)

        assert limit is None  # bonus never turned None into a number
        assert captured["p_limit"] is None
        # The subscriber table must NOT have been queried for an unlimited plan.
        queried_tables = [c.args[0] for c in admin.table.call_args_list]
        assert "mailing_list_subscribers" not in queried_tables
