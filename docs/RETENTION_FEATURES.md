# Retention Features — v1.0

## Daily Prompts

### Content Selection
- 40 thoughtful prompts bundled in `frontend_v2/src/constants/daily_prompts.ts`
- Categories: reflection, creativity, gratitude, work, planning, observation, memory
- Random selection per day, avoiding 7-day duplicates (tracked via AsyncStorage)
- English only for v1.0; multilingual deferred to v1.1

### Permission Flow
- Notification permission requested after user's 3rd recording (not on first launch)
- Bottom sheet with value proposition: "Daily reminders to capture your thoughts"
- On decline: not asked again for 7 days
- On accept: iOS permission requested, daily notification scheduled

### Notification Timing
- Device-local notifications via `expo-notifications` (iOS UNUserNotificationCenter)
- No server-pushed APNs — all scheduling happens on-device
- Default: 8:00 AM local time, user-configurable in Settings
- Available times in Settings: 07:00, 08:00, 09:00, 12:00, 18:00, 20:00
- Reschedules with fresh prompt after each recording save

### Notification Tap
- Opens app to recording screen (`VoiceRecord`)
- Prompt text displayed as hint above the status bar
- Hint clears when user starts a new recording

## Streak Tracking

### Rules
- Calendar day in user's local timezone (YYYY-MM-DD)
- Recording must be >= 10 seconds to count toward streak
- Strict mode: missing one day resets streak to 0
- No streak freeze in v1.0
- Multiple recordings on same day count as one day

### Display
- Prominent badge in recording screen header: fire emoji + "N day streak"
- When streak = 0: shows "Start your streak"
- Tappable: opens detail modal with calendar grid

### Streak Detail Modal
- Current streak (large, amber color)
- Longest streak (smaller, secondary color)
- 30-day calendar grid: recorded days highlighted in amber, today outlined in cyan
- Encouragement text: "Great start!" (1-2d), "Building a habit" (3-6d), "Consistency unlocked" (7-29d), "Voice-first lifestyle" (30+d)
- Share button: creates text share with streak count

### Milestones
- Celebration alert at: 7, 14, 30, 100, 365 days
- Alert with milestone-specific message

### Edge Cases
- Timezone changes: uses local device time at moment of recording
- Clock changes: DST handled with 1-hour buffer in consecutive-day check
- Deleted recordings: streak is calculated from save events, not current DB state

## Cross-Device Sync (Premium)

### Data Flow
- Free tier: streak stored in AsyncStorage (device-local only)
- Premium tier: synced to `user_preferences` Supabase table via REST API
- `GET /users/preferences` — fetch remote streak
- `PATCH /users/preferences` — upsert streak data
- 403 returned for free-tier users

### Merge Strategy
- On import: take highest `longest_streak`, most recent `last_recording_date`
- Prevents streak regression from stale device data

## Privacy

- Notifications are device-local (no server involvement in scheduling)
- Streak data is on-device by default (AsyncStorage)
- Cross-device sync is opt-in Premium feature only
- No server-side analysis of recording content for prompt selection
- No cross-user data aggregation

## Files

| File | Purpose |
|------|---------|
| `frontend_v2/src/constants/daily_prompts.ts` | 40 bundled prompts |
| `frontend_v2/src/services/notifications/DailyPromptNotificationService.ts` | Local notification scheduling |
| `frontend_v2/src/services/streak/StreakService.ts` | Streak calculation + persistence |
| `frontend_v2/src/components/StreakBadge.tsx` | Recording screen header badge |
| `frontend_v2/src/components/StreakDetailModal.tsx` | 30-day calendar detail modal |
| `frontend_v2/src/components/DailyPromptPermissionSheet.tsx` | Permission request sheet |
| `backend_v2/api/routers/preferences.py` | GET/PATCH /users/preferences |
| `backend_v2/migrations/043_user_preferences.sql` | Supabase table for streak sync |
