-- Migration 046: Consent Record Anonymization Support
-- GDPR Article 7 compliance: retain proof of consent after account deletion.
--
-- On account deletion, PII is stripped and user_id is replaced with a
-- deterministic SHA-256 hash. The anonymized record proves consent was given
-- without identifying who gave it.
--
-- Changes:
--   consent_signatures:  ADD anonymized_user_hash VARCHAR(64) NULL
--   legal_consent_log:   ADD anonymized_user_hash VARCHAR(64) NULL
--                        ALTER user_id to allow NULL
--                        DROP existing FK (ON DELETE CASCADE)
--                        Re-add FK with ON DELETE SET NULL

-- ============================================================
-- PART 1: consent_signatures
-- ============================================================
-- No FK constraint exists on consent_signatures.user_id (confirmed by schema audit).
-- Only need to add the hash column.

ALTER TABLE consent_signatures
  ADD COLUMN IF NOT EXISTS anonymized_user_hash VARCHAR(64);

COMMENT ON COLUMN consent_signatures.anonymized_user_hash
  IS 'SHA-256(user_id + system salt). Set on account deletion; user_id is NULLed. Enables audit without PII.';

-- ============================================================
-- PART 2: legal_consent_log
-- ============================================================

-- 2a. Add hash column
ALTER TABLE legal_consent_log
  ADD COLUMN IF NOT EXISTS anonymized_user_hash VARCHAR(64);

COMMENT ON COLUMN legal_consent_log.anonymized_user_hash
  IS 'SHA-256(user_id + system salt). Set on account deletion; user_id is NULLed. Enables audit without PII.';

-- 2b. Allow user_id to be NULL (needed for anonymized rows)
ALTER TABLE legal_consent_log
  ALTER COLUMN user_id DROP NOT NULL;

-- 2c. Drop the existing CASCADE FK
ALTER TABLE legal_consent_log
  DROP CONSTRAINT IF EXISTS legal_consent_log_user_id_fkey;

-- 2d. Re-add FK with ON DELETE SET NULL (anonymized rows survive user deletion)
ALTER TABLE legal_consent_log
  ADD CONSTRAINT legal_consent_log_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL;

-- ============================================================
-- PART 3: consent_signatures — allow user_id NULL
-- ============================================================
-- consent_signatures.user_id is currently NOT NULL. Must allow NULL
-- so anonymization can clear it.

ALTER TABLE consent_signatures
  ALTER COLUMN user_id DROP NOT NULL;

-- ============================================================
-- PART 4: Indexes for audit queries on anonymized records
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_consent_signatures_anon_hash
  ON consent_signatures(anonymized_user_hash)
  WHERE anonymized_user_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_legal_consent_log_anon_hash
  ON legal_consent_log(anonymized_user_hash)
  WHERE anonymized_user_hash IS NOT NULL;

-- ============================================================
-- VERIFICATION
-- ============================================================

DO $$
DECLARE
  cs_has_col BOOLEAN;
  lcl_has_col BOOLEAN;
  lcl_nullable BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'consent_signatures' AND column_name = 'anonymized_user_hash'
  ) INTO cs_has_col;

  SELECT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'legal_consent_log' AND column_name = 'anonymized_user_hash'
  ) INTO lcl_has_col;

  SELECT is_nullable = 'YES' FROM information_schema.columns
  WHERE table_name = 'legal_consent_log' AND column_name = 'user_id'
  INTO lcl_nullable;

  RAISE NOTICE 'Migration 046 complete: consent_signatures.anonymized_user_hash=%, legal_consent_log.anonymized_user_hash=%, legal_consent_log.user_id nullable=%',
    cs_has_col, lcl_has_col, lcl_nullable;
END$$;
