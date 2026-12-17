"""Pytest configuration for API tests."""

import sys
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

# Add project root to Python path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

# Pre-mock sentence_transformers / huggingface_hub before api.app is imported.
# huggingface_hub has a metaclass conflict on Python 3.13 (HfHubHTTPError
# inherits from both HTTPError and OSError which have incompatible metaclasses).
sys.modules['sentence_transformers'] = MagicMock()
sys.modules['sentence_transformers.models'] = MagicMock()
sys.modules['sentence_transformers.util'] = MagicMock()
sys.modules['huggingface_hub'] = MagicMock()
sys.modules['huggingface_hub.utils'] = MagicMock()
sys.modules['transformers'] = MagicMock()
sys.modules['boto3'] = MagicMock()
sys.modules['botocore'] = MagicMock()
sys.modules['botocore.exceptions'] = MagicMock()

# Fixed test user UUID used across all api/ tests.
TEST_USER_UUID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


def _make_allow_decision():
    """Return a real EnforcementDecision that grants full access."""
    from api.entitlements.models import (
        EnforcementDecision, EnforcementMode, ReasonCode, FeatureId,
    )
    return EnforcementDecision(
        allowed=True,
        mode=EnforcementMode.FULL,
        feature=FeatureId.VOICE_TRANSCRIPTION,
        throttle_factor=1.0,
        reason_code=ReasonCode.STATE_ACTIVE,
        ui_message="",
    )


@pytest.fixture
def authed_app():
    """
    Return a fresh FastAPI app with auth + entitlement gate bypassed.

    - get_current_user_id → TEST_USER_UUID (satisfies N1 auth guard)
    - gate_feature → allow decision (bypasses plan/credit Supabase queries)
    """
    from unittest.mock import patch
    from api.app import create_app
    from api.dependencies import get_current_user_id

    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_UUID

    with patch("api.entitlements.feature_gate.gate_feature", return_value=_make_allow_decision()):
        yield app

    app.dependency_overrides.clear()


@pytest.fixture
def authed_client(authed_app):
    """TestClient wired to the auth-overridden app."""
    from fastapi.testclient import TestClient
    return TestClient(authed_app)
