"""
Consent Router — Path B Stage 3: Cryptographic Consent Infrastructure.

POST /consent/upload_public_key
  Store the user's Ed25519 public key for consent signature verification.
  Idempotent: overwrites if user uploads a new key.

POST /consent/sign_action
  Verify and store a signed consent record. Client signs a canonical JSON
  payload with their Ed25519 private key; backend verifies against stored
  public key before persisting.

GET /consent/history
  Return the user's consent records (paginated). Foundation for v1.1
  privacy audit screen.

Account deletion: consent_signatures is in the DELETE /users/me cascade.
"""

import base64
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.dependencies import get_current_user_id
from auth.client import get_supabase_admin
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/consent", tags=["Consent"])

VALID_ACTION_TYPES = {
    "upload_audio_enhance",
    "upload_audio_non_english",
    "upload_audio_lexi_voice",
}

TIMESTAMP_TOLERANCE = timedelta(hours=1)


# ============================================================================
# REQUEST / RESPONSE SCHEMAS
# ============================================================================

class UploadPublicKeyRequest(BaseModel):
    public_key: str = Field(
        ...,
        description="Base64-encoded Ed25519 public key (32 bytes raw)",
    )


class UploadPublicKeyResponse(BaseModel):
    status: str
    message: str


class SignActionRequest(BaseModel):
    action_type: str = Field(..., description="One of: upload_audio_enhance, upload_audio_non_english, upload_audio_lexi_voice")
    subject_id: str = Field(..., description="Subject identifier — UUID for recordings, 'lang_<code>_<date>' for language consent")
    subject_hash: str = Field(..., description="sha256:<hex> hash of the subject data")
    consent_payload: str = Field(..., description="Canonical JSON string of the consent payload")
    signature: str = Field(..., description="Base64-encoded Ed25519 signature over consent_payload bytes")
    document_versions: dict = Field(..., description='e.g. {"privacy_policy":"v1.0","faq":"v1.0","terms_of_service":"v1.0"}')
    language_code: Optional[str] = Field(None, description="BCP-47 language code for language-scoped consent (e.g. 'es', 'fr')")


class SignActionResponse(BaseModel):
    consent_id: str
    status: str


class ConsentRecord(BaseModel):
    id: str
    action_type: str
    subject_id: str
    created_at: str
    document_versions: dict
    purpose: Optional[str] = None
    revoked_at: Optional[str] = None


class ConsentHistoryResponse(BaseModel):
    count: int
    records: list[ConsentRecord]


class CheckActiveConsentRequest(BaseModel):
    action_type: str = Field(..., description="Consent action type to check")
    language_code: str = Field(..., description="BCP-47 language code (e.g. 'es', 'fr')")


