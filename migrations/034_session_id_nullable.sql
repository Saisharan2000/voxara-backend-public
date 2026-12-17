-- Migration 034: Make transcripts.session_id nullable
--
-- Track 33 on-device Whisper flow doesn't create a session before recording.
-- The transcript is created directly via POST /transcripts without session_id.
-- Deepgram rollback still works — session_id column preserved, just nullable.

ALTER TABLE transcripts ALTER COLUMN session_id DROP NOT NULL;
