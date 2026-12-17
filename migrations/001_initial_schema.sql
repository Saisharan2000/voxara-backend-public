-- Migration 001: Initial Schema
-- Purpose: Create core tables for users, sessions, transcripts, subscriptions, credits, and invoices
-- Date: February 1, 2026
-- Status: Production-ready

-- ============================================================================
-- 1. USERS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supabase_user_id UUID NOT NULL UNIQUE,
    email VARCHAR(255) NOT NULL UNIQUE,
    full_name VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_login_at TIMESTAMP WITH TIME ZONE,
    is_active BOOLEAN DEFAULT TRUE,
    
    CONSTRAINT users_email_check CHECK (email ~* '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$')
);

CREATE INDEX IF NOT EXISTS idx_users_supabase_id ON users(supabase_user_id);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_created_at ON users(created_at);

-- ============================================================================
-- 2. SESSIONS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    transcript_id UUID UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'closed', 'expired')),
    started_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    closed_at TIMESTAMP WITH TIME ZONE,
    expires_at TIMESTAMP WITH TIME ZONE DEFAULT (NOW() + INTERVAL '1 hour'),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at DESC);

-- Add constraint after table exists (if needed)
DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'session_closed_at_check'
    ) THEN
        ALTER TABLE sessions ADD CONSTRAINT session_closed_at_check CHECK (
            (status = 'closed' AND closed_at IS NOT NULL) OR
            (status != 'closed')
        );
    END IF;
END $$;

-- ============================================================================
-- 3. TRANSCRIPTS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS transcripts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    content TEXT NOT NULL DEFAULT '',
    word_count INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    version INTEGER DEFAULT 1,
    edit_history JSONB DEFAULT '[]'::jsonb,
    
    CONSTRAINT transcript_word_count_check CHECK (word_count >= 0)
);

-- Handle circular foreign key reference
ALTER TABLE sessions ADD CONSTRAINT fk_sessions_transcript 
    FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_transcripts_user_id ON transcripts(user_id);
CREATE INDEX IF NOT EXISTS idx_transcripts_session_id ON transcripts(session_id);
CREATE INDEX IF NOT EXISTS idx_transcripts_updated_at ON transcripts(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_transcripts_word_count ON transcripts(word_count);

-- ============================================================================
-- 4. SUBSCRIPTIONS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stripe_customer_id VARCHAR(255) NOT NULL UNIQUE,
    stripe_subscription_id VARCHAR(255) UNIQUE,
    plan_name VARCHAR(50) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'canceled', 'past_due', 'trialing', 'incomplete')),
    current_period_start TIMESTAMP WITH TIME ZONE,
    current_period_end TIMESTAMP WITH TIME ZONE,
    cancel_at_period_end BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    CONSTRAINT subscriptions_user_unique UNIQUE(user_id)
);

CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id ON subscriptions(user_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_stripe_customer_id ON subscriptions(stripe_customer_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_status ON subscriptions(status);
CREATE INDEX IF NOT EXISTS idx_subscriptions_period_end ON subscriptions(current_period_end);

-- ============================================================================
-- 5. CREDITS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS credits (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    balance INTEGER NOT NULL DEFAULT 0,
    total_allocated INTEGER NOT NULL DEFAULT 0,
    total_consumed INTEGER NOT NULL DEFAULT 0,
    last_refill_at TIMESTAMP WITH TIME ZONE,
    refill_schedule VARCHAR(20) DEFAULT 'monthly',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    CONSTRAINT credits_balance_check CHECK (balance >= 0),
    CONSTRAINT credits_user_unique UNIQUE(user_id)
);

CREATE INDEX IF NOT EXISTS idx_credits_user_id ON credits(user_id);
CREATE INDEX IF NOT EXISTS idx_credits_balance ON credits(balance);

-- ============================================================================
-- 6. CREDIT TRANSACTIONS TABLE (Immutable Audit Log)
-- ============================================================================
CREATE TABLE IF NOT EXISTS credit_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    transaction_type VARCHAR(20) NOT NULL,
    amount INTEGER NOT NULL,
    balance_before INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    reason VARCHAR(255) NOT NULL,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_credit_txn_user_id ON credit_transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_credit_txn_created_at ON credit_transactions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_credit_txn_type ON credit_transactions(transaction_type);

-- ============================================================================
-- 7. INVOICES TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stripe_invoice_id VARCHAR(255) NOT NULL UNIQUE,
    stripe_customer_id VARCHAR(255) NOT NULL,
    amount_due INTEGER NOT NULL,
    amount_paid INTEGER NOT NULL DEFAULT 0,
    currency VARCHAR(3) DEFAULT 'USD',
    status VARCHAR(20) NOT NULL,
    invoice_pdf_url TEXT,
    period_start TIMESTAMP WITH TIME ZONE,
    period_end TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_invoices_user_id ON invoices(user_id);
CREATE INDEX IF NOT EXISTS idx_invoices_stripe_invoice_id ON invoices(stripe_invoice_id);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);
CREATE INDEX IF NOT EXISTS idx_invoices_created_at ON invoices(created_at DESC);

-- ============================================================================
-- ROW-LEVEL SECURITY POLICIES
-- ============================================================================

-- Enable RLS on all tables
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE transcripts ENABLE ROW LEVEL SECURITY;
ALTER TABLE subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE credits ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;

-- Users: Can only read/update their own profile, and service role can insert
CREATE POLICY users_select_own ON users
    FOR SELECT USING (supabase_user_id = auth.uid());

CREATE POLICY users_insert_own ON users
    FOR INSERT WITH CHECK (TRUE);  -- Service role can insert

CREATE POLICY users_update_own ON users
    FOR UPDATE USING (supabase_user_id = auth.uid());

-- Sessions: Can only access own sessions
CREATE POLICY sessions_select_own ON sessions
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

CREATE POLICY sessions_insert_own ON sessions
    FOR INSERT WITH CHECK (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

CREATE POLICY sessions_update_own ON sessions
    FOR UPDATE USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Transcripts: Can only access own transcripts
CREATE POLICY transcripts_select_own ON transcripts
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

CREATE POLICY transcripts_insert_own ON transcripts
    FOR INSERT WITH CHECK (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

CREATE POLICY transcripts_update_own ON transcripts
    FOR UPDATE USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Subscriptions: Can only read own subscription
CREATE POLICY subscriptions_select_own ON subscriptions
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Credits: Can only read own credits
CREATE POLICY credits_select_own ON credits
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Credit Transactions: Can only read own transactions
CREATE POLICY credit_txn_select_own ON credit_transactions
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Invoices: Can only read own invoices
CREATE POLICY invoices_select_own ON invoices
    FOR SELECT USING (user_id IN (
        SELECT id FROM users WHERE supabase_user_id = auth.uid()
    ));

-- Migration complete