class CheckActiveConsentResponse(BaseModel):
    has_active_consent: bool
    consent_id: Optional[str] = None
    expires_at: Optional[str] = None


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/upload_public_key", response_model=UploadPublicKeyResponse)
async def upload_public_key(
    body: UploadPublicKeyRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> UploadPublicKeyResponse:
    """Store user's Ed25519 public key. Idempotent."""
    try:
        raw_key = base64.b64decode(body.public_key)
    except Exception:
        raise HTTPException(status_code=422, detail="Invalid base64 encoding for public_key")

    if len(raw_key) != 32:
        raise HTTPException(
            status_code=422,
            detail=f"Ed25519 public key must be exactly 32 bytes, got {len(raw_key)}",
        )

    # Validate it's a real Ed25519 key
    try:
        Ed25519PublicKey.from_public_bytes(raw_key)
    except Exception:
        raise HTTPException(status_code=422, detail="Invalid Ed25519 public key")

    supabase = get_supabase_admin()
    await run_sync(
        lambda: supabase.table("users")
        .update({"consent_public_key": base64.b64encode(raw_key).decode()})
        .eq("supabase_user_id", str(user_id))
        .execute()
    )

    logger.info(f"[consent] Public key uploaded for user {user_id}")
    return UploadPublicKeyResponse(status="ok", message="Public key stored")


@router.post("/sign_action", response_model=SignActionResponse, status_code=201)
async def sign_action(
    body: SignActionRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> SignActionResponse:
    """Verify and store a signed consent record."""

    logger.info("[consent] sign_action called: action_type=%s subject_id=%s user=%s", body.action_type, body.subject_id, user_id)

    # --- Validate action_type ---
    if body.action_type not in VALID_ACTION_TYPES:
        logger.warning("[consent] REJECT: invalid action_type=%s", body.action_type)
        raise HTTPException(
            status_code=422,
            detail=f"Invalid action_type. Must be one of: {', '.join(sorted(VALID_ACTION_TYPES))}",
        )

    # --- Validate subject_hash format ---
    if not body.subject_hash.startswith("sha256:"):
        logger.warning("[consent] REJECT: subject_hash missing sha256: prefix")
        raise HTTPException(status_code=422, detail="subject_hash must start with 'sha256:'")

    # --- Parse and validate consent_payload ---
    try:
        payload = json.loads(body.consent_payload)
    except json.JSONDecodeError:
        logger.warning("[consent] REJECT: consent_payload not valid JSON")
        raise HTTPException(status_code=422, detail="consent_payload is not valid JSON")

    required_fields = {"version", "user_id", "action_type", "subject_id", "subject_hash", "timestamp", "document_versions", "purpose"}
    missing = required_fields - set(payload.keys())
    if missing:
        logger.warning("[consent] REJECT: missing fields=%s, got keys=%s", sorted(missing), sorted(payload.keys()))
        raise HTTPException(status_code=422, detail=f"consent_payload missing fields: {', '.join(sorted(missing))}")

    # --- Validate timestamp within tolerance ---
    try:
        ts = datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))
    except (ValueError, KeyError):
        logger.warning("[consent] REJECT: bad timestamp=%s", payload.get("timestamp"))
        raise HTTPException(status_code=422, detail="consent_payload.timestamp must be ISO 8601 UTC")

    now = datetime.now(timezone.utc)
    if abs(now - ts) > TIMESTAMP_TOLERANCE:
        logger.warning("[consent] REJECT: timestamp drift=%.0fs (tolerance=%ds)", abs(now - ts).total_seconds(), TIMESTAMP_TOLERANCE.total_seconds())
        raise HTTPException(
            status_code=422,
            detail="Timestamp is outside the 1-hour tolerance window (possible replay attack)",
        )

    # --- Fetch user's public key ---
    supabase = get_supabase_admin()
    user_row = await run_sync(
        lambda: supabase.table("users")
        .select("id, consent_public_key")
        .eq("supabase_user_id", str(user_id))
        .maybe_single()
        .execute()
    )

    if not user_row.data or not user_row.data.get("consent_public_key"):
        logger.warning("[consent] REJECT: no public key for user %s", user_id)
        raise HTTPException(
            status_code=422,
            detail="No consent public key on file. Upload public key first via POST /consent/upload_public_key",
        )

    # --- Verify Ed25519 signature ---
    try:
        stored_key = user_row.data["consent_public_key"]
        logger.info("[consent] stored_key type=%s repr=%r", type(stored_key).__name__, stored_key[:100] if isinstance(stored_key, str) else stored_key)
        # consent_public_key is bytea — Supabase Python client returns hex string
        # like "\\x4a43..." or a plain string. Handle all representations.
        if isinstance(stored_key, str) and stored_key.startswith("\\x"):
            # PostgreSQL hex-encoded bytea: "\\x4a4372..." → hex decode → base64 ASCII → base64 decode → 32 raw bytes
            b64_str = bytes.fromhex(stored_key[2:]).decode("ascii")
            raw_pub = base64.b64decode(b64_str)
        elif isinstance(stored_key, dict) and stored_key.get("type") == "Buffer":
            b64_str = bytes(stored_key["data"]).decode("ascii")
            raw_pub = base64.b64decode(b64_str)
        elif isinstance(stored_key, (bytes, bytearray)):
            # Raw bytes of the base64 string
            b64_str = stored_key.decode("ascii")
            raw_pub = base64.b64decode(b64_str)
        elif isinstance(stored_key, str):
            raw_pub = base64.b64decode(stored_key)
        else:
            raise ValueError(f"Unexpected stored_key type: {type(stored_key)}")
        pub_key = Ed25519PublicKey.from_public_bytes(raw_pub)
    except Exception as exc:
        logger.warning("[consent] REJECT: stored public key corrupt for user %s — %s", user_id, exc)
        raise HTTPException(status_code=422, detail="Stored public key is corrupt")

    try:
        sig_bytes = base64.b64decode(body.signature)
    except Exception:
        logger.warning("[consent] REJECT: invalid signature base64 for user %s", user_id)
        raise HTTPException(status_code=422, detail="Invalid base64 encoding for signature")

    try:
        pub_key.verify(sig_bytes, body.consent_payload.encode("utf-8"))
    except InvalidSignature:
        logger.warning("[consent] REJECT: signature verification FAILED for user %s", user_id)
        raise HTTPException(status_code=422, detail="Signature verification failed")

    # --- Store consent record ---
    internal_user_id = user_row.data["id"]

    record = {
        "user_id": str(internal_user_id),
        "action_type": body.action_type,
        "subject_id": body.subject_id,
        "subject_hash": body.subject_hash,
        "consent_payload": payload,
        "signature": base64.b64encode(sig_bytes).decode(),
        "public_key": base64.b64encode(raw_pub).decode(),
        "document_versions": body.document_versions,
    }
    if body.language_code:
        record["language_code"] = body.language_code

    result = await run_sync(
        lambda: supabase.table("consent_signatures").insert(record).execute()
    )

    consent_id = result.data[0]["id"] if result.data else "unknown"
    logger.info(f"[consent] Consent {consent_id} recorded for user {user_id}, action={body.action_type}")

    return SignActionResponse(consent_id=consent_id, status="recorded")


