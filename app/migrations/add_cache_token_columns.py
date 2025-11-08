#!/usr/bin/env python3
"""
Migration: Add cache token tracking columns to messages table.

Adds columns for tracking Claude's prompt caching token usage:
- cache_creation_input_tokens: Tokens written to cache (charged at $3.75/M)
- cache_read_input_tokens: Tokens read from cache (charged at $0.30/M)

This allows accurate cost tracking when prompt caching is used.
"""
import sqlite3
import sys
from pathlib import Path

def migrate(db_path: str = "/workspace/data/conversations.db"):
    """Add cache token columns to messages table."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        print("Starting migration: add_cache_token_columns")
        print("=" * 70)

        # Check if columns already exist
        cursor.execute("PRAGMA table_info(messages)")
        existing_columns = [row[1] for row in cursor.fetchall()]

        if 'cache_creation_input_tokens' in existing_columns:
            print("✓ Columns already exist, skipping migration")
            return

        # Add cache_creation_input_tokens column
        print("Adding cache_creation_input_tokens column...")
        cursor.execute("""
            ALTER TABLE messages
            ADD COLUMN cache_creation_input_tokens INTEGER DEFAULT 0 NOT NULL
        """)

        # Add cache_read_input_tokens column
        print("Adding cache_read_input_tokens column...")
        cursor.execute("""
            ALTER TABLE messages
            ADD COLUMN cache_read_input_tokens INTEGER DEFAULT 0 NOT NULL
        """)

        conn.commit()

        # Verify columns were added
        cursor.execute("PRAGMA table_info(messages)")
        columns = [row[1] for row in cursor.fetchall()]

        assert 'cache_creation_input_tokens' in columns
        assert 'cache_read_input_tokens' in columns

        print("\n✅ Migration completed successfully!")
        print("   - cache_creation_input_tokens column added")
        print("   - cache_read_input_tokens column added")

    except Exception as e:
        conn.rollback()
        print(f"\n❌ Migration failed: {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "/workspace/data/conversations.db"

    if not Path(db_path).exists():
        print(f"❌ Database not found: {db_path}")
        sys.exit(1)

    migrate(db_path)
