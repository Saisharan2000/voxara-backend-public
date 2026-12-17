-- Migration 043: User Preferences table for cross-device streak sync (Premium)
-- Part of v1.0 Daily Prompts + Streak Tracking feature.

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id           UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    current_streak    INTEGER NOT NULL DEFAULT 0,
    longest_streak    INTEGER NOT NULL DEFAULT 0,
    last_recording_date TEXT,          -- YYYY-MM-DD in user's local timezone
    daily_prompts_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    reminder_hour     INTEGER NOT NULL DEFAULT 8,
    reminder_minute   INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- RLS: users can only read/write their own preferences
ALTER TABLE user_preferences ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can read own preferences"
    ON user_preferences FOR SELECT
    USING (user_id = auth.uid());

CREATE POLICY "Users can insert own preferences"
    ON user_preferences FOR INSERT
    WITH CHECK (user_id = auth.uid());

CREATE POLICY "Users can update own preferences"
    ON user_preferences FOR UPDATE
    USING (user_id = auth.uid());
