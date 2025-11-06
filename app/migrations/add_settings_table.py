"""
Migration to add settings table and populate default settings.
"""
import sqlite3
import sys
import json
from datetime import datetime

def migrate_database(db_path: str):
    """Create settings table if it doesn't exist and add default settings."""
    print(f"Running settings migration on database: {db_path}")

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # Check if settings table exists
        cursor.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name='settings'
        """)
        table_exists = cursor.fetchone() is not None

        if not table_exists:
            print("  Creating settings table...")
            cursor.execute("""
                CREATE TABLE settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    category TEXT NOT NULL,
                    data_type TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    description TEXT,
                    CHECK (category IN ('service', 'context', 'app', 'ai')),
                    CHECK (data_type IN ('string', 'boolean', 'json', 'integer', 'float'))
                )
            """)

            # Create index on category
            cursor.execute("""
                CREATE INDEX idx_settings_category ON settings(category)
            """)

            print("  Settings table created successfully")
        else:
            print("  Settings table already exists")

        # Add default settings if they don't exist
        print("  Adding default settings...")

        default_settings = [
            # Context settings
            {
                'key': 'user_context',
                'value': '',
                'category': 'context',
                'data_type': 'string',
                'description': 'User environment context for Claude (hardware, setup, use cases)'
            },
            {
                'key': 'context_suggestions',
                'value': json.dumps([
                    "Hardware: CPU, RAM, GPU (for transcoding)",
                    "Unraid version and configuration",
                    "Docker network setup",
                    "Storage configuration (cache drives, array setup)",
                    "Use cases (media streaming, downloads, etc.)",
                    "Specific quirks or customizations"
                ]),
                'category': 'context',
                'data_type': 'json',
                'description': 'Suggested information for users to include in context'
            },

            # App settings
            {
                'key': 'log_retention_days',
                'value': '30',
                'category': 'app',
                'data_type': 'integer',
                'description': 'Number of days to keep log files'
            },
            {
                'key': 'max_log_size_kb',
                'value': '500',
                'category': 'app',
                'data_type': 'integer',
                'description': 'Maximum log size to load per request (KB)'
            },
            {
                'key': 'enable_log_preprocessing',
                'value': 'true',
                'category': 'app',
                'data_type': 'boolean',
                'description': 'Enable intelligent log preprocessing to reduce token usage'
            },
            {
                'key': 'max_tokens_per_request',
                'value': '4096',
                'category': 'app',
                'data_type': 'integer',
                'description': 'Maximum tokens per Claude API request'
            },
            {
                'key': 'enable_inference',
                'value': 'true',
                'category': 'app',
                'data_type': 'boolean',
                'description': 'Use AI inference to determine relevant logs (vs keyword matching)'
            },

            # AI settings
            {
                'key': 'ai_provider',
                'value': 'claude',
                'category': 'ai',
                'data_type': 'string',
                'description': 'Active AI provider (claude, openai, gemini, local)'
            },
            {
                'key': 'claude_model',
                'value': 'claude-sonnet-4-20250514',
                'category': 'ai',
                'data_type': 'string',
                'description': 'Claude model to use for main chat'
            },
            {
                'key': 'inference_model',
                'value': 'claude-haiku-4-20250514',
                'category': 'ai',
                'data_type': 'string',
                'description': 'Model to use for intent inference (should be fast/cheap)'
            },
        ]

        timestamp = datetime.utcnow().isoformat()
        settings_added = 0

        for setting in default_settings:
            # Check if setting already exists
            cursor.execute("SELECT key FROM settings WHERE key = ?", (setting['key'],))
            if cursor.fetchone() is None:
                cursor.execute("""
                    INSERT INTO settings (key, value, category, data_type, updated_at, description)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    setting['key'],
                    setting['value'],
                    setting['category'],
                    setting['data_type'],
                    timestamp,
                    setting['description']
                ))
                settings_added += 1

        conn.commit()

        if settings_added > 0:
            print(f"  Added {settings_added} default settings")
        else:
            print("  All default settings already exist")

        print("✓ Settings migration completed successfully")

    except Exception as e:
        conn.rollback()
        print(f"✗ Settings migration failed: {e}", file=sys.stderr)
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    # Default database path
    db_path = sys.argv[1] if len(sys.argv) > 1 else "/app/data/conversations.db"
    migrate_database(db_path)
