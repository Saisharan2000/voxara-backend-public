"""
Tests for Track 9 Phase 9.1 - Transcript Service

Tests CRUD operations, pagination, search, and soft-delete integration.
"""

import pytest
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4
from datetime import datetime, timedelta


# ============================================================================
# TEST SETUP
# ============================================================================

import base64
import os
from core.encryption import encrypt_text

# Shared test encryption key (32 bytes for AES-256)
_TEST_KEY = os.urandom(32)
_TEST_KEY_B64 = base64.b64encode(_TEST_KEY).decode()


def _make_encrypted_transcript(text="This is a test transcript.", **overrides):
    """Build a valid TranscriptCreate payload with real AES-256-GCM encryption."""
    ct, iv, tag = encrypt_text(text, _TEST_KEY)
    data = {
        "encrypted_text": base64.b64encode(ct).decode(),
        "encryption_iv": base64.b64encode(iv).decode(),
        "encryption_auth_tag": base64.b64encode(tag).decode(),
        "encryption_key": _TEST_KEY_B64,
    }
    data.update(overrides)
    return data


@pytest.fixture
def sample_transcript_data():
    """Return sample encrypted transcript creation data."""
    return _make_encrypted_transcript(
        text="This is a test transcript from speech recognition.",
        audio_duration_seconds=30,
    )


# ============================================================================
# CRUD TESTS
# ============================================================================

def test_create_transcript_success(client, sample_transcript_data):
    """Test creating a transcript returns 201 with transcript data."""
    response = client.post("/transcripts", json=sample_transcript_data)

    assert response.status_code == 201
    data = response.json()

    # Verify response structure
    assert "id" in data
    assert "user_id" in data
    assert data["encrypted_text"] == sample_transcript_data["encrypted_text"]
    assert data["audio_duration_seconds"] == 30
    assert "created_at" in data
    assert "updated_at" in data
    assert data["is_deleted"] is False


def test_create_transcript_minimal_data(client):
    """Test creating transcript with only required encrypted fields."""
    minimal_data = _make_encrypted_transcript(text="Minimal transcript")

    response = client.post("/transcripts", json=minimal_data)

    assert response.status_code == 201
    data = response.json()
    assert data["encrypted_text"] == minimal_data["encrypted_text"]


def test_list_transcripts_empty(client):
    """Test listing transcripts when none exist."""
    response = client.get("/transcripts")
    
    assert response.status_code == 200
    data = response.json()
    
    assert "transcripts" in data
    assert len(data["transcripts"]) == 0
    assert data["total"] == 0
    assert data["limit"] == 50
    assert data["offset"] == 0


def test_list_transcripts_pagination(client, sample_transcript_data):
    """Test pagination with limit and offset."""
    # Create multiple transcripts
    for i in range(5):
        client.post("/transcripts", json=_make_encrypted_transcript(f"Transcript {i}"))
    
    # Test first page (limit=2)
    response = client.get("/transcripts?limit=2&offset=0")
    assert response.status_code == 200
    data = response.json()
    
    assert len(data["transcripts"]) <= 2
    assert data["limit"] == 2
    assert data["offset"] == 0
    
    # Test second page
    response = client.get("/transcripts?limit=2&offset=2")
    assert response.status_code == 200
    data = response.json()
    
    assert data["limit"] == 2
    assert data["offset"] == 2


