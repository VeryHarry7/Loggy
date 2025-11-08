#!/usr/bin/env python3
"""
Cleanup script to delete empty conversations from the database.

Empty conversations are those with zero messages - typically created
when user clicked "New Chat" but never sent a message.

This is a one-time cleanup script to remove historical empty conversations.
The new lazy conversation creation prevents future empty conversations.

Usage:
    python scripts/cleanup-empty-conversations.py [--dry-run] [--db-path PATH]
"""
import sqlite3
import argparse
import sys
from pathlib import Path


def cleanup_empty_conversations(db_path: str, dry_run: bool = False):
    """
    Delete conversations that have zero messages.

    Args:
        db_path: Path to SQLite database
        dry_run: If True, only show what would be deleted without actually deleting
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    try:
        print("=" * 70)
        print("  Empty Conversation Cleanup")
        print("=" * 70)
        print(f"Database: {db_path}")
        print(f"Mode: {'DRY RUN (no changes)' if dry_run else 'LIVE (will delete)'}")
        print("=" * 70)
        print()

        # Find conversations with zero messages
        cursor.execute("""
            SELECT c.id, c.title, c.created_at, c.is_archived
            FROM conversations c
            LEFT JOIN messages m ON c.id = m.conversation_id
            GROUP BY c.id
            HAVING COUNT(m.id) = 0
            ORDER BY c.created_at DESC
        """)

        empty_conversations = cursor.fetchall()

        if not empty_conversations:
            print("✓ No empty conversations found!")
            print("  Database is clean.")
            return

        print(f"Found {len(empty_conversations)} empty conversation(s):\n")

        # Display empty conversations
        for idx, conv in enumerate(empty_conversations, 1):
            archived_tag = " [ARCHIVED]" if conv['is_archived'] else ""
            print(f"  {idx}. ID: {conv['id']}{archived_tag}")
            print(f"     Title: {conv['title']}")
            print(f"     Created: {conv['created_at']}")
            print()

        if dry_run:
            print("=" * 70)
            print("DRY RUN - No changes made")
            print(f"Run without --dry-run to delete these {len(empty_conversations)} conversation(s)")
            print("=" * 70)
            return

        # Confirm deletion
        print("=" * 70)
        response = input(f"Delete these {len(empty_conversations)} empty conversation(s)? (yes/no): ")

        if response.lower() not in ['yes', 'y']:
            print("Cancelled - no changes made")
            return

        # Delete empty conversations
        conversation_ids = [conv['id'] for conv in empty_conversations]
        placeholders = ','.join(['?'] * len(conversation_ids))

        cursor.execute(f"DELETE FROM conversations WHERE id IN ({placeholders})", conversation_ids)
        conn.commit()

        print(f"\n✓ Deleted {len(empty_conversations)} empty conversation(s)")
        print("  Database cleanup complete!")

    except Exception as e:
        conn.rollback()
        print(f"\n✗ Error during cleanup: {e}")
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(
        description="Cleanup empty conversations from Loggy database"
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help="Show what would be deleted without actually deleting"
    )
    parser.add_argument(
        '--db-path',
        default='/app/data/conversations.db',
        help="Path to SQLite database (default: /app/data/conversations.db)"
    )

    args = parser.parse_args()

    # Validate database exists
    if not Path(args.db_path).exists():
        print(f"Error: Database not found at {args.db_path}")
        sys.exit(1)

    cleanup_empty_conversations(args.db_path, args.dry_run)


if __name__ == "__main__":
    main()
