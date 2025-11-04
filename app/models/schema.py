"""
SQLAlchemy models for Loggy database.
Matches schema defined in PRD section 3.
"""
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, 
    Float, ForeignKey, CheckConstraint, Index,
    create_engine
)
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.sql import func
from datetime import datetime
from typing import List

Base = declarative_base()


class Conversation(Base):
    """Conversation table - represents a chat session."""
    __tablename__ = "conversations"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    created_at = Column(String, nullable=False, default=lambda: datetime.utcnow().isoformat())
    updated_at = Column(String, nullable=False, default=lambda: datetime.utcnow().isoformat(), 
                       onupdate=lambda: datetime.utcnow().isoformat())
    is_archived = Column(Boolean, default=False, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    total_cost = Column(Float, default=0.0, nullable=False)
    summary = Column(Text, nullable=True)
    
    # Relationships
    messages = relationship("Message", back_populates="conversation", 
                          cascade="all, delete-orphan")
    exports = relationship("Export", back_populates="conversation",
                         cascade="all, delete-orphan")
    
    # Constraints
    __table_args__ = (
        CheckConstraint('total_tokens >= 0', name='check_tokens'),
        CheckConstraint('total_cost >= 0.0', name='check_cost'),
        Index('idx_conversations_updated', 'updated_at'),
        Index('idx_conversations_archived', 'is_archived'),
    )
    
    def __repr__(self):
        return f"<Conversation(id={self.id}, title='{self.title[:30]}...')>"


class Message(Base):
    """Message table - individual messages in conversations."""
    __tablename__ = "messages"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), 
                            nullable=False)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    timestamp = Column(String, nullable=False, default=lambda: datetime.utcnow().isoformat())
    tokens_used = Column(Integer, default=0, nullable=False)
    log_files_included = Column(Text, nullable=True)  # JSON array as string
    cost = Column(Float, default=0.0, nullable=False)
    
    # Relationships
    conversation = relationship("Conversation", back_populates="messages")
    
    # Constraints
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name='check_role'),
        CheckConstraint('tokens_used >= 0', name='check_message_tokens'),
        CheckConstraint('cost >= 0.0', name='check_message_cost'),
        Index('idx_messages_conversation', 'conversation_id', 'timestamp'),
        Index('idx_messages_role', 'role'),
    )
    
    def __repr__(self):
        return f"<Message(id={self.id}, role='{self.role}', conversation_id={self.conversation_id})>"


class Export(Base):
    """Export table - tracks conversation exports."""
    __tablename__ = "exports"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"),
                            nullable=False)
    export_path = Column(String(500), nullable=False)
    created_at = Column(String, nullable=False, default=lambda: datetime.utcnow().isoformat())
    file_size = Column(Integer, nullable=True)
    
    # Relationships
    conversation = relationship("Conversation", back_populates="exports")
    
    # Constraints
    __table_args__ = (
        Index('idx_exports_conversation', 'conversation_id'),
    )
    
    def __repr__(self):
        return f"<Export(id={self.id}, conversation_id={self.conversation_id})>"