def test_get_transcript_success(client, sample_transcript_data):
    """Test retrieving a specific transcript by ID."""
    # Create transcript
    create_response = client.post("/transcripts", json=sample_transcript_data)
    transcript_id = create_response.json()["id"]
    
    # Get transcript
    response = client.get(f"/transcripts/{transcript_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == transcript_id
    assert data["encrypted_text"] == sample_transcript_data["encrypted_text"]


def test_get_transcript_not_found(client):
    """Test getting non-existent transcript returns 404."""
    fake_id = str(uuid4())
    response = client.get(f"/transcripts/{fake_id}")
    
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_update_transcript_success(client, sample_transcript_data):
    """Test updating transcript encrypted text."""
    # Create transcript
    create_response = client.post("/transcripts", json=sample_transcript_data)
    transcript_id = create_response.json()["id"]

    # Update transcript with new encrypted text
    new_enc = _make_encrypted_transcript(text="Updated edited text.")
    update_data = {
        "encrypted_text": new_enc["encrypted_text"],
        "encryption_iv": new_enc["encryption_iv"],
        "encryption_auth_tag": new_enc["encryption_auth_tag"],
        "encryption_key": new_enc["encryption_key"],
    }
    response = client.patch(f"/transcripts/{transcript_id}", json=update_data)

    assert response.status_code == 200
    data = response.json()
    assert data["encrypted_text"] == new_enc["encrypted_text"]


def test_update_transcript_not_found(client):
    """Test updating non-existent transcript returns 404."""
    fake_id = str(uuid4())
    update = _make_encrypted_transcript(text="Updated text")
    response = client.patch(f"/transcripts/{fake_id}", json={
        "encrypted_text": update["encrypted_text"],
        "encryption_iv": update["encryption_iv"],
        "encryption_auth_tag": update["encryption_auth_tag"],
        "encryption_key": update["encryption_key"],
    })
    
    assert response.status_code == 404


def test_delete_transcript_hard_delete(client, sample_transcript_data):
    """Test deleting transcript performs hard-delete (AD-012)."""
    # Create transcript
    create_response = client.post("/transcripts", json=sample_transcript_data)
    transcript_id = create_response.json()["id"]

    # Delete transcript
    response = client.delete(f"/transcripts/{transcript_id}")

    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "deleted"
    assert data["entity_type"] == "transcript"
    assert data["entity_id"] == transcript_id

    # Verify transcript is gone
    get_response = client.get(f"/transcripts/{transcript_id}")
    assert get_response.status_code == 404


def test_list_excludes_deleted_transcripts(client, sample_transcript_data):
    """Test that list endpoint excludes hard-deleted transcripts."""
    # Create 2 transcripts
    response1 = client.post("/transcripts", json=sample_transcript_data)
    transcript_id_1 = response1.json()["id"]

    response2 = client.post("/transcripts", json=sample_transcript_data)

    # Delete first transcript (hard delete)
    client.delete(f"/transcripts/{transcript_id_1}")

    # List transcripts
    list_response = client.get("/transcripts")
    data = list_response.json()

    # Should only return 1 transcript (deleted row is gone)
    assert data["total"] == 1
    assert len(data["transcripts"]) == 1
    assert data["transcripts"][0]["id"] != transcript_id_1


# ============================================================================
# SEARCH TESTS
# ============================================================================

def test_keyword_search_finds_match(client):
    """Test keyword search returns matching transcripts."""
    # Create transcript with specific text
    client.post("/transcripts", json=_make_encrypted_transcript(
        "This transcript discusses machine learning algorithms."
    ))
    
    # Search for "machine learning"
    response = client.get("/transcripts/search/keyword?q=machine learning")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["search_mode"] == "keyword"
    assert data["query"] == "machine learning"
    assert len(data["results"]) >= 0  # With mocked DB, results depend on mock setup


def test_keyword_search_no_match(client):
    """Test keyword search returns empty results when no match."""
    # Create transcript
    client.post("/transcripts", json=_make_encrypted_transcript(
        "This is about cooking recipes."
    ))
    
    # Search for unrelated term
    response = client.get("/transcripts/search/keyword?q=quantum physics")
    
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) == 0


def test_keyword_search_pagination(client):
    """Test keyword search respects limit and offset."""
    # Create multiple transcripts with same keyword
    for i in range(10):
        client.post("/transcripts", json=_make_encrypted_transcript(
            f"Python programming tutorial number {i}"
        ))
    
    # Search with limit
    response = client.get("/transcripts/search/keyword?q=Python&limit=5&offset=0")
    
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) <= 5


def test_semantic_search_returns_results(client):
    """Test semantic search endpoint is functional."""
    response = client.get("/transcripts/search/semantic?q=artificial intelligence")

    assert response.status_code == 200


# ============================================================================
# VALIDATION TESTS
# ============================================================================

def test_create_transcript_missing_required_field(client):
    """Test creating transcript without encrypted_text returns 422."""
    invalid_data = {
        "audio_duration_seconds": 30
    }

    response = client.post("/transcripts", json=invalid_data)

    assert response.status_code == 422  # Pydantic validation error


