-- 057: Context Layer v0.1 — privacy slices S1 (encrypt content at rest) + S2
-- (minimize / reference) + the temporal modality column (created here so S3
-- migrates the schema once). ADDITIVE ONLY — no DROP of data columns.
--
-- Spec: directives/founding_context/context_layer_v01_design.md (PART A + B.2).
-- Builds on 053_context_graph.sql (context_messages / context_nodes / context_edges).
--
-- WHAT THIS DOES (and explicitly does NOT do):
--   S1 (encrypt-at-rest): add `*_enc TEXT` columns for every content-bearing field.
--       The encrypted form is a single self-contained Fernet token per field (Fernet
--       bundles IV+ciphertext+HMAC into one urlsafe-base64 string) → ONE TEXT column
--       per field, no separate iv/tag columns. The crypto seam is
--       backend_v2/core/context_crypto.py, keyed by env CONTEXT_LAYER_ENC_KEY.
--   S1 (queryable entity): add `entity_hash TEXT` (keyed HMAC of the normalized
--       entity) + an index → fast EXACT-match thread lookup WITHOUT storing plaintext.
--   S2 (minimize / reference): add `knowledge_node_id UUID` FK → knowledge_nodes(id)
--       ON DELETE SET NULL on context_nodes AND context_messages → a note-backed turn
--       references the client-encrypted note instead of re-storing its content.
--   S3 prep (temporal): add `modality TEXT` (planned/ongoing/done) on context_nodes
--       with a NULL-or-enum CHECK (populated by S3; created now so we migrate once).
--
--   The existing PLAINTEXT content columns (context_messages.text;
--   context_nodes.label/value/topic_label/entity) are KEPT, NOT dropped — they are
--   deprecated (the engine stops writing them and writes the *_enc columns instead).
--   They are emptied + ignored, dropped in a LATER migration per the CLAUDE.md
--   DROP-COLUMN rule (mark deprecated now, remove next migration).
--
--   The OLD plaintext entity index (idx_context_nodes_user_entity, 053:120) is LEFT
--   in place for now (additive policy) — the new lookup path uses entity_hash.
--
-- ENVIRONMENT NOTE:
--   DEV  (wlreivmyiytittqbaius): APPLIED via this migration (Supabase MCP).
--   PROD (eqfrzlxwhqiayawvamdy): NOT applied here — additive/allowed (ADD COLUMN /
--     ADD INDEX only), but PROD apply is a SEPARATE, FOUNDER-GATED step.
--
-- IDEMPOTENT: ADD COLUMN IF NOT EXISTS / CREATE INDEX IF NOT EXISTS. The CHECK is
--   added guardedly (skipped if it already exists) so re-running is safe. PROD apply
--   via the MCP strips DROP-style statements; this migration recreates nothing it
--   needs to drop, so it is PROD-apply-safe as-is.
-- ============================================================================

-- ============================================================================
-- 1. context_messages — encrypted text + note reference (S1 + S2)
-- ============================================================================
-- Encrypted transcript / Lexi-turn text (Fernet token). For note-backed turns the
-- engine sets knowledge_node_id and stores NO text at all (neither plaintext nor enc).
ALTER TABLE public.context_messages
    ADD COLUMN IF NOT EXISTS text_enc TEXT;

