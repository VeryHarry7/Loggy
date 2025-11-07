"""
Migration to add description column to monitored_services table.
"""
import sqlite3
import sys

def migrate_database(db_path: str):
    """Add description column to monitored_services table."""
    print(f"Running service description migration on database: {db_path}")

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # Check if description column already exists
        cursor.execute("PRAGMA table_info(monitored_services)")
        columns = [col[1] for col in cursor.fetchall()]

        if 'description' in columns:
            print("  Description column already exists")
        else:
            print("  Adding description column to monitored_services...")
            cursor.execute("""
                ALTER TABLE monitored_services
                ADD COLUMN description TEXT
            """)
            conn.commit()
            print("  Description column added successfully")

        print("✓ Service description migration completed successfully")

    except Exception as e:
        conn.rollback()
        print(f"✗ Service description migration failed: {e}", file=sys.stderr)
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    # Default database path
    db_path = sys.argv[1] if len(sys.argv) > 1 else "/app/data/conversations.db"
    migrate_database(db_path)
