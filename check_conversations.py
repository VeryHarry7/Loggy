#!/usr/bin/env python3
"""Quick script to check conversations in the database"""

from app.database import get_db_dependency
from app.services.conversation import ConversationService

# Get database session
db = next(get_db_dependency())

try:
    # Get all conversations
    conversations, total = ConversationService.list_conversations(db, archived=False, limit=100)

    print(f"Total conversations: {total}")
    print("\nRecent conversations:")
    print("-" * 80)

    for conv in conversations[:10]:  # Show first 10
        print(f"ID: {conv.id}")
        print(f"Title: {conv.title}")
        print(f"Created: {conv.created_at}")
        print(f"Updated: {conv.updated_at}")

        # Get message count
        messages = ConversationService.get_messages(db, conv.id)
        print(f"Messages: {len(messages)}")
        print("-" * 80)

finally:
    db.close()
