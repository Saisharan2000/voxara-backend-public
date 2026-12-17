-- Migration 028: Storage limits (Track 8 Addendum)
--
-- Adds audio_storage_bytes tracking column to users so that the backend
-- can enforce per-plan audio storage quotas without querying S3.
-- Adds audio_file_size_bytes to transcripts so delete path can decrement
-- user storage counters accurately.
--

-- Per-user cumulative audio storage counter (updated on upload / delete)
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS audio_storage_bytes BIGINT NOT NULL DEFAULT 0;

-- Per-transcript file size (populated at transcript creation time when
-- the client provides file_size_bytes in the request body)
ALTER TABLE transcripts
    ADD COLUMN IF NOT EXISTS audio_file_size_bytes BIGINT;

-- Index to support any future storage-reporting queries
CREATE INDEX IF NOT EXISTS idx_users_audio_storage
    ON users (audio_storage_bytes)
    WHERE audio_storage_bytes > 0;