CONSENT_VALIDITY_HOURS = 24


@router.post("/check_active", response_model=CheckActiveConsentResponse)
async def check_active_consent(
    body: CheckActiveConsentRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> CheckActiveConsentResponse:
    """Check if user has an unexpired consent for a given action + language."""
    if body.action_type not in VALID_ACTION_TYPES:
        raise HTTPException(status_code=422, detail=f"Invalid action_type. Must be one of: {', '.join(sorted(VALID_ACTION_TYPES))}")

    supabase = get_supabase_admin()

    # Resolve internal user ID
    user_row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(user_id))
        .maybe_single()
        .execute()
    )
    if not user_row.data:
        return CheckActiveConsentResponse(has_active_consent=False)

    internal_id = user_row.data["id"]
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=CONSENT_VALIDITY_HOURS)).isoformat()

    # Find most recent unexpired consent for this user/action/language
    result = await run_sync(
        lambda: supabase.table("consent_signatures")
        .select("id, created_at")
        .eq("user_id", str(internal_id))
        .eq("action_type", body.action_type)
        .eq("language_code", body.language_code)
        .is_("revoked_at", "null")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )

    if not result.data:
        return CheckActiveConsentResponse(has_active_consent=False)

    row = result.data[0]
    created = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
    expires = created + timedelta(hours=CONSENT_VALIDITY_HOURS)

    return CheckActiveConsentResponse(
        has_active_consent=True,
        consent_id=row["id"],
        expires_at=expires.isoformat(),
    )


@router.get("/history", response_model=ConsentHistoryResponse)
async def consent_history(
    limit: int = Query(default=50, le=100, ge=1),
    offset: int = Query(default=0, ge=0),
    user_id: UUID = Depends(get_current_user_id),
) -> ConsentHistoryResponse:
    """Return user's consent records (paginated)."""
    supabase = get_supabase_admin()

    # Resolve internal user ID
    user_row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(user_id))
        .maybe_single()
        .execute()
    )

    if not user_row.data:
        return ConsentHistoryResponse(count=0, records=[])

    internal_id = user_row.data["id"]

    result = await run_sync(
        lambda: supabase.table("consent_signatures")
        .select("id, action_type, subject_id, created_at, document_versions, consent_payload, revoked_at")
        .eq("user_id", str(internal_id))
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )

    records = []
    for row in (result.data or []):
        payload = row.get("consent_payload") or {}
        records.append(ConsentRecord(
            id=row["id"],
            action_type=row["action_type"],
            subject_id=row["subject_id"],
            created_at=row["created_at"],
            document_versions=row.get("document_versions", {}),
            purpose=payload.get("purpose"),
            revoked_at=row.get("revoked_at"),
        ))

    return ConsentHistoryResponse(count=len(records), records=records)
