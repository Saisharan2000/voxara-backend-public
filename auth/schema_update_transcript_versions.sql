-- =============================================================================
-- Schema Update: Add transcript_versions table
-- Execute this in Supabase SQL Editor
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Add transcript_versions table (Immutable History)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS transcript_versions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  transcript_id UUID NOT NULL REFERENCES transcripts(transcript_id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  version INT NOT NULL,
  content JSONB NOT NULL,
  created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
  UNIQUE (transcript_id, version)
);

-- Indexes for version queries
CREATE INDEX IF NOT EXISTS idx_transcript_versions_transcript ON transcript_versions(transcript_id);
CREATE INDEX IF NOT EXISTS idx_transcript_versions_user ON transcript_versions(user_id);
CREATE INDEX IF NOT EXISTS idx_transcript_versions_created ON transcript_versions(created_at DESC);

-- -----------------------------------------------------------------------------
-- Enable RLS and add policies
-- -----------------------------------------------------------------------------

ALTER TABLE transcript_versions ENABLE ROW LEVEL SECURITY;

-- Read own versions
CREATE POLICY "Users can read own transcript versions"
  ON transcript_versions FOR SELECT
  USING (auth.uid() = user_id);

-- Insert new versions (immutable - no UPDATE/DELETE)
CREATE POLICY "Users can insert own transcript versions"
  ON transcript_versions FOR INSERT
  WITH CHECK (auth.uid() = user_id);

-- =============================================================================
-- Verification Query (run after execution to confirm)
-- =============================================================================

-- SELECT 
--   tablename, 
--   policyname 
-- FROM pg_policies 
-- WHERE tablename = 'transcript_versions';
