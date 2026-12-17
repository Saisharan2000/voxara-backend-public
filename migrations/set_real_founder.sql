-- Track 10: Set Real Auth User as Founder
-- Run this in Supabase SQL Editor to create user record for founder@example.com

-- Insert user from auth.users with founder role
-- Note: 'id' is auto-generated, 'supabase_user_id' is the FK to auth.users
INSERT INTO public.users (supabase_user_id, email, role, created_at)
SELECT 
    id,  -- auth.users.id goes into supabase_user_id column
    email, 
    'founder',
    created_at
FROM auth.users 
WHERE email = 'founder@example.com'
ON CONFLICT (supabase_user_id) DO UPDATE 
SET role = 'founder';

-- Verify the founder was created
SELECT id, supabase_user_id, email, role, created_at
FROM public.users 
WHERE email = 'founder@example.com';

-- Expected output: 
-- id: (auto-generated UUID)
-- supabase_user_id: 00000000-0000-0000-0000-000000000000
-- email: founder@example.com
-- role: founder
-- created_at: (timestamp)
