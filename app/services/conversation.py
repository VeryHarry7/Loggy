"""
Conversation and message CRUD operations.
Handles all database interactions for conversations, messages, and exports.
"""
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from typing import List, Optional, Tuple
from datetime import datetime
import os

from app.models.schema import Conversation, Message, Export
from app.config import settings


class ConversationService:
    """Service for managing conversations and messages."""
    
    @staticmethod
    def create_conversation(db: Session, title: str) -> Conversation:
        """Create a new conversation."""
        conversation = Conversation(
            title=title[:200],  # Truncate to max length
            created_at=datetime.utcnow().isoformat(),
            updated_at=datetime.utcnow().isoformat()
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        return conversation
    
    @staticmethod
    def get_conversation(db: Session, conversation_id: int) -> Optional[Conversation]:
        """Get a conversation by ID."""
        return db.query(Conversation).filter(Conversation.id == conversation_id).first()
    
    @staticmethod
    def list_conversations(
        db: Session, 
        archived: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[Conversation], int]:
        """
        List conversations with optional filtering.
        Returns (conversations, total_count).
        """
        query = db.query(Conversation)
        
        # Filter by archived status if specified
        if archived is not None:
            query = query.filter(Conversation.is_archived == archived)
        
        # Get total count
        total = query.count()
        
        # Apply ordering, limit, offset
        conversations = (
            query
            .order_by(desc(Conversation.updated_at))
            .limit(limit)
            .offset(offset)
            .all()
        )
        
        return conversations, total
    
    @staticmethod
    def update_conversation(
        db: Session,
        conversation_id: int,
        **kwargs
    ) -> Optional[Conversation]:
        """Update conversation fields."""
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            return None
        
        # Update allowed fields
        for key, value in kwargs.items():
            if hasattr(conversation, key):
                setattr(conversation, key, value)
        
        conversation.updated_at = datetime.utcnow().isoformat()
        db.commit()
        db.refresh(conversation)
        return conversation
    
    @staticmethod
    def archive_conversation(db: Session, conversation_id: int) -> Optional[Conversation]:
        """Archive a conversation."""
        return ConversationService.update_conversation(
            db, conversation_id, is_archived=True
        )
    
    @staticmethod
    def unarchive_conversation(db: Session, conversation_id: int) -> Optional[Conversation]:
        """Unarchive a conversation."""
        return ConversationService.update_conversation(
            db, conversation_id, is_archived=False
        )
    
    @staticmethod
    def delete_conversation(db: Session, conversation_id: int) -> bool:
        """Delete a conversation (cascades to messages and exports)."""
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            return False
        
        db.delete(conversation)
        db.commit()
        return True
    
    @staticmethod
    def add_message(
        db: Session,
        conversation_id: int,
        role: str,
        content: str,
        tokens_used: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_creation_input_tokens: int = 0,
        cache_read_input_tokens: int = 0,
        cost: float = 0.0,
        log_files_included: Optional[List[str]] = None,
        analysis_metadata: Optional[dict] = None
    ) -> Message:
        """Add a message to a conversation."""
        import json

        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            timestamp=datetime.utcnow().isoformat(),
            tokens_used=tokens_used,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
            cost=cost,
            log_files_included=json.dumps(log_files_included) if log_files_included else None,
            analysis_metadata=json.dumps(analysis_metadata) if analysis_metadata else None
        )
        
        db.add(message)
        
        # Update conversation totals and timestamp
        conversation = ConversationService.get_conversation(db, conversation_id)
        if conversation:
            conversation.total_tokens += tokens_used
            conversation.total_cost += cost
            conversation.updated_at = datetime.utcnow().isoformat()
        
        db.commit()
        db.refresh(message)
        return message
    
    @staticmethod
    def get_messages(
        db: Session,
        conversation_id: int,
        limit: Optional[int] = None
    ) -> List[Message]:
        """Get messages for a conversation."""
        query = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.timestamp)
        )
        
        if limit:
            query = query.limit(limit)
        
        return query.all()
    
    @staticmethod
    def get_recent_messages(
        db: Session,
        conversation_id: int,
        count: int = 30
    ) -> List[Message]:
        """Get the most recent N messages from a conversation."""
        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(desc(Message.timestamp))
            .limit(count)
            .all()
        )
        # Return in chronological order
        return list(reversed(messages))
    
    @staticmethod
    def get_message_count(db: Session, conversation_id: int) -> int:
        """Get total message count for a conversation."""
        return db.query(Message).filter(Message.conversation_id == conversation_id).count()
    
    @staticmethod
    def create_export(
        db: Session,
        conversation_id: int,
        export_path: str,
        file_size: int
    ) -> Export:
        """Record an export in the database."""
        export = Export(
            conversation_id=conversation_id,
            export_path=export_path,
            created_at=datetime.utcnow().isoformat(),
            file_size=file_size
        )
        db.add(export)
        db.commit()
        db.refresh(export)
        return export
    
    @staticmethod
    def get_database_size() -> int:
        """Get database file size in bytes."""
        if os.path.exists(settings.database_path):
            return os.path.getsize(settings.database_path)
        return 0
    
    @staticmethod
    def get_stats(db: Session) -> dict:
        """Get overall statistics including token breakdown."""
        total_conversations = db.query(Conversation).count()
        total_messages = db.query(Message).count()

        # Sum of tokens and costs
        token_sum = db.query(func.sum(Conversation.total_tokens)).scalar() or 0
        cost_sum = db.query(func.sum(Conversation.total_cost)).scalar() or 0.0

        # Token breakdown (input vs output)
        input_tokens_sum = db.query(func.sum(Message.input_tokens)).scalar() or 0
        output_tokens_sum = db.query(func.sum(Message.output_tokens)).scalar() or 0

        # Oldest conversation
        oldest = (
            db.query(Conversation)
            .order_by(Conversation.created_at)
            .first()
        )

        oldest_date = oldest.created_at if oldest else None
        days_retained = None
        if oldest_date:
            oldest_dt = datetime.fromisoformat(oldest_date)
            days_retained = (datetime.utcnow() - oldest_dt).days

        # Top conversations by cost (top 10)
        top_conversations = (
            db.query(Conversation)
            .filter(Conversation.total_cost > 0)
            .order_by(desc(Conversation.total_cost))
            .limit(10)
            .all()
        )

        top_convos_data = []
        for conv in top_conversations:
            # Get token breakdown for this conversation
            conv_input = db.query(func.sum(Message.input_tokens)).filter(
                Message.conversation_id == conv.id
            ).scalar() or 0
            conv_output = db.query(func.sum(Message.output_tokens)).filter(
                Message.conversation_id == conv.id
            ).scalar() or 0

            top_convos_data.append({
                "id": conv.id,
                "title": conv.title[:50],  # Truncate long titles
                "total_tokens": conv.total_tokens,
                "input_tokens": int(conv_input),
                "output_tokens": int(conv_output),
                "total_cost": float(conv.total_cost),
                "message_count": db.query(Message).filter(Message.conversation_id == conv.id).count()
            })

        return {
            "total_conversations": total_conversations,
            "total_messages": total_messages,
            "total_tokens_used": int(token_sum),
            "total_input_tokens": int(input_tokens_sum),
            "total_output_tokens": int(output_tokens_sum),
            "total_cost": float(cost_sum),
            "database_size_bytes": ConversationService.get_database_size(),
            "oldest_conversation_date": oldest_date,
            "days_retained": days_retained,
            "top_conversations": top_convos_data
        }