-- S2 reference: point a note-sourced turn at the client-encrypted knowledge note.
ALTER TABLE public.context_messages
    ADD COLUMN IF NOT EXISTS knowledge_node_id UUID
        REFERENCES public.knowledge_nodes(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_context_messages_knowledge_node
    ON public.context_messages(knowledge_node_id);

-- Deprecate the plaintext column: stop requiring it (engine writes text_enc now).
-- (Cannot DROP per CLAUDE.md — make it nullable so inserts that omit it succeed.)
ALTER TABLE public.context_messages
    ALTER COLUMN text DROP NOT NULL;

COMMENT ON COLUMN public.context_messages.text IS
'DEPRECATED (v0.1): plaintext transcript — superseded by text_enc (Fernet) or knowledge_node_id reference. No longer written by the engine; drop in a later migration.';
COMMENT ON COLUMN public.context_messages.text_enc IS
'Context layer v0.1: encrypted message text (Fernet token, server-readable key in env CONTEXT_LAYER_ENC_KEY). Null for note-backed turns (use knowledge_node_id).';
COMMENT ON COLUMN public.context_messages.knowledge_node_id IS
'Context layer v0.1 (S2): reference to the client-encrypted source note; recall resolves the note by id (no second plaintext copy). ON DELETE SET NULL.';

-- ============================================================================
-- 2. context_nodes — encrypted content + entity_hash + note ref + modality
-- ============================================================================
-- S1: per-field encrypted content (Fernet tokens). Plaintext cols kept/deprecated.
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS label_enc TEXT;
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS value_enc TEXT;
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS topic_label_enc TEXT;
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS entity_enc TEXT;
-- The server-derived follow-up gap, persisted (encrypted) so a follow-up survives
-- across sessions. (Today computed transiently; v0.1 may persist it — see design A.1.)
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS open_gap_enc TEXT;

-- S1: queryable EXACT-match without plaintext — keyed HMAC of the normalized entity.
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS entity_hash TEXT;
CREATE INDEX IF NOT EXISTS idx_context_nodes_user_entity_hash
    ON public.context_nodes(user_id, entity_hash);

-- S2 reference: point a note-backed node at the client-encrypted knowledge note.
ALTER TABLE public.context_nodes
    ADD COLUMN IF NOT EXISTS knowledge_node_id UUID
        REFERENCES public.knowledge_nodes(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_context_nodes_knowledge_node
    ON public.context_nodes(knowledge_node_id);

-- S3 prep: temporal modality (planned/ongoing/done). Nullable (unknown). Populated
-- by S3; created now so the schema migrates once. Enumerated metadata, not content.
ALTER TABLE public.context_nodes ADD COLUMN IF NOT EXISTS modality TEXT;

-- NULL-or-enum CHECK, added guardedly so re-running this migration is safe.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'context_nodes_modality_valid'
          AND conrelid = 'public.context_nodes'::regclass
    ) THEN
        ALTER TABLE public.context_nodes
            ADD CONSTRAINT context_nodes_modality_valid
            CHECK (modality IS NULL OR modality IN ('planned', 'ongoing', 'done'));
    END IF;
END$$;

-- Comments / deprecation markers for the plaintext content columns.
COMMENT ON COLUMN public.context_nodes.label IS
'DEPRECATED (v0.1): plaintext — superseded by label_enc (Fernet). No longer written; drop later.';
COMMENT ON COLUMN public.context_nodes.value IS
'DEPRECATED (v0.1): plaintext — superseded by value_enc (Fernet). No longer written; drop later.';
COMMENT ON COLUMN public.context_nodes.topic_label IS
'DEPRECATED (v0.1): plaintext — superseded by topic_label_enc (Fernet). No longer written; drop later.';
COMMENT ON COLUMN public.context_nodes.entity IS
'DEPRECATED (v0.1): plaintext — superseded by entity_enc (content) + entity_hash (lookup). No longer written; drop later.';
COMMENT ON COLUMN public.context_nodes.entity_hash IS
'Context layer v0.1 (S1): keyed HMAC-SHA256 of the normalized entity (key derived from CONTEXT_LAYER_ENC_KEY). Queryable EXACT-match lookup without storing plaintext entity.';
COMMENT ON COLUMN public.context_nodes.knowledge_node_id IS
'Context layer v0.1 (S2): reference to the client-encrypted source note. ON DELETE SET NULL.';
COMMENT ON COLUMN public.context_nodes.modality IS
'Context layer v0.1 (S3 prep): event modality — planned / ongoing / done (NULL = unknown). Populated by the temporal normalizer (S3).';

-- ============================================================================
-- VERIFICATION
-- ============================================================================
DO $$
DECLARE
    col_count INT;
BEGIN
    SELECT count(*) INTO col_count
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND (
        (table_name = 'context_messages' AND column_name IN ('text_enc', 'knowledge_node_id'))
        OR (table_name = 'context_nodes' AND column_name IN
            ('label_enc', 'value_enc', 'topic_label_enc', 'entity_enc', 'open_gap_enc',
             'entity_hash', 'knowledge_node_id', 'modality'))
      );
    IF col_count = 10 THEN
        RAISE NOTICE 'Migration 057 complete: all 10 v0.1 columns present (2 on context_messages, 8 on context_nodes)';
    ELSE
        RAISE WARNING 'Migration 057: expected 10 new columns, found %', col_count;
    END IF;
END$$;
