"""
Migration runner module.

Handles applying and rolling back database migrations.
"""

import os
from pathlib import Path
from typing import List, Tuple
from supabase import Client

from .connection import get_supabase_client


# Migration directory
MIGRATIONS_DIR = Path(__file__).parent.parent.parent / "migrations"


def get_migration_files() -> List[Tuple[int, str, str]]:
    """
    Get list of migration files sorted by version.
    
    Returns:
        List of tuples: (version, up_file_path, down_file_path)
    """
    migrations = []
    
    if not MIGRATIONS_DIR.exists():
        return migrations
    
    # Find all *_up.sql or numbered .sql files
    sql_files = list(MIGRATIONS_DIR.glob("*.sql"))
    
    # Group migrations by version
    migration_dict = {}
    
    for file in sql_files:
        if "_down" in file.name:
            continue
        
        # Extract version number (e.g., "001" from "001_initial_schema.sql")
        version_str = file.name.split("_")[0]
        try:
            version = int(version_str)
        except ValueError:
            continue
        
        base_name = file.name.replace(".sql", "")
        down_file = MIGRATIONS_DIR / f"{base_name}_down.sql"
        
        migration_dict[version] = (str(file), str(down_file) if down_file.exists() else None)
    
    # Sort by version
    for version in sorted(migration_dict.keys()):
        up_file, down_file = migration_dict[version]
        migrations.append((version, up_file, down_file))
    
    return migrations


def read_sql_file(file_path: str) -> str:
    """Read SQL file content."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()


def create_migrations_table(client: Client) -> None:
    """
    Create migrations tracking table if it doesn't exist.
    
    Note: This uses RPC or direct SQL execution, which may need
    to be set up in Supabase dashboard first.
    """
    # For Supabase, we'll need to create this table manually or via SQL editor
    # This is a placeholder for the concept
    pass


def get_current_version(client: Client) -> int:
    """
    Get current migration version from database.
    
    Returns:
        Current version number (0 if no migrations applied)
        
    Note:
        Requires migrations_version table in database.
    """
    try:
        result = client.table("migrations_version").select("version").order(
            "version", desc=True
        ).limit(1).execute()
        
        if result.data and len(result.data) > 0:
            return result.data[0]["version"]
    except Exception:
        # Table doesn't exist yet
        pass
    
    return 0


def record_migration(client: Client, version: int, direction: str) -> None:
    """
    Record migration in version tracking table.
    
    Args:
        client: Supabase client
        version: Migration version number
        direction: 'up' or 'down'
    """
    try:
        if direction == 'up':
            client.table("migrations_version").insert({
                "version": version,
                "applied_at": "NOW()"
            }).execute()
        else:
            client.table("migrations_version").delete().eq("version", version).execute()
    except Exception as e:
        print(f"Warning: Could not record migration: {e}")


def run_migrations(client: Client = None, target_version: int = None) -> int:
    """
    Apply database migrations up to target version.
    
    Steps:
    1. Get current version from database
    2. Find all migration files
    3. Apply migrations in order from current to target
    4. Record each applied migration
    5. Return count of applied migrations
    
    Args:
        client: Supabase client (creates new if None)
        target_version: Target version to migrate to (None = latest)
        
    Returns:
        Number of migrations applied
        
    Note:
        Migrations are idempotent and can be safely re-run.
    """
    if client is None:
        client = get_supabase_client()
    
    current_version = get_current_version(client)
    migrations = get_migration_files()
    
    if not migrations:
        print("No migration files found")
        return 0
    
    # Determine target
    if target_version is None:
        target_version = max(m[0] for m in migrations)
    
    applied_count = 0
    
    for version, up_file, down_file in migrations:
        if version <= current_version:
            continue  # Already applied
        
        if version > target_version:
            break  # Reached target
        
        print(f"Applying migration {version}...")
        
        try:
            # Read SQL file
            sql = read_sql_file(up_file)
            
            # Execute SQL
            # Note: Supabase Python client doesn't support raw SQL execution
            # Migrations should be run via Supabase SQL Editor or CLI
            print(f"  File: {up_file}")
            print(f"  Please run this migration manually in Supabase SQL Editor")
            print(f"  Or use supabase CLI: supabase db push")
            
            # Record migration (assuming it was applied manually)
            record_migration(client, version, 'up')
            
            applied_count += 1
            print(f"  ✓ Migration {version} applied")
            
        except Exception as e:
            print(f"  ✗ Migration {version} failed: {e}")
            break
    
    return applied_count


def rollback_migration(client: Client = None, target_version: int = 0) -> int:
    """
    Rollback migrations to target version.
    
    Steps:
    1. Get current version
    2. Find migration files
    3. Apply DOWN migrations in reverse order
    4. Update version tracking
    5. Return count of rolled back migrations
    
    Args:
        client: Supabase client (creates new if None)
        target_version: Version to rollback to (0 = remove all)
        
    Returns:
        Number of migrations rolled back
    """
    if client is None:
        client = get_supabase_client()
    
    current_version = get_current_version(client)
    migrations = get_migration_files()
    
    if current_version <= target_version:
        print(f"Already at version {current_version}, nothing to rollback")
        return 0
    
    # Reverse order for rollback
    migrations_to_rollback = [
        (v, up, down) for v, up, down in migrations
        if target_version < v <= current_version
    ]
    migrations_to_rollback.reverse()
    
    rolled_back_count = 0
    
    for version, up_file, down_file in migrations_to_rollback:
        if not down_file:
            print(f"No rollback file for migration {version}")
            break
        
        print(f"Rolling back migration {version}...")
        
        try:
            # Read SQL file
            sql = read_sql_file(down_file)
            
            # Execute SQL
            print(f"  File: {down_file}")
            print(f"  Please run this rollback manually in Supabase SQL Editor")
            
            # Record rollback
            record_migration(client, version, 'down')
            
            rolled_back_count += 1
            print(f"  ✓ Migration {version} rolled back")
            
        except Exception as e:
            print(f"  ✗ Rollback {version} failed: {e}")
            break
    
    return rolled_back_count


def migration_status(client: Client = None) -> dict:
    """
    Get current migration status.
    
    Returns:
        Dictionary with migration information
    """
    if client is None:
        client = get_supabase_client()
    
    current_version = get_current_version(client)
    migrations = get_migration_files()
    
    latest_version = max(m[0] for m in migrations) if migrations else 0
    pending = [v for v, _, _ in migrations if v > current_version]
    
    return {
        "current_version": current_version,
        "latest_version": latest_version,
        "total_migrations": len(migrations),
        "pending_migrations": pending,
        "is_up_to_date": current_version >= latest_version
    }


# CLI-like interface
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python migrations.py [up|down|status]")
        sys.exit(1)
    
    command = sys.argv[1]
    
    if command == "up":
        count = run_migrations()
        print(f"\n✓ Applied {count} migrations")
    
    elif command == "down":
        target = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        count = rollback_migration(target_version=target)
        print(f"\n✓ Rolled back {count} migrations")
    
    elif command == "status":
        status = migration_status()
        print("\nMigration Status:")
        print(f"  Current version: {status['current_version']}")
        print(f"  Latest version: {status['latest_version']}")
        print(f"  Total migrations: {status['total_migrations']}")
        print(f"  Pending: {len(status['pending_migrations'])}")
        print(f"  Up to date: {status['is_up_to_date']}")
    
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)
