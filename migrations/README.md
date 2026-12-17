# Database Migrations

## Overview

This directory contains SQL migration files for the voice-notes-ai database schema. Migrations are designed to be idempotent and reversible.

## Migration Files

### 001_initial_schema.sql
Creates the core database tables:
- **users**: User accounts linked to Supabase auth
- **sessions**: Dictation session lifecycle tracking
- **transcripts**: Transcript content with edit history
- **subscriptions**: Stripe subscription management
- **credits**: User credit balance tracking
- **credit_transactions**: Immutable audit log for credit changes
- **invoices**: Stripe invoice records

Includes Row-Level Security (RLS) policies for data isolation.

### 001_initial_schema_down.sql
Rollback for migration 001. Removes all tables and policies.

### 002_pgvector_setup.sql
Enables pgvector extension and creates:
- **knowledge_chunks**: Text chunks with vector embeddings for semantic search

Includes IVFFlat index for efficient similarity search.

### 002_pgvector_setup_down.sql
Rollback for migration 002. Removes knowledge_chunks table and pgvector extension.

## Running Migrations

### Using the Migration Runner

```python
from core.database.migrations import run_migrations, rollback_migration
from core.database.connection import get_supabase_client

# Apply all migrations
supabase = get_supabase_client()
applied_count = run_migrations(supabase)
print(f"Applied {applied_count} migrations")

# Rollback to specific version
rollback_migration(supabase, target_version=1)
```

### Manual Execution (Supabase Dashboard)

1. Go to your Supabase project dashboard
2. Navigate to SQL Editor
3. Copy contents of migration file
4. Execute SQL
5. Verify tables created in Table Editor

## Migration Principles

### Idempotency
All migrations use `CREATE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS` to allow safe re-execution.

### Reversibility
Every UP migration has a corresponding DOWN migration for rollback.

### Data Integrity
- Foreign keys with CASCADE/SET NULL for referential integrity
- CHECK constraints for data validation
- UNIQUE constraints prevent duplicates
- JSONB defaults ensure valid JSON

### Security
- RLS policies enforce user data isolation
- Service role key required for schema changes
- Anon/authenticated keys respect RLS

### Performance
- Indexes on all foreign keys
- Indexes on frequently queried columns
- Partial indexes for filtered queries
- pgvector IVFFlat index for similarity search

## Circular Foreign Key Handling

The sessions ↔ transcripts relationship uses a two-step approach:
1. Create both tables without circular FK
2. Add FK constraint after both tables exist

## Testing Migrations

```bash
# Run migration tests
cd backend_v2
pytest tests/database/test_migrations.py -v

# Test specific migration
pytest tests/database/test_migrations.py::test_migration_001_up -v
```

## Troubleshooting

### "relation already exists"
Migrations are idempotent. Re-running is safe and will be skipped.

### "violates foreign key constraint"
Check that referenced tables exist. Migrations must run in order.

### "extension vector does not exist"
Enable pgvector extension in Supabase:
1. Go to Database → Extensions
2. Enable "vector"
3. Re-run migration 002

### RLS blocks queries
Service role key bypasses RLS. For user queries, ensure:
- User is authenticated (auth.uid() returns UUID)
- User owns the data (user_id matches)

## Migration Workflow

1. **Development**: Write migration SQL files
2. **Testing**: Run tests against test database
3. **Staging**: Apply to staging environment
4. **Verification**: Verify schema and data
5. **Production**: Apply during maintenance window
6. **Monitoring**: Check for errors and performance

## Best Practices

- **Version Control**: Commit migrations to git
- **One Way Forward**: Never modify existing migrations
- **Test Rollbacks**: Verify DOWN migrations work
- **Document Changes**: Add comments explaining complex logic
- **Backup First**: Always backup production before migrations
- **Monitor Performance**: Check query times after index changes

## Support

For migration issues, contact the backend team or check:
- Supabase Dashboard → Logs
- Migration runner error messages
- Test suite output

---

Last Updated: February 1, 2026