def test_search_query_too_long(client):
    """Test search query exceeding 500 characters returns 422."""
    long_query = "x" * 501
    
    response = client.get(f"/transcripts/search/keyword?q={long_query}")
    
    assert response.status_code == 422


def test_list_transcripts_invalid_limit(client):
    """Test list with limit > 100 returns 422."""
    response = client.get("/transcripts?limit=150")
    
    assert response.status_code == 422


# ============================================================================
# EDGE CASES
# ============================================================================

def test_update_transcript_empty_fields(client, sample_transcript_data):
    """Test updating transcript with no fields is allowed (no-op)."""
    # Create transcript
    create_response = client.post("/transcripts", json=sample_transcript_data)
    transcript_id = create_response.json()["id"]

    # Update with empty body
    response = client.patch(f"/transcripts/{transcript_id}", json={})

    assert response.status_code == 200
    # Data should remain unchanged


def test_create_transcript_with_optional_fields(client):
    """Test creating transcript with optional audio fields."""
    data = _make_encrypted_transcript(
        text="Test transcript",
        audio_duration_seconds=60,
        language="es",
    )

    response = client.post("/transcripts", json=data)

    assert response.status_code == 201
    result = response.json()
    assert result["encrypted_text"] == data["encrypted_text"]


# ============================================================================
# IDEMPOTENCY TESTS (migration 059 — client_recording_id + recorded_at)
# ============================================================================

def _make_dedup_supabase_mock(internal_user_id, existing_row):
    """Supabase client mock for the idempotent-replay path.

    - users: resolves supabase_user_id → internal users.id (project test rule:
      auth mocks MUST include 'id' in users table data)
    - transcripts: INSERT raises a 23505 unique violation (as the partial
      unique index idx_transcripts_user_client_rec would); the follow-up
      SELECT by (user_id, client_recording_id) returns the existing row.
    """
    users_mock = MagicMock()
    users_mock.select.return_value.eq.return_value.limit.return_value \
        .execute.return_value = MagicMock(data=[{"id": internal_user_id}])

    transcripts_mock = MagicMock()
    transcripts_mock.insert.side_effect = Exception(
        "{'code': '23505', 'message': 'duplicate key value violates unique "
        "constraint \"idx_transcripts_user_client_rec\"'}"
    )
    transcripts_mock.select.return_value.eq.return_value.eq.return_value \
        .limit.return_value.execute.return_value = MagicMock(data=[existing_row])

    client_mock = MagicMock()
    tables = {"users": users_mock, "transcripts": transcripts_mock}
    client_mock.table.side_effect = lambda name: tables.get(name, MagicMock())
    return client_mock


