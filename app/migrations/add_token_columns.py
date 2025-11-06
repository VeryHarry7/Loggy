"""
Migration to add input_tokens and output_tokens columns to messages table.
"""
import sqlite3
import sys
from pathlib import Path

def migrate_database(db_path: str):
    """Add input_tokens and output_tokens columns if they don't exist."""
    print(f"Running migration on database: {db_path}")

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # Check if columns already exist
        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]

        changes_made = False

        # Add input_tokens if it doesn't exist
        if 'input_tokens' not in columns:
            print("  Adding input_tokens column...")
            cursor.execute("""
                ALTER TABLE messages
                ADD COLUMN input_tokens INTEGER DEFAULT 0 NOT NULL
            """)
            changes_made = True
        else:
            print("  input_tokens column already exists")

        # Add output_tokens if it doesn't exist
        if 'output_tokens' not in columns:
            print("  Adding output_tokens column...")
            cursor.execute("""
                ALTER TABLE messages
                ADD COLUMN output_tokens INTEGER DEFAULT 0 NOT NULL
            """)
            changes_made = True
        else:
            print("  output_tokens column already exists")

        if changes_made:
            # Migrate existing data: copy tokens_used to input_tokens for user messages
            # and to output_tokens for assistant messages
            print("  Migrating existing token data...")
            cursor.execute("""
                UPDATE messages
                SET input_tokens = tokens_used
                WHERE role = 'user' AND input_tokens = 0
            """)
            cursor.execute("""
                UPDATE messages
                SET output_tokens = tokens_used
                WHERE role = 'assistant' AND output_tokens = 0
            """)

            conn.commit()
            print("✓ Migration completed successfully")
        else:
            print("✓ No migration needed - columns already exist")

    except Exception as e:
        conn.rollback()
        print(f"✗ Migration failed: {e}", file=sys.stderr)
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    # Default database path
    db_path = sys.argv[1] if len(sys.argv) > 1 else "/app/data/conversations.db"
    migrate_database(db_path)
