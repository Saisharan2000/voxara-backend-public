# Cryptographic Consent System

Path B Stage 3 foundation for opt-in cloud upload features.

## What Consent Proves

When a user opts into uploading audio to the cloud (Enhance, non-English STT, Lexi voice), the system captures a **signed consent record** that proves:

1. **Who** consented (user_id embedded in payload)
2. **What** they consented to (action_type + subject_id + subject_hash)
3. **When** they consented (timestamp, verified within 1-hour window)
4. **Which documents** were in effect (document_versions at time of consent)
5. **Authenticity** (Ed25519 signature verifiable with user's public key)

## What Consent Does NOT Prove

- The user read the documents (only that they were presented with the version)
- The consent was given freely (legal matter, not cryptographic)
- The user's device was not compromised at time of signing

## Algorithm: Ed25519

Chosen over RSA and ECDSA for:
- **Smaller signatures**: 64 bytes vs RSA's 256+ bytes
- **Faster verification**: ~5x faster than ECDSA P-256
- **Deterministic signatures**: Same input always produces same output (no nonce reuse risk)
- **Modern standard**: RFC 8032, FIPS 186-5

### Libraries
- **Frontend**: `@noble/ed25519` v3 (Cure53-audited, MIT, 5KB, pure JS)
- **Backend**: Python `cryptography` (standard library, OpenSSL-backed)

## Storage

### Private Key (Client)
- Stored in iOS Keychain via `expo-secure-store`
- Encrypted at rest by iOS, protected by device passcode/biometrics
- Signing operations occur in JavaScript context (not Secure Enclave)
- Sufficient for Voxara's threat model: key never leaves device
- **v1.2+ consideration**: True hardware-backed signing via native module if regulated user segment emerges

### Public Key (Backend)
- Stored as `consent_public_key` BYTEA on `users` table
- One active key per user (v1.0)
- Uploaded automatically on first authenticated app launch

### Consent Records (Backend)
- Stored in `consent_signatures` table
- Includes denormalized public_key for historical verification
- Cascade-deleted when user deletes account (full data sovereignty)

## Key Lifecycle

### Generation
- Keypair generated on first authenticated app launch
- `ed.utils.randomSecretKey()` uses `crypto.getRandomValues()` (Hermes built-in)

### Persistence
- iOS Keychain survives app updates and reinstalls (if iCloud Keychain enabled)
- Android Keystore survives app updates but NOT uninstall

### Recovery (Keypair Lost)
- Detected when Keychain returns null for private key
- New keypair generated automatically
- New public key uploaded to backend (overwrites old)
- Old consents remain on file but are unverifiable from client side
- Backend retains the consent records (signed with the old key, which is denormalized in each record)
- Acceptable for v1.0: keypair loss is rare (factory reset without iCloud)

## Key Rotation

Out of scope for v1.0. If needed in v1.1+:
- Backend stores array of public keys with activation dates
- Verification checks signature against the key active at consent timestamp
- Rotation triggered by user action or app update

## Revocation

- **v1.0**: Account-level only (delete account = delete all consents)
- **v1.1+**: Per-consent revocation via `revoked_at` column (already in schema)

## Document Versioning

- Versions defined in `frontend_v2/src/constants/document_versions.ts`
- Currently: `privacy_policy: v1.0`, `faq: v1.0`, `terms_of_service: v1.0`
- Increment manually when documents change
- Version at time of consent is embedded in signed payload

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/consent/upload_public_key` | Store user's Ed25519 public key |
| POST | `/consent/sign_action` | Verify and store signed consent |
| GET | `/consent/history` | List user's consent records (paginated) |

## Signed Payload Structure

```json
{
  "version": 1,
  "user_id": "<UUID>",
  "action_type": "upload_audio_enhance",
  "subject_id": "<UUID>",
  "subject_hash": "sha256:<hex>",
  "timestamp": "2026-05-01T12:00:00.000Z",
  "document_versions": {
    "privacy_policy": "v1.0",
    "faq": "v1.0",
    "terms_of_service": "v1.0"
  },
  "purpose": "Enhance audio quality for recording <id>"
}
```

Payload is serialized as canonical JSON (sorted keys, compact separators) before signing.

## Replay Attack Defense

Backend rejects consent payloads with timestamps more than 1 hour in the past or future.

## Database Schema

```sql
-- Column on users table
consent_public_key BYTEA NULL

-- Consent signatures table
consent_signatures (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL,
  action_type TEXT NOT NULL,
  subject_id UUID NOT NULL,
  subject_hash TEXT NOT NULL,
  consent_payload JSONB NOT NULL,
  signature BYTEA NOT NULL,
  public_key BYTEA NOT NULL,  -- denormalized for historical verification
  document_versions JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  revoked_at TIMESTAMPTZ NULL  -- v1.1+ per-consent revocation
)
```