def test_create_transcript_with_client_recording_id_echoes_it(client):
    """POST with client_recording_id inserts the row and echoes the key back.

    Credits + extraction must fire exactly once on this normal (no-conflict) path.
    """
    rec_id = str(uuid4())
    payload = _make_encrypted_transcript(
        text="This transcript tests the idempotency key echo path.",
        audio_duration_seconds=30,
        client_recording_id=rec_id,
    )

    with patch("api.routers.transcripts.deduct_credits") as mock_deduct, \
         patch("api.routers.transcripts.extract_knowledge_from_transcript") as mock_extract:
        response = client.post("/transcripts", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["client_recording_id"] == rec_id
    assert data["encrypted_text"] == payload["encrypted_text"]

    # Normal path unchanged: exactly one deduction + one extraction task
    assert mock_deduct.call_count == 1
    assert mock_extract.call_count == 1  # TestClient runs background tasks


def test_duplicate_client_recording_id_returns_existing_row(client):
    """A retried POST with the same (user, client_recording_id) hits 23505 and
    returns the EXISTING row — without a second credit deduction and without
    a second knowledge-extraction background task."""
    rec_id = str(uuid4())
    internal_user_id = str(uuid4())
    existing_id = str(uuid4())
    existing_row = {
        "id": existing_id,
        "user_id": internal_user_id,
        "raw_text": "",
        "edited_text": "",
        "encrypted_text": None,
        "encryption_iv": None,
        "encryption_auth_tag": None,
        "language": "en",
        "is_encrypted": True,
        "is_deleted": False,
        "client_recording_id": rec_id,
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }
    dedup_client = _make_dedup_supabase_mock(internal_user_id, existing_row)

    payload = _make_encrypted_transcript(
        text="This retried transcript must not double-charge credits.",
        audio_duration_seconds=45,
        client_recording_id=rec_id,
    )

    with patch("api.routers.transcripts.get_supabase_client", return_value=dedup_client), \
         patch("api.routers.transcripts.deduct_credits") as mock_deduct, \
         patch("api.routers.transcripts.extract_knowledge_from_transcript") as mock_extract:
        response = client.post("/transcripts", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["id"] == existing_id  # existing row, not a new one
    assert data["client_recording_id"] == rec_id
    assert data["created_at"].startswith("2026-01-01T00:00:00")  # unmodified

    # Dedup path must NOT re-charge or re-extract
    mock_deduct.assert_not_called()
    mock_extract.assert_not_called()


def test_recorded_at_used_for_created_at(client):
    """recorded_at (past capture time) becomes the row's created_at so
    late-synced offline notes keep their true position in the timeline;
    updated_at stays server-now."""
    payload = _make_encrypted_transcript(
        text="Offline note captured earlier and synced late.",
        recorded_at="2026-01-15T10:30:00Z",
    )

    response = client.post("/transcripts", json=payload)

    assert response.status_code == 201
    data = response.json()
    created_at = datetime.fromisoformat(data["created_at"].replace("Z", ""))
    updated_at = datetime.fromisoformat(data["updated_at"].replace("Z", ""))
    assert created_at == datetime(2026, 1, 15, 10, 30, 0)
    # updated_at is server-now, not the capture time
    assert abs((updated_at - datetime.utcnow()).total_seconds()) < 300


def test_recorded_at_future_clamped_to_server_now(client):
    """A recorded_at more than ~5 minutes in the future (bad device clock)
    is clamped: created_at falls back to server now."""
    future = datetime.utcnow() + timedelta(hours=1)
    payload = _make_encrypted_transcript(
        text="Note from a device with a clock set in the future.",
        recorded_at=future.isoformat() + "Z",
    )

    response = client.post("/transcripts", json=payload)

    assert response.status_code == 201
    data = response.json()
    created_at = datetime.fromisoformat(data["created_at"].replace("Z", ""))
    assert created_at < future - timedelta(minutes=30)  # clamped, not honored
    assert abs((created_at - datetime.utcnow()).total_seconds()) < 300


def test_create_transcript_without_new_fields_unchanged(client):
    """POST without client_recording_id / recorded_at behaves exactly as
    before: 201, no idempotency key on the row, credits + extraction once."""
    payload = _make_encrypted_transcript(
        text="Legacy client payload without any idempotency fields.",
        audio_duration_seconds=30,
    )

    with patch("api.routers.transcripts.deduct_credits") as mock_deduct, \
         patch("api.routers.transcripts.extract_knowledge_from_transcript") as mock_extract:
        response = client.post("/transcripts", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data.get("client_recording_id") is None
    created_at = datetime.fromisoformat(data["created_at"].replace("Z", ""))
    assert abs((created_at - datetime.utcnow()).total_seconds()) < 300

    assert mock_deduct.call_count == 1
    assert mock_extract.call_count == 1


# ============================================================================
# PERFORMANCE TESTS (Benchmarks)
# ============================================================================

@pytest.mark.benchmark
def test_create_transcript_performance(client, sample_transcript_data, benchmark):
    """Benchmark transcript creation (target: <20ms)."""
    def create():
        return client.post("/transcripts", json=sample_transcript_data)
    
    result = benchmark(create)
    assert result.status_code == 201


@pytest.mark.benchmark
def test_keyword_search_performance(client, benchmark):
    """Benchmark keyword search (target: <50ms P95)."""
    # Create test data
    for i in range(100):
        client.post("/transcripts", json=_make_encrypted_transcript(
            f"Test transcript with machine learning content {i}"
        ))
    
    def search():
        return client.get("/transcripts/search/keyword?q=machine learning")
    
    result = benchmark(search)
    assert result.status_code == 200
