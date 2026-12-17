"""
Tests for GET /users/me/data-audit — P1-A1-030 Privacy Audit
"""

import pytest
from unittest.mock import MagicMock, patch
from uuid import UUID

from tests.api.conftest import TEST_USER_UUID

INTERNAL_USER_ID = "11111111-2222-3333-4444-555555555555"


def _make_user_row():
    return {
        "id": INTERNAL_USER_ID,
        "supabase_user_id": str(TEST_USER_UUID),
    }


class TestDataAuditResponseModel:
    """Test Pydantic model defaults."""

    def test_defaults(self):
        from api.routers.users import DataAuditResponse

        r = DataAuditResponse()
        assert r.transcripts_count == 0
        assert r.knowledge_nodes_count == 0
        assert r.consent_signatures_count == 0
        assert r.sessions_count == 0
        assert r.encrypted_transcripts == 0
        assert r.plaintext_transcripts == 0
        assert r.encrypted_knowledge_nodes == 0
        assert r.plaintext_knowledge_nodes == 0

    def test_with_values(self):
        from api.routers.users import DataAuditResponse

        r = DataAuditResponse(
            transcripts_count=10,
            knowledge_nodes_count=5,
            encrypted_transcripts=3,
            plaintext_transcripts=7,
            encrypted_knowledge_nodes=2,
            plaintext_knowledge_nodes=3,
            consent_signatures_count=1,
            sessions_count=4,
        )
        assert r.transcripts_count == 10
        assert r.encrypted_transcripts == 3
        assert r.plaintext_knowledge_nodes == 3


class TestDataAuditEndpoint:
    """Test the endpoint with mocked Supabase."""

    def _build_mock(self, *, user_exists=True, tx_total=5, tx_enc=2, kn_total=8, kn_enc=3, consent=1, sessions=4):
        sb = MagicMock()
        call_counts = {}

        def _table(name):
            chain = MagicMock()

            if name == "users":
                user_result = MagicMock()
                user_result.data = _make_user_row() if user_exists else None
                chain.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = user_result

            elif name == "transcripts":
                call_counts.setdefault("transcripts", 0)
                call_counts["transcripts"] += 1
                result = MagicMock()
                if call_counts["transcripts"] == 1:
                    result.count = tx_total
                    chain.select.return_value.eq.return_value.execute.return_value = result
                else:
                    result.count = tx_enc
                    chain.select.return_value.eq.return_value.not_.is_.return_value.execute.return_value = result

            elif name == "knowledge_nodes":
                call_counts.setdefault("knowledge_nodes", 0)
                call_counts["knowledge_nodes"] += 1
                result = MagicMock()
                if call_counts["knowledge_nodes"] == 1:
                    result.count = kn_total
                    chain.select.return_value.eq.return_value.execute.return_value = result
                else:
                    result.count = kn_enc
                    chain.select.return_value.eq.return_value.not_.is_.return_value.execute.return_value = result

            elif name == "consent_signatures":
                result = MagicMock()
                result.count = consent
                chain.select.return_value.eq.return_value.execute.return_value = result

            elif name == "sessions":
                result = MagicMock()
                result.count = sessions
                chain.select.return_value.eq.return_value.execute.return_value = result

            return chain

        sb.table = MagicMock(side_effect=_table)
        return sb

    def _get_client(self, sb):
        from api.app import create_app
        from api.dependencies import get_current_user_id
        from fastapi.testclient import TestClient

        app = create_app()
        app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

        with patch("api.routers.users.get_supabase_admin", return_value=sb):
            with patch("api.routers.users.run_sync", side_effect=lambda fn, *a: fn(*a)):
                client = TestClient(app)
                yield client

        app.dependency_overrides.clear()

    def test_returns_counts(self):
        sb = self._build_mock()
        for client in self._get_client(sb):
            resp = client.get("/users/me/data-audit")
            assert resp.status_code == 200
            data = resp.json()
            assert data["transcripts_count"] == 5
            assert data["knowledge_nodes_count"] == 8
            assert data["consent_signatures_count"] == 1
            assert data["sessions_count"] == 4
            assert data["encrypted_transcripts"] == 2
            assert data["plaintext_transcripts"] == 3
            assert data["encrypted_knowledge_nodes"] == 3
            assert data["plaintext_knowledge_nodes"] == 5

    def test_user_not_found(self):
        sb = self._build_mock(user_exists=False)
        for client in self._get_client(sb):
            resp = client.get("/users/me/data-audit")
            assert resp.status_code == 404

    def test_all_zeros(self):
        sb = self._build_mock(tx_total=0, tx_enc=0, kn_total=0, kn_enc=0, consent=0, sessions=0)
        for client in self._get_client(sb):
            resp = client.get("/users/me/data-audit")
            assert resp.status_code == 200
            data = resp.json()
            assert data["transcripts_count"] == 0
            assert data["plaintext_transcripts"] == 0
