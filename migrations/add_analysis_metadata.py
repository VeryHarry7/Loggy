#!/usr/bin/env python3
"""
Migration: Add analysis_metadata column to messages table

This adds a JSON column to track which logs were analyzed, the mode used,
and other metadata for better state tracking across messages.

Run with: python3 migrations/add_analysis_metadata.py
"""
import sqlite3
import os
from pathlib import Path

# Database path
DB_PATH = os.getenv('DATABASE_PATH', '/workspace/loggy.db')


def migrate():
    """Add analysis_metadata column to messages table."""
    print(f"Running migration on database: {DB_PATH}")

    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found at {DB_PATH}")
        return False

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        # Check if column already exists
        cursor.execute("PRAGMA table_info(messages)")
        columns = [col[1] for col in cursor.fetchall()]

        if 'analysis_metadata' in columns:
            print("✓ Column 'analysis_metadata' already exists, skipping migration")
            return True

        # Add the column
        print("Adding 'analysis_metadata' column to messages table...")
        cursor.execute("""
            ALTER TABLE messages
            ADD COLUMN analysis_metadata TEXT
        """)

        conn.commit()
        print("✓ Migration completed successfully!")
        print("  - Added: analysis_metadata (TEXT, nullable)")
        print("\nThis column will store JSON data:")
        print("  {")
        print('    "files_analyzed": ["jellyfin-20251105.log"],')
        print('    "mode": "smart_summary",')
        print('    "services": ["jellyfin"],')
        print('    "time_range": "3 days",')
        print('    "sections_shown": [[4521, 4531]],')
        print('    "preprocessing_applied": true,')
        print('    "inference_confidence": 0.95')
        print("  }")

        return True

    except sqlite3.Error as e:
        print(f"❌ Migration failed: {e}")
        conn.rollback()
        return False

    finally:
        conn.close()


def rollback():
    """
    Rollback migration (remove analysis_metadata column).

    Note: SQLite doesn't support DROP COLUMN directly before version 3.35.0.
    This will only work on newer SQLite versions or require table recreation.
    """
    print(f"Rolling back migration on database: {DB_PATH}")

    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found at {DB_PATH}")
        return False

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        # Check SQLite version
        cursor.execute("SELECT sqlite_version()")
        version = cursor.fetchone()[0]
        major, minor, patch = map(int, version.split('.'))

        if (major, minor) >= (3, 35):
            # Modern SQLite - can drop column
            print(f"SQLite version {version} supports DROP COLUMN")
            cursor.execute("ALTER TABLE messages DROP COLUMN analysis_metadata")
            conn.commit()
            print("✓ Rollback completed successfully!")
            return True
        else:
            print(f"❌ SQLite version {version} doesn't support DROP COLUMN")
            print("To rollback, you'll need to recreate the table manually")
            print("or upgrade SQLite to >= 3.35.0")
            return False

    except sqlite3.Error as e:
        print(f"❌ Rollback failed: {e}")
        conn.rollback()
        return False

    finally:
        conn.close()


if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == '--rollback':
        success = rollback()
    else:
        success = migrate()

    sys.exit(0 if success else 1)
