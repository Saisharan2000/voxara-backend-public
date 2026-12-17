"""
Tests for the Subscription Expiry Reconciler (revenue-integrity backstop).

Safety contract under test:
  - Disabled (pure no-op) unless REVENUECAT_API_KEY is set.
  - Downgrades ONLY users RevenueCat confirms inactive.
  - Heals (never downgrades) users RevenueCat says are still active (missed RENEWAL).
  - Skips on API error/uncertainty — never downgrades on missing info.
  - Circuit breaker aborts on an implausible number of candidates.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from core.jobs import subscription_reconciler as recon
from core.jobs.subscription_reconciler import (
    revenuecat_active_until,
    _parse_rc_datetime,
    reconcile_subscriptions,
    MAX_CANDIDATES_SAFETY,
)

NOW = datetime(2026, 6, 10, 12, 0, 0, tzinfo=timezone.utc)
FUTURE = (NOW + timedelta(days=20)).isoformat().replace("+00:00", "Z")
PAST = (NOW - timedelta(days=20)).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
class TestParseDatetime:
    def test_parses_z_suffix(self):
        assert _parse_rc_datetime("2026-07-01T00:00:00Z") == datetime(2026, 7, 1, tzinfo=timezone.utc)

    def test_none_and_garbage(self):
        assert _parse_rc_datetime(None) is None
        assert _parse_rc_datetime("not-a-date") is None
        assert _parse_rc_datetime("") is None


class TestRevenuecatActiveUntil:
    def test_active_future_entitlement(self):
        sub = {"entitlements": {"premium": {"expires_date": FUTURE, "grace_period_expires_date": None}}}
        result = revenuecat_active_until(sub, NOW)
        assert result is not None and result > NOW

    def test_expired_entitlement_is_inactive(self):
        sub = {"entitlements": {"premium": {"expires_date": PAST, "grace_period_expires_date": None}}}
        assert revenuecat_active_until(sub, NOW) is None

    def test_lifetime_entitlement_is_active(self):
        sub = {"entitlements": {"premium": {"expires_date": None, "grace_period_expires_date": None}}}
        result = revenuecat_active_until(sub, NOW)
        assert result is not None and result > NOW

    def test_grace_period_keeps_active(self):
        sub = {"entitlements": {"premium": {"expires_date": PAST, "grace_period_expires_date": FUTURE}}}
        assert revenuecat_active_until(sub, NOW) is not None

    def test_no_entitlements_is_inactive(self):
        assert revenuecat_active_until({"entitlements": {}}, NOW) is None
        assert revenuecat_active_until({}, NOW) is None

    def test_latest_active_among_many(self):
        far = (NOW + timedelta(days=40)).isoformat().replace("+00:00", "Z")
        sub = {"entitlements": {
            "a": {"expires_date": FUTURE},
            "b": {"expires_date": far},
            "c": {"expires_date": PAST},
        }}
        result = revenuecat_active_until(sub, NOW)
        assert result == datetime.fromisoformat(far.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Reconcile flow — mocked supabase + RevenueCat
# ---------------------------------------------------------------------------
class _MockResp:
    def __init__(self, data):
        self.data = data


class _MockQuery:
    def __init__(self, table, store):
        self.table = table
        self.store = store
        self._update = None
        self._eq = None

    def select(self, *a, **k):
        return self

    def neq(self, *a, **k):
        return self

    def lt(self, *a, **k):
        return self

    def update(self, payload):
        self._update = payload
        return self

    def eq(self, col, val):
        self._eq = (col, val)
        return self

    def execute(self):
        if self._update is not None:
            self.store["updates"].append((self.table, self._eq, self._update))
            return _MockResp([])
        return _MockResp(self.store.get("candidates", []))


class _MockSupabase:
    def __init__(self, candidates):
        self.store = {"candidates": candidates, "updates": []}

    def table(self, name):
        return _MockQuery(name, self.store)


def _candidate(internal_id="u1", auth_id="auth1", plan="power"):
    return {
        "id": internal_id,
        "supabase_user_id": auth_id,
        "plan_id": plan,
        "subscription_expires_at": PAST,
    }


@pytest.fixture
def _enable_key(monkeypatch):
    monkeypatch.setenv("REVENUECAT_API_KEY", "sk_test_dummy")


async def test_noop_when_no_api_key(monkeypatch):
    """Without the key the job must not even touch Supabase."""
    monkeypatch.delenv("REVENUECAT_API_KEY", raising=False)
    with patch.object(recon, "get_supabase_client") as mock_db:
        await reconcile_subscriptions()
        mock_db.assert_not_called()


async def test_downgrades_when_revenuecat_inactive(_enable_key, monkeypatch):
    mock_db = _MockSupabase([_candidate()])
    monkeypatch.setattr(recon, "get_supabase_client", lambda **k: mock_db)

    async def fake_fetch(app_user_id, api_key):
        return {"entitlements": {"premium": {"expires_date": PAST}}}  # inactive

    monkeypatch.setattr(recon, "_fetch_rc_subscriber", fake_fetch)
    await reconcile_subscriptions()

    updates = mock_db.store["updates"]
    users_update = next(u for u in updates if u[0] == "users")
    assert users_update[2]["plan_id"] == "free"
    assert users_update[2]["subscription_expires_at"] is None
    assert any(u[0] == "user_profiles" for u in updates)


async def test_heals_when_revenuecat_active(_enable_key, monkeypatch):
    """Missed RENEWAL: stale expiry but active sub → heal, NEVER downgrade."""
    mock_db = _MockSupabase([_candidate()])
    monkeypatch.setattr(recon, "get_supabase_client", lambda **k: mock_db)

    async def fake_fetch(app_user_id, api_key):
        return {"entitlements": {"premium": {"expires_date": FUTURE}}}  # active

    monkeypatch.setattr(recon, "_fetch_rc_subscriber", fake_fetch)
    await reconcile_subscriptions()

    updates = mock_db.store["updates"]
    # No downgrade to free anywhere
    assert all(u[2].get("plan_id") != "free" for u in updates)
    users_update = next(u for u in updates if u[0] == "users")
    assert users_update[2]["subscription_state"] == "active"
    assert "subscription_expires_at" in users_update[2]


async def test_skips_on_api_error(_enable_key, monkeypatch):
    """RevenueCat unreachable → no action at all (never downgrade on uncertainty)."""
    mock_db = _MockSupabase([_candidate()])
    monkeypatch.setattr(recon, "get_supabase_client", lambda **k: mock_db)

    async def fake_fetch(app_user_id, api_key):
        return None  # error/uncertainty

    monkeypatch.setattr(recon, "_fetch_rc_subscriber", fake_fetch)
    await reconcile_subscriptions()

    assert mock_db.store["updates"] == []


async def test_circuit_breaker_aborts_on_too_many(_enable_key, monkeypatch):
    candidates = [_candidate(internal_id=f"u{i}", auth_id=f"a{i}") for i in range(MAX_CANDIDATES_SAFETY + 1)]
    mock_db = _MockSupabase(candidates)
    monkeypatch.setattr(recon, "get_supabase_client", lambda **k: mock_db)

    called = {"n": 0}

    async def fake_fetch(app_user_id, api_key):
        called["n"] += 1
        return {"entitlements": {}}

    monkeypatch.setattr(recon, "_fetch_rc_subscriber", fake_fetch)
    await reconcile_subscriptions()

    # Aborted before touching RevenueCat or writing anything.
    assert called["n"] == 0
    assert mock_db.store["updates"] == []


async def test_no_candidates_is_clean_noop(_enable_key, monkeypatch):
    mock_db = _MockSupabase([])
    monkeypatch.setattr(recon, "get_supabase_client", lambda **k: mock_db)
    await reconcile_subscriptions()
    assert mock_db.store["updates"] == []
