"""
Users Router — Track 25 Legal & Compliance Foundation + Track 12.X.7 Gap Fixes.

GET /users/me:
  Returns the authenticated user's profile including subscription_state and plan_id.
  Used by the frontend to sync real subscription state after purchase, token refresh,
  or session restore.  Auth: JWT required.

DELETE /users/me:
  Hard-deletes all data belonging to the requesting user across every table,
  then removes the Supabase auth account.

  Consent records (consent_signatures, legal_consent_log) are ANONYMIZED rather
  than deleted — PII is stripped and user_id is replaced with a deterministic
  SHA-256 hash for GDPR Article 7 proof-of-consent compliance.

  Order of deletion follows FK constraints (children before parents):
    push_tokens → [anonymize consent_signatures] → [anonymize legal_consent_log]
    → lexi_reports → lexi_usage → notification_log → cost_events
    → grievances → credit_transactions → usage_events → user_feedback
    → knowledge_nodes → transcripts → sessions → subscriptions
    → user_profiles → context_edges → context_nodes → context_messages
    → experiment_assignments → mailing_list_subscribers
    → users row → Supabase auth account

  Idempotent: returns 204 even if the user row or auth account no longer exists.
  Auth: JWT required (user deletes own account).
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Any, Optional

from api.dependencies import get_current_user_id
from api.services.s3_service import S3Service
from auth.client import get_supabase_admin
from core.database.async_utils import run_sync
from core.encryption import b64_to_bytea_hex, bytea_hex_to_b64

logger = logging.getLogger(__name__)

_export_timestamps: dict[str, float] = defaultdict(float)
EXPORT_RATE_LIMIT_SECONDS = 10

# ---------------------------------------------------------------------------
# PIN-wrapped key escrow (migration 049) — constants
# ---------------------------------------------------------------------------
# GET /users/me/key-escrow is the only attempt-consuming op. After this many
# failed attempts the row locks for backoff_seconds(failed_attempts).
ESCROW_MAX_ATTEMPTS = 5

# Exponential backoff (seconds) keyed by failed_attempts count. Defaults to
# ESCROW_BACKOFF_DEFAULT (24h) once failed_attempts >= 10.
ESCROW_BACKOFF_TABLE: dict[int, int] = {5: 60, 6: 300, 7: 900, 8: 3600, 9: 21600}
ESCROW_BACKOFF_DEFAULT = 86400  # 24h cap

# HMAC key for the attempt token. Fail-safe: if unset, /confirm rejects all
# tokens (recovery still works; the guess-counter just won't reset until a
# fresh PUT). Add to prod env via the .env workflow (ask founder).
KEY_ESCROW_ATTEMPT_SECRET = os.environ.get("KEY_ESCROW_ATTEMPT_SECRET", "")

# Attempt token validity window (seconds) and per-blob byte ceiling.
ESCROW_TOKEN_TTL_SECONDS = 300
ESCROW_MAX_FIELD_BYTES = 256

_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")

router = APIRouter(prefix="/users", tags=["users"])


# ---------------------------------------------------------------------------
# GET /users/me — Track 12.X.7 Gap Fix 3 (subscription state sync)
# ---------------------------------------------------------------------------

class UserMeResponse(BaseModel):
    id: str
    email: Optional[str] = None
    subscription_state: str = "free"
    plan_id: str = "free"
    cancel_at_period_end: bool = False
    subscription_expires_at: Optional[str] = None
    role: str = "user"
    has_encrypted_data: bool = False
    # Representative SHA-256 fingerprint of the key the user's encrypted records were
    # written with (per-record column encryption_key_fingerprint). The client compares
    # its local key's fingerprint against this to detect a wrong/missing key WITHOUT
    # ever transmitting the key. None when the user has no encrypted data.
    encryption_key_fingerprint: Optional[str] = None
    # True when the user has a PIN-wrapped key-escrow blob (migration 049). The
    # client uses this to gate the seamless PIN-recovery modal. Computed via a
    # cheap head=True existence check; the blob itself is never returned here.
    has_key_escrow: bool = False


# ---------------------------------------------------------------------------
# PIN-wrapped key escrow (migration 049) — request/response models
# ---------------------------------------------------------------------------

class EscrowPutRequest(BaseModel):
    """Upsert a PIN-wrapped copy of the user's 32-byte data key.

    All byte fields are base64; the server stores opaque ciphertext only and
    has neither the PIN nor the KEK — it cannot unwrap this blob.
    """
    wrapped_key: str          # base64 AES-256-GCM ciphertext of the raw key
    wrap_iv: str              # base64 12-byte GCM nonce
    wrap_auth_tag: str        # base64 16-byte GCM auth tag
    kdf_salt: str             # base64 Argon2id salt
    kdf_params: dict          # {alg:'argon2id', t, m, p, v}
    key_fingerprint: str      # sha256(rawKey) hex — must match data fingerprint
    pin_length: int = 6
    escrow_version: int = 1


class EscrowStatusResponse(BaseModel):
    """Returned by PUT — confirms the blob is stored (no ciphertext echoed)."""
    exists: bool = True
    key_fingerprint: str
    kdf_params: dict
    updated_at: Optional[str] = None


class EscrowFetchResponse(BaseModel):
    """Returned by GET — the opaque blob plus an HMAC attempt token.

    The server cannot unwrap any of this; the client derives the KEK from the
    PIN (Argon2id) and decrypts on-device.
    """
    wrapped_key: str          # base64
    wrap_iv: str              # base64
    wrap_auth_tag: str        # base64
    kdf_salt: str             # base64
    kdf_params: dict
    key_fingerprint: str
    attempt_token: str
    attempts_remaining: int


class EscrowConfirmRequest(BaseModel):
    """Client-reported recovery success — resets the guess counter (soft signal)."""
    attempt_token: str
    key_fingerprint: str


class DataAuditResponse(BaseModel):
    transcripts_count: int = 0
    knowledge_nodes_count: int = 0
    consent_signatures_count: int = 0
    sessions_count: int = 0
    encrypted_transcripts: int = 0
    plaintext_transcripts: int = 0
    encrypted_knowledge_nodes: int = 0
    plaintext_knowledge_nodes: int = 0


@router.get(
    "/me",
    response_model=UserMeResponse,
    summary="Get authenticated user profile with subscription state",
)
async def get_me(
    user_id: UUID = Depends(get_current_user_id),
) -> UserMeResponse:
    """
    Return the authenticated user's profile including subscription_state
    and plan_id from the users table.  Frontend calls this after purchase,
    token refresh, or session restore to sync real state.
    """
    supabase = get_supabase_admin()

    # users table uses supabase_user_id (not id) to match the auth UID
    try:
        row = await run_sync(
            lambda: supabase.table("users")
            .select("id, supabase_user_id, email, role, subscription_state, plan_id, cancel_at_period_end, subscription_expires_at")
            .eq("supabase_user_id", str(user_id))
            .limit(1)
            .execute()
        )
    except Exception as exc:
        # Log the real error — Sentry issue PYTHON-FASTAPI-1P was undiagnosable
        # because this bare except hid the underlying cause (transient DB blips).
        logger.error("[users/me] profile query failed for %s: %s", user_id, exc)
        raise HTTPException(status_code=500, detail="Database query failed")

    if not row.data:
        raise HTTPException(status_code=404, detail="User not found")

    user = row.data[0]
    internal_id = user["id"]

    # Check if user has any encrypted data — knowledge nodes OR transcripts (P1-A1-020)
    # Frontend uses this to decide: show passphrase restore modal vs generate fresh key
    has_encrypted = False
    try:
        kn_check = await run_sync(
            lambda: supabase.table("knowledge_nodes")
            .select("id", count="exact", head=True)
            .eq("user_id", internal_id)
            .not_.is_("encrypted_content", "null")
            .execute()
        )
        if (kn_check.count or 0) > 0:
            has_encrypted = True
        else:
            tx_check = await run_sync(
                lambda: supabase.table("transcripts")
                .select("id", count="exact", head=True)
                .eq("user_id", internal_id)
                .not_.is_("encrypted_text", "null")
                .execute()
            )
            has_encrypted = (tx_check.count or 0) > 0
    except Exception:
        logger.warning("[get_me] Failed to check encrypted data for user %s", internal_id)

    # Representative key fingerprint for client-side wrong-key detection (P0 key-recovery).
    # All of a user's records should share one fingerprint (same key); return the latest.
    key_fp: Optional[str] = None
    if has_encrypted:
        try:
            kn_fp = await run_sync(
                lambda: supabase.table("knowledge_nodes")
                .select("encryption_key_fingerprint")
                .eq("user_id", internal_id)
                .not_.is_("encryption_key_fingerprint", "null")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if kn_fp.data:
                key_fp = kn_fp.data[0].get("encryption_key_fingerprint")
            if not key_fp:
                tx_fp = await run_sync(
                    lambda: supabase.table("transcripts")
                    .select("encryption_key_fingerprint")
                    .eq("user_id", internal_id)
                    .not_.is_("encryption_key_fingerprint", "null")
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                )
                if tx_fp.data:
                    key_fp = tx_fp.data[0].get("encryption_key_fingerprint")
        except Exception:
            logger.warning("[get_me] Failed to fetch key fingerprint for user %s", internal_id)

    # Cheap existence check for PIN-wrapped key escrow (migration 049). Gates the
    # seamless PIN-recovery modal on the client. head=True returns count only.
    has_escrow = False
    try:
        esc_check = await run_sync(
            lambda: supabase.table("user_key_escrow")
            .select("user_id", count="exact", head=True)
            .eq("user_id", internal_id)
            .execute()
        )
        has_escrow = (esc_check.count or 0) > 0
    except Exception:
        logger.warning("[get_me] Failed to check key escrow for user %s", internal_id)

    return UserMeResponse(
        id=internal_id,
        email=user.get("email"),
        subscription_state=user.get("subscription_state", "free"),
        plan_id=user.get("plan_id", "free"),
        cancel_at_period_end=user.get("cancel_at_period_end", False),
        subscription_expires_at=user.get("subscription_expires_at"),
        role=user.get("role", "user") or "user",
        has_encrypted_data=has_encrypted,
        encryption_key_fingerprint=key_fp,
        has_key_escrow=has_escrow,
    )


# ---------------------------------------------------------------------------
# PIN-wrapped key escrow (migration 049) — helpers
# ---------------------------------------------------------------------------

async def _resolve_internal_id(supabase, auth_uid: UUID) -> str:
    """Resolve auth-uid → internal users.id exactly like get_me. 404 if absent."""
    row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(auth_uid))
        .limit(1)
        .execute()
    )
    if not row.data:
        raise HTTPException(status_code=404, detail="User not found")
    return row.data[0]["id"]


async def _representative_data_fingerprint(supabase, internal_id: str) -> Optional[str]:
    """Latest encryption_key_fingerprint across the user's encrypted records.

    Mirrors the get_me fingerprint logic (knowledge_nodes first, then transcripts).
    Returns None when the user has no encrypted data with a fingerprint yet.
    """
    key_fp: Optional[str] = None
    kn_fp = await run_sync(
        lambda: supabase.table("knowledge_nodes")
        .select("encryption_key_fingerprint")
        .eq("user_id", internal_id)
        .not_.is_("encryption_key_fingerprint", "null")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if kn_fp.data:
        key_fp = kn_fp.data[0].get("encryption_key_fingerprint")
    if not key_fp:
        tx_fp = await run_sync(
            lambda: supabase.table("transcripts")
            .select("encryption_key_fingerprint")
            .eq("user_id", internal_id)
            .not_.is_("encryption_key_fingerprint", "null")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if tx_fp.data:
            key_fp = tx_fp.data[0].get("encryption_key_fingerprint")
    return key_fp


def backoff_seconds(failed_attempts: int) -> int:
    """Exponential backoff for the escrow guess-limiter, capped at 24h."""
    return ESCROW_BACKOFF_TABLE.get(failed_attempts, ESCROW_BACKOFF_DEFAULT)


def _b64url(raw: bytes) -> str:
    """URL-safe base64 without padding."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def make_attempt_token(user_id: str, attempt_seq: int) -> str:
    """Mint an HMAC-SHA256 attempt token: base64url(payload).base64url(mac).

    Payload binds {user_id, attempt_seq, exp}. If KEY_ESCROW_ATTEMPT_SECRET is
    unset, returns "" — /confirm then rejects all tokens (fail-safe).
    """
    if not KEY_ESCROW_ATTEMPT_SECRET:
        return ""
    payload = {
        "user_id": str(user_id),
        "attempt_seq": int(attempt_seq),
        "exp": int(time.time()) + ESCROW_TOKEN_TTL_SECONDS,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    mac = hmac.new(
        KEY_ESCROW_ATTEMPT_SECRET.encode("utf-8"), payload_bytes, hashlib.sha256
    ).digest()
    return f"{_b64url(payload_bytes)}.{_b64url(mac)}"


def verify_attempt_token(token: str, user_id: str) -> bool:
    """Verify an attempt token's HMAC, owner, and expiry in constant time.

    Fail-safe: returns False whenever KEY_ESCROW_ATTEMPT_SECRET is unset, so the
    counter is never reset without a configured secret.
    """
    if not KEY_ESCROW_ATTEMPT_SECRET or not token or "." not in token:
        return False
    try:
        payload_part, mac_part = token.split(".", 1)
        payload_bytes = _b64url_decode(payload_part)
        provided_mac = _b64url_decode(mac_part)
    except Exception:
        return False
    expected_mac = hmac.new(
        KEY_ESCROW_ATTEMPT_SECRET.encode("utf-8"), payload_bytes, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(provided_mac, expected_mac):
        return False
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return False
    if str(payload.get("user_id")) != str(user_id):
        return False
    if int(payload.get("exp", 0)) < int(time.time()):
        return False
    return True


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# PUT /users/me/key-escrow — store/replace the PIN-wrapped key blob
# ---------------------------------------------------------------------------

@router.put(
    "/me/key-escrow",
    response_model=EscrowStatusResponse,
    summary="Store a PIN-wrapped copy of the user's data key (escrow upsert)",
)
async def put_key_escrow(
    body: EscrowPutRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> EscrowStatusResponse:
    """Upsert a PIN-wrapped (AES-256-GCM) copy of the user's 32-byte data key.

    The server stores OPAQUE CIPHERTEXT ONLY. It has no PIN and no KEK, so it
    cannot unwrap this blob; unwrapping requires the Argon2id output, which
    requires the PIN, which never leaves the device. SHA-256 of a 256-bit random
    key is non-reversible. This adds no persistent at-rest server key capability.
    """
    supabase = get_supabase_admin()
    internal_id = await _resolve_internal_id(supabase, user_id)

    # ---- Validation -------------------------------------------------------
    if not _FINGERPRINT_RE.match(body.key_fingerprint or ""):
        raise HTTPException(status_code=422, detail="key_fingerprint must be 64 lowercase hex chars")

    params = body.kdf_params or {}
    if params.get("alg") != "argon2id":
        raise HTTPException(status_code=422, detail="kdf_params.alg must be 'argon2id'")
    if not all(k in params for k in ("t", "m", "p")):
        raise HTTPException(status_code=422, detail="kdf_params must include t, m, p")

    if body.pin_length < 6:
        raise HTTPException(status_code=422, detail="pin_length must be >= 6")

    # Each base64 byte field must decode and be <= 256 raw bytes.
    field_hex: dict[str, str] = {}
    for field_name, b64_val in (
        ("wrapped_key", body.wrapped_key),
        ("wrap_iv", body.wrap_iv),
        ("wrap_auth_tag", body.wrap_auth_tag),
        ("kdf_salt", body.kdf_salt),
    ):
        try:
            raw = base64.b64decode(b64_val or "", validate=True)
        except Exception:
            raise HTTPException(status_code=422, detail=f"{field_name} is not valid base64")
        if len(raw) == 0 or len(raw) > ESCROW_MAX_FIELD_BYTES:
            raise HTTPException(
                status_code=422,
                detail=f"{field_name} must decode to 1..{ESCROW_MAX_FIELD_BYTES} bytes",
            )
        field_hex[field_name] = b64_to_bytea_hex(b64_val)

    # ---- Sanity gate (anti-lockout + honesty) -----------------------------
    # If the user already has encrypted data, the escrowed key MUST be able to
    # open it — reject escrowing a key whose fingerprint differs.
    data_fp = await _representative_data_fingerprint(supabase, internal_id)
    if data_fp is not None and body.key_fingerprint != data_fp:
        raise HTTPException(
            status_code=409,
            detail="Escrow key does not match your encrypted data.",
        )

    now_iso = _now_iso()
    record = {
        "user_id": internal_id,
        "escrow_version": body.escrow_version,
        "wrapped_key": field_hex["wrapped_key"],
        "wrap_iv": field_hex["wrap_iv"],
        "wrap_auth_tag": field_hex["wrap_auth_tag"],
        "kdf_salt": field_hex["kdf_salt"],
        "kdf_params": params,
        "key_fingerprint": body.key_fingerprint,
        "pin_length": body.pin_length,
        "failed_attempts": 0,
        "locked_until": None,
        "updated_at": now_iso,
    }

    try:
        await run_sync(
            lambda: supabase.table("user_key_escrow")
            .upsert(record, on_conflict="user_id")
            .execute()
        )
    except Exception as exc:
        logger.error("[key-escrow] upsert failed for user %s: %s", internal_id, exc)
        raise HTTPException(status_code=500, detail="Failed to store key escrow")

    return EscrowStatusResponse(
        exists=True,
        key_fingerprint=body.key_fingerprint,
        kdf_params=params,
        updated_at=now_iso,
    )


# ---------------------------------------------------------------------------
# GET /users/me/key-escrow — fetch blob for recovery (attempt-consuming)
# ---------------------------------------------------------------------------

@router.get(
    "/me/key-escrow",
    response_model=EscrowFetchResponse,
    summary="Fetch the PIN-wrapped key blob for recovery (consumes one attempt)",
)
async def get_key_escrow(
    user_id: UUID = Depends(get_current_user_id),
) -> EscrowFetchResponse:
    """Return the opaque PIN-wrapped blob plus an HMAC attempt token.

    This is the ONLY attempt-consuming operation: failed_attempts is incremented
    pessimistically BEFORE returning. The server cannot unwrap the blob; the
    client derives the KEK from the PIN (Argon2id) and decrypts on-device.
    """
    supabase = get_supabase_admin()
    internal_id = await _resolve_internal_id(supabase, user_id)

    row = await run_sync(
        lambda: supabase.table("user_key_escrow")
        .select("*")
        .eq("user_id", internal_id)
        .limit(1)
        .execute()
    )
    if not row.data:
        raise HTTPException(status_code=404, detail="no-escrow")

    blob = row.data[0]

    # Locked? Return 423 with retry_after without consuming an attempt.
    locked_until = blob.get("locked_until")
    if locked_until:
        try:
            lu = datetime.fromisoformat(str(locked_until).replace("Z", "+00:00"))
            if lu.tzinfo is None:
                lu = lu.replace(tzinfo=timezone.utc)
        except Exception:
            lu = None
        if lu and lu > datetime.now(timezone.utc):
            retry_after = max(1, int((lu - datetime.now(timezone.utc)).total_seconds()))
            raise HTTPException(
                status_code=423,
                detail={
                    "detail": "locked",
                    "retry_after_seconds": retry_after,
                    "failed_attempts": blob.get("failed_attempts", 0),
                },
            )

    # Pessimistic increment BEFORE returning the blob.
    new_failed = int(blob.get("failed_attempts", 0) or 0) + 1
    update_payload: dict[str, Any] = {"failed_attempts": new_failed, "updated_at": _now_iso()}

    # Crossing the lockout threshold: set locked_until and 423 this call (do NOT
    # also hand out the blob on the lockout-crossing call).
    if new_failed >= ESCROW_MAX_ATTEMPTS:
        retry_after = backoff_seconds(new_failed)
        lock_until = datetime.now(timezone.utc).timestamp() + retry_after
        update_payload["locked_until"] = datetime.fromtimestamp(
            lock_until, tz=timezone.utc
        ).isoformat()
        await run_sync(
            lambda: supabase.table("user_key_escrow")
            .update(update_payload)
            .eq("user_id", internal_id)
            .execute()
        )
        raise HTTPException(
            status_code=423,
            detail={
                "detail": "locked",
                "retry_after_seconds": retry_after,
                "failed_attempts": new_failed,
            },
        )

    await run_sync(
        lambda: supabase.table("user_key_escrow")
        .update(update_payload)
        .eq("user_id", internal_id)
        .execute()
    )

    attempt_token = make_attempt_token(internal_id, new_failed)

    return EscrowFetchResponse(
        wrapped_key=bytea_hex_to_b64(blob["wrapped_key"]),
        wrap_iv=bytea_hex_to_b64(blob["wrap_iv"]),
        wrap_auth_tag=bytea_hex_to_b64(blob["wrap_auth_tag"]),
        kdf_salt=bytea_hex_to_b64(blob["kdf_salt"]),
        kdf_params=blob.get("kdf_params") or {},
        key_fingerprint=blob["key_fingerprint"],
        attempt_token=attempt_token,
        attempts_remaining=max(0, ESCROW_MAX_ATTEMPTS - new_failed),
    )


# ---------------------------------------------------------------------------
# POST /users/me/key-escrow/confirm — reset counter on client-reported success
# ---------------------------------------------------------------------------

@router.post(
    "/me/key-escrow/confirm",
    summary="Reset the escrow guess-counter after a successful PIN recovery",
)
async def confirm_key_escrow(
    body: EscrowConfirmRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, bool]:
    """Reset failed_attempts/locked_until on client-reported recovery success.

    This is a SOFT signal. The real throttle is the per-GET increment that the
    client cannot avoid. Threat model: an attacker with a valid JWT can already
    read plaintext via Lexi, so escrow adds no new exposure to them — the limiter
    targets a party who has the password but not the PIN. If
    KEY_ESCROW_ATTEMPT_SECRET is unset, all tokens are rejected (fail-safe).
    """
    supabase = get_supabase_admin()
    internal_id = await _resolve_internal_id(supabase, user_id)

    if not verify_attempt_token(body.attempt_token, internal_id):
        raise HTTPException(status_code=400, detail="Invalid or expired attempt token")

    row = await run_sync(
        lambda: supabase.table("user_key_escrow")
        .select("key_fingerprint")
        .eq("user_id", internal_id)
        .limit(1)
        .execute()
    )
    if not row.data:
        raise HTTPException(status_code=404, detail="no-escrow")

    if body.key_fingerprint != row.data[0].get("key_fingerprint"):
        raise HTTPException(status_code=400, detail="Fingerprint does not match stored escrow")

    await run_sync(
        lambda: supabase.table("user_key_escrow")
        .update({"failed_attempts": 0, "locked_until": None, "updated_at": _now_iso()})
        .eq("user_id", internal_id)
        .execute()
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# DELETE /users/me/key-escrow — remove the PIN-wrapped blob ("Remove PIN")
# ---------------------------------------------------------------------------

@router.delete(
    "/me/key-escrow",
    status_code=204,
    summary="Remove the PIN-wrapped key escrow blob",
)
async def delete_key_escrow(
    user_id: UUID = Depends(get_current_user_id),
) -> Response:
    """Remove the escrow blob (explicit user 'Remove PIN'). Idempotent → 204."""
    supabase = get_supabase_admin()
    internal_id = await _resolve_internal_id(supabase, user_id)

    try:
        await run_sync(
            lambda: supabase.table("user_key_escrow")
            .delete()
            .eq("user_id", internal_id)
            .execute()
        )
    except Exception as exc:
        logger.warning("[key-escrow] delete failed for user %s: %s", internal_id, exc)

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# GET /users/me/data-audit — P1-A1-030 Privacy Audit
# ---------------------------------------------------------------------------

@router.get(
    "/me/data-audit",
    response_model=DataAuditResponse,
    summary="Privacy audit: row counts and encryption status",
)
async def get_data_audit(
    user_id: UUID = Depends(get_current_user_id),
) -> DataAuditResponse:
    """
    Returns row counts across user tables and encrypted vs plaintext breakdown.
    Free for all tiers — transparency is a brand value.
    """
    supabase = get_supabase_admin()

    row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(user_id))
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail="User not found")

    uid = row.data["id"]

    def _count(table: str, extra_filter=None) -> int:
        q = supabase.table(table).select("id", count="exact", head=True).eq("user_id", uid)
        if extra_filter:
            q = extra_filter(q)
        result = q.execute()
        return result.count if result.count is not None else 0

    def _gather():
        tx_total = _count("transcripts")
        tx_enc = _count("transcripts", lambda q: q.not_.is_("encrypted_text", "null"))
        kn_total = _count("knowledge_nodes")
        kn_enc = _count("knowledge_nodes", lambda q: q.not_.is_("encrypted_content", "null"))
        consent = _count("consent_signatures")
        sessions = _count("sessions")
        return tx_total, tx_enc, kn_total, kn_enc, consent, sessions

    tx_total, tx_enc, kn_total, kn_enc, consent, sessions = await run_sync(_gather)

    return DataAuditResponse(
        transcripts_count=tx_total,
        knowledge_nodes_count=kn_total,
        consent_signatures_count=consent,
        sessions_count=sessions,
        encrypted_transcripts=tx_enc,
        plaintext_transcripts=tx_total - tx_enc,
        encrypted_knowledge_nodes=kn_enc,
        plaintext_knowledge_nodes=kn_total - kn_enc,
    )


# ---------------------------------------------------------------------------
# GET /users/me/export — P1-A1-034 DSAR Data Export (GDPR Art. 15 + 20)
# ---------------------------------------------------------------------------

_TRANSCRIPT_COLS = (
    "id, session_id, raw_text, edited_text, word_count, created_at, updated_at, "
    "version, edit_history, audio_url, audio_duration_seconds, audio_file_size_bytes, "
    "language, enhanced_transcript, enhancement_status, enhanced_at, bookmarks, "
    "extraction_status, encrypted_text, encryption_iv, encryption_auth_tag, "
    "encrypted_enhanced_text, enhanced_iv, enhanced_auth_tag, is_encrypted, "
    "encryption_key_fingerprint"
)

_KNOWLEDGE_NODE_COLS = (
    "id, title, content, node_type, source_transcript_id, created_at, updated_at, "
    "encrypted_content, content_iv, content_auth_tag, encryption_iv, "
    "encryption_auth_tag, is_encrypted, encryption_key_fingerprint"
)

_CONSENT_COLS = (
    "id, action_type, subject_id, consent_payload, document_versions, "
    "created_at, revoked_at, language_code"
)

_SESSION_COLS = "id, transcript_id, status, started_at, closed_at, metadata"

_USER_COLS = (
    "id, email, full_name, created_at, updated_at, last_login_at, is_active, "
    "subscription_state, plan_id, cancel_at_period_end, subscription_expires_at, "
    "role, audio_storage_bytes, legal_consent_version, consent_timestamp"
)


def _sanitize_bytea(rows: list[dict]) -> list[dict]:
    """Convert PostgreSQL bytea hex strings (\\x...) to base64 for JSON transport."""
    for row in rows:
        for k, v in row.items():
            if isinstance(v, str) and v.startswith("\\x"):
                try:
                    row[k] = base64.b64encode(bytes.fromhex(v[2:])).decode()
                except (ValueError, TypeError):
                    pass
            elif isinstance(v, (bytes, memoryview)):
                row[k] = base64.b64encode(bytes(v)).decode()
    return rows


@router.get(
    "/me/export",
    summary="Export all personal data (GDPR Art. 15 + 20)",
)
async def export_my_data(
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """
    DSAR data-export: returns ALL rows belonging to the requesting user.
    Encrypted content is returned as ciphertext — the client decrypts on-device.
    Rate-limited to 1 request per 60 seconds per user.
    """
    uid_str = str(user_id)

    now = time.monotonic()
    last = _export_timestamps[uid_str]
    if now - last < EXPORT_RATE_LIMIT_SECONDS:
        wait = int(EXPORT_RATE_LIMIT_SECONDS - (now - last)) + 1
        raise HTTPException(
            status_code=429,
            detail={
                "detail": "Export rate limit",
                "retry_after_seconds": wait,
            },
        )
    _export_timestamps[uid_str] = now

    supabase = get_supabase_admin()

    row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", uid_str)
        .maybe_single()
        .execute()
    )
    if not row or not row.data:
        raise HTTPException(status_code=404, detail="User not found")

    internal_id = row.data["id"]

    def _fetch_table(table: str, cols: str, id_col: str = "user_id") -> list[dict]:
        result = (
            supabase.table(table)
            .select(cols)
            .eq(id_col, internal_id)
            .execute()
        )
        return result.data or []

    def _gather() -> dict[str, Any]:
        account = (
            supabase.table("users")
            .select(_USER_COLS)
            .eq("id", internal_id)
            .maybe_single()
            .execute()
        )
        return {
            "account": account.data if account and account.data else {},
            "transcripts": _sanitize_bytea(
                _fetch_table("transcripts", _TRANSCRIPT_COLS)
            ),
            "knowledge_nodes": _sanitize_bytea(
                _fetch_table("knowledge_nodes", _KNOWLEDGE_NODE_COLS)
            ),
            "consent_records": _fetch_table("consent_signatures", _CONSENT_COLS),
            "sessions": _fetch_table("sessions", _SESSION_COLS),
            "preferences": _fetch_table("user_preferences", "*"),
            "profile": _fetch_table("user_profiles", "*"),
            "subscriptions": _fetch_table(
                "subscriptions",
                "id, plan_name, status, current_period_start, current_period_end, "
                "cancel_at_period_end, created_at, updated_at",
            ),
        }

    data = await run_sync(_gather)

    return {
        "export_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user_id": internal_id,
        "data": data,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _soft_delete_table(supabase, table: str, user_id: UUID, column: str = "user_id") -> None:
    """
    Delete all rows in *table* where *column* == user_id.

    Swallows all exceptions so one failing table never blocks the rest.
    """
    try:
        supabase.table(table).delete().eq(column, str(user_id)).execute()
        logger.info(f"[delete_me] Cleared {table} for user {user_id}")
    except Exception as exc:
        logger.warning(f"[delete_me] Failed to clear {table} for user {user_id}: {exc}")


def _anonymize_consent_table(
    supabase,
    table: str,
    user_id: UUID,
    pii_columns: list[str],
) -> None:
    """
    Anonymize consent records for GDPR Article 7 compliance.

    Instead of deleting consent records, replaces user_id with a deterministic
    SHA-256 hash and NULLs all PII columns. The anonymized records prove consent
    was given without identifying who gave it.

    For consent_signatures, the consent_payload JSONB embeds the original
    plaintext user_id (plus subject_id/subject_hash) as required fields signed at
    ingest. NULLing only the columns would leave those embedded identifiers intact
    — a direct re-identification link back to the deleted person ("did user X use
    Voxara"). So we ALSO redact those identity keys inside consent_payload, keeping
    only the non-identifying proof-of-consent keys (version, action_type,
    document_versions, purpose, timestamp).

    Args:
        supabase: Supabase admin client.
        table: Table name ('consent_signatures' or 'legal_consent_log').
        user_id: Internal users.id being deleted.
        pii_columns: List of column names to set to NULL.
    """
    salt = os.environ.get("CONSENT_ANONYMIZATION_SALT", "")
    if not salt:
        logger.error(
            "[delete_me] CONSENT_ANONYMIZATION_SALT not set — "
            "falling back to hard-delete for %s (GDPR compliance degraded)",
            table,
        )
        _soft_delete_table(supabase, table, user_id)
        return

    try:
        user_hash = hashlib.sha256(f"{user_id}{salt}".encode()).hexdigest()

        update_payload: dict = {"anonymized_user_hash": user_hash, "user_id": None}
        for col in pii_columns:
            update_payload[col] = None

        # Redact identity keys embedded in consent_payload (JSONB) for
        # consent_signatures. The columns are NULLed below, but the payload still
        # carries the original plaintext user_id (+ subject_id/subject_hash) signed
        # at ingest. Strip those per-row FIRST — while rows are still matchable by
        # user_id — so "anonymized" is literally accurate. Only consent_signatures
        # has this column; legal_consent_log has none.
        if table == "consent_signatures":
            _redact_consent_payloads(supabase, user_id)

        supabase.table(table).update(update_payload).eq(
            "user_id", str(user_id)
        ).execute()

        logger.info(
            "[delete_me] Anonymized %s for user %s (hash=%s…)",
            table,
            user_id,
            user_hash[:12],
        )
    except Exception as exc:
        logger.warning(
            "[delete_me] Failed to anonymize %s for user %s: %s", table, user_id, exc
        )


# Identity-bearing keys embedded inside consent_signatures.consent_payload that
# would re-link an "anonymized" row back to the deleted person. Redacted on
# account deletion; the remaining keys (version, action_type, document_versions,
# purpose, timestamp) preserve proof-of-consent. Kept here so the set is
# auditable in one place.
_CONSENT_PAYLOAD_IDENTITY_KEYS = ("user_id", "subject_id", "subject_hash")


def _redact_consent_payloads(supabase, user_id: UUID) -> None:
    """
    Strip embedded identifiers from consent_signatures.consent_payload for a user.

    Each row's payload carries a per-row plaintext user_id (plus subject_id /
    subject_hash) signed at ingest. This replaces each identity key's value with
    None in-place — keeping the JSONB shape stable so the GET-consent handler
    (which reads only 'purpose') keeps working — while preserving the
    non-identifying proof-of-consent keys. Per-row because each payload's embedded
    value is unique. Best-effort: a single failed row is logged and skipped, never
    blocking the account delete.

    MUST run BEFORE the user_id column is NULLed — once it is, the rows can no
    longer be matched by user_id.

    Note: this does NOT break the Ed25519 consent chain — the signature was
    verified at ingest over the original canonical bytes + the `signature` column,
    and is never re-derived from this stored JSONB.
    """
    try:
        rows = (
            supabase.table("consent_signatures")
            .select("id, consent_payload")
            .eq("user_id", str(user_id))
            .execute()
        )
        data = rows.data if isinstance(getattr(rows, "data", None), list) else []
    except Exception as exc:
        logger.warning(
            "[delete_me] Failed to read consent_payload for user %s: %s", user_id, exc
        )
        return

    for row in data:
        payload = row.get("consent_payload")
        if not isinstance(payload, dict):
            continue
        if not any(k in payload for k in _CONSENT_PAYLOAD_IDENTITY_KEYS):
            continue
        redacted = {
            k: (None if k in _CONSENT_PAYLOAD_IDENTITY_KEYS else v)
            for k, v in payload.items()
        }
        try:
            supabase.table("consent_signatures").update(
                {"consent_payload": redacted}
            ).eq("id", row["id"]).execute()
        except Exception as exc:
            logger.warning(
                "[delete_me] Failed to redact consent_payload for row %s "
                "(user %s): %s",
                row.get("id"),
                user_id,
                exc,
            )


def _delete_auth_user(supabase, user_id: UUID) -> None:
    """Remove the Supabase auth account. Swallows 'not found' gracefully."""
    try:
        supabase.auth.admin.delete_user(str(user_id))
        logger.info(f"[delete_me] Removed auth account for user {user_id}")
    except Exception as exc:
        logger.warning(f"[delete_me] Auth account removal failed for user {user_id}: {exc}")


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.delete(
    "/me",
    status_code=204,
    summary="Hard-delete the requesting user's account and all data",
    description=(
        "Permanently removes all rows associated with the user across every table "
        "and deletes the Supabase auth account. "
        "Returns 204 No Content on success or if the user no longer exists (idempotent)."
    ),
)
async def delete_me(
    user_id: UUID = Depends(get_current_user_id),
) -> Response:
    """
    Hard-delete authenticated user and all their data.

    Returns 204 No Content (idempotent).
    """
    supabase = get_supabase_admin()
    auth_uid = user_id  # Supabase auth UUID from JWT

    # Resolve auth UUID → internal users.id (child tables store internal ID)
    row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(auth_uid))
        .maybe_single()
        .execute()
    )
    internal_id = UUID(row.data["id"]) if row and row.data else None

    if not internal_id:
        # No users row — still delete auth account and return 204
        await run_sync(lambda: _delete_auth_user(supabase, auth_uid))
        return Response(status_code=204)

    # Delete S3 audio files for the user (soft-fail: log but don't block account delete)
    try:
        s3 = S3Service()
        user_files = await run_sync(s3.list_user_files, str(internal_id))
        for key in user_files:
            try:
                s3.delete_file(key)
            except Exception:
                logger.warning(f"[delete_me] Failed to delete S3 file {key} for user {auth_uid}")
        if user_files:
            logger.info(f"[delete_me] Deleted {len(user_files)} S3 files for user {auth_uid}")
    except Exception as exc:
        logger.warning(f"[delete_me] S3 cleanup failed for user {auth_uid}: {exc}")

    # Delete child tables first (FK order) — run all deletes in a single thread
    # to avoid dispatching 11+ separate threads for sequential sync operations.
    # All child tables store users.id (internal_id), not the auth UUID.
    def _do_delete_all():
        _soft_delete_table(supabase, "user_preferences", internal_id)
        _soft_delete_table(supabase, "push_tokens", internal_id)

        # GDPR Article 7: anonymize consent records (preserve proof-of-consent)
        _anonymize_consent_table(
            supabase,
            "consent_signatures",
            internal_id,
            pii_columns=["subject_id"],
            # consent_payload identity keys (user_id/subject_id/subject_hash) are
            # redacted in-place by _redact_consent_payloads — the Ed25519 chain was
            # verified at ingest over the original canonical bytes + the signature
            # column, never re-derived from this JSONB, so redaction is safe.
        )
        _anonymize_consent_table(
            supabase,
            "legal_consent_log",
            internal_id,
            pii_columns=["ip_address", "user_agent", "device_fingerprint", "metadata"],
        )

        _soft_delete_table(supabase, "lexi_reports", internal_id)
        _soft_delete_table(supabase, "lexi_usage", internal_id)
        _soft_delete_table(supabase, "notification_log", internal_id)
        _soft_delete_table(supabase, "cost_events", internal_id)
        _soft_delete_table(supabase, "grievances", internal_id)
        _soft_delete_table(supabase, "credit_transactions", internal_id)
        _soft_delete_table(supabase, "usage_events", internal_id)
        _soft_delete_table(supabase, "user_feedback", internal_id)
        _soft_delete_table(supabase, "knowledge_nodes", internal_id)
        _soft_delete_table(supabase, "transcripts", internal_id)
        _soft_delete_table(supabase, "sessions", internal_id)
        _soft_delete_table(supabase, "subscriptions", internal_id)
        _soft_delete_table(supabase, "user_profiles", internal_id, column="user_id")
        # Context layer v0.1 (S4): this purge uses a NAMED table list (NOT FK
        # cascade), so the context_* tables must be listed explicitly or account
        # deletion would leave them behind. FK-safe order: edges → nodes → messages
        # (context_edges FK→context_nodes ON DELETE CASCADE; provenance[] holds
        # message ids, not an FK). All three FK→users.id with CASCADE as a backstop.
        _soft_delete_table(supabase, "context_edges", internal_id)
        _soft_delete_table(supabase, "context_nodes", internal_id)
        _soft_delete_table(supabase, "context_messages", internal_id)
        # A/B cohort assignments + mailing-list opt-in — per-user rows, also on the
        # named list (FK CASCADE is only the backstop, not the user-initiated path).
        _soft_delete_table(supabase, "experiment_assignments", internal_id)
        _soft_delete_table(supabase, "mailing_list_subscribers", internal_id)
        # PIN-wrapped key escrow (migration 049). FK ON DELETE CASCADE already
        # removes this when the users row goes, but delete explicitly for symmetry
        # (escrow holds no PII/consent → hard delete, like knowledge_nodes/transcripts).
        _soft_delete_table(supabase, "user_key_escrow", internal_id)
        _soft_delete_table(supabase, "users", internal_id, column="id")
        _delete_auth_user(supabase, auth_uid)

    await run_sync(_do_delete_all)

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# POST /users/me/reset-encrypted-content — purge dead ciphertext after a key reset
# ---------------------------------------------------------------------------


@router.post(
    "/me/reset-encrypted-content",
    status_code=204,
    summary="Purge the caller's now-unreadable encrypted content after a key reset",
    description=(
        "Hard-deletes the authenticated user's encrypted knowledge_nodes, transcripts, "
        "and sessions (plus their S3 audio) — the dead ciphertext left after a "
        "'start fresh' key reset, which the user can no longer decrypt. KEEPS the "
        "account, consent, subscription, and preferences. This lets a freshly "
        "generated key be escrowed without the key-fingerprint sanity gate (see "
        "put_key_escrow) tripping on stale old-key rows. Idempotent: returns 204 "
        "even when there is nothing to purge or the user no longer exists."
    ),
)
async def reset_encrypted_content(
    user_id: UUID = Depends(get_current_user_id),
) -> Response:
    """Reset the caller's encrypted content (account preserved). 204 on success."""
    supabase = get_supabase_admin()
    auth_uid = user_id

    row = await run_sync(
        lambda: supabase.table("users")
        .select("id")
        .eq("supabase_user_id", str(auth_uid))
        .maybe_single()
        .execute()
    )
    internal_id = UUID(row.data["id"]) if row and row.data else None
    if not internal_id:
        return Response(status_code=204)

    # Best-effort S3 audio cleanup (orphaned once transcripts go). Soft-fail.
    try:
        s3 = S3Service()
        user_files = await run_sync(s3.list_user_files, str(internal_id))
        for key in user_files:
            try:
                s3.delete_file(key)
            except Exception:
                logger.warning(f"[reset_content] Failed to delete S3 file {key}")
    except Exception as exc:
        logger.warning(f"[reset_content] S3 cleanup failed for user {auth_uid}: {exc}")

    # Purge only the encrypted CONTENT tables (account/consent/subscription stay).
    # knowledge_nodes + transcripts carry the old-key fingerprint that otherwise
    # blocks re-escrow of the new key; sessions are their now-orphaned parents.
    def _purge_content():
        _soft_delete_table(supabase, "knowledge_nodes", internal_id)
        _soft_delete_table(supabase, "transcripts", internal_id)
        _soft_delete_table(supabase, "sessions", internal_id)

    await run_sync(_purge_content)
    logger.info(
        "[reset_content] Purged encrypted content for user %s (account preserved)",
        internal_id,
    )
    return Response(status_code=204)
