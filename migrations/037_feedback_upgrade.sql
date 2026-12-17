-- Migration 037: Upgrade user_feedback table
--
-- Adds subject line, device_info (JSONB), severity, and screenshots fields.
-- Subject is nullable for backwards compatibility with existing rows.
-- device_info stores auto-captured client context (OS, device model, screen, etc.)
-- screenshots stores up to 2 base64 data URIs as a JSONB array.

ALTER TABLE user_feedback
    ADD COLUMN IF NOT EXISTS subject     TEXT CHECK (subject IS NULL OR char_length(subject) BETWEEN 1 AND 200),
    ADD COLUMN IF NOT EXISTS severity    TEXT CHECK (severity IS NULL OR severity IN ('low', 'medium', 'high', 'critical')),
    ADD COLUMN IF NOT EXISTS device_info JSONB,
    ADD COLUMN IF NOT EXISTS screenshots JSONB;

-- Increase message limit from 1000 to 2000 chars for detailed bug reports
ALTER TABLE user_feedback DROP CONSTRAINT IF EXISTS user_feedback_message_check;
ALTER TABLE user_feedback ADD CONSTRAINT user_feedback_message_check
    CHECK (char_length(message) BETWEEN 1 AND 2000);
