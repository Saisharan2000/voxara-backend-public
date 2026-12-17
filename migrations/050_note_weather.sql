-- 050: weather-per-note (additive, prod-safe).
--
-- The device weather is captured at RECORD time and stored on the transcript,
-- then copied onto each knowledge_node at extraction so Notes / Note-detail can
-- show "the scene the note was recorded under". Honest: only notes recorded
-- after this ships carry weather; older notes stay null and degrade to their
-- real time-of-day scene (no invented weather). Values: clear | rain | cloud | snow.
--
-- Additive only (ADD COLUMN IF NOT EXISTS) on existing tables — keeps current
-- GRANTs/RLS (the explicit-grant rule applies to NEW tables only). Idempotent.

ALTER TABLE public.transcripts      ADD COLUMN IF NOT EXISTS weather TEXT;
ALTER TABLE public.knowledge_nodes  ADD COLUMN IF NOT EXISTS weather TEXT;
