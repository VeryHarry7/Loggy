"""
API routes for Loggy application.
Implements all endpoints from PRD section 4.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
import logging
import html

from app.database import get_db_dependency
from app.services.conversation import ConversationService
from app.services.logs import LogService
from app.services.claude import ClaudeService
from app.models.schema import Conversation, Message
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["api"])  # Prefix added by main.py


# Pydantic models for request/response validation
class CreateConversationRequest(BaseModel):
    initial_message: str = Field(..., min_length=1, max_length=5000)
    
    @field_validator('initial_message')
    @classmethod
    def sanitize_message(cls, v):
        """Sanitize input to prevent XSS attacks"""
        return html.escape(v.strip())


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)
    
    @field_validator('content')
    @classmethod
    def sanitize_content(cls, v):
        """Sanitize input to prevent XSS attacks"""
        return html.escape(v.strip())


class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: str
    updated_at: str
    is_archived: bool
    message_count: int
    total_tokens: int
    total_cost: float
    
    class Config:
        from_attributes = True


class MessageResponse(BaseModel):
    id: int
    role: str
    content: str
    timestamp: str
    tokens_used: int
    cost: float
    log_files_included: Optional[List[str]] = None
    
    class Config:
        from_attributes = True
    
    @classmethod
    def from_message(cls, message: Message):
        """Convert Message model to response format."""
        import json
        log_files = None
        if message.log_files_included:
            try:
                log_files = json.loads(message.log_files_included)
            except:
                pass
        
        return cls(
            id=message.id,
            role=message.role,
            content=message.content,
            timestamp=message.timestamp,
            tokens_used=message.tokens_used,
            cost=message.cost,
            log_files_included=log_files
        )


class ConversationDetailResponse(ConversationResponse):
    messages: List[MessageResponse]
    summary: Optional[str] = None


# Routes

@router.post("/conversations", response_model=dict)
def create_conversation(
    request: CreateConversationRequest,
    db: Session = Depends(get_db_dependency)
):
    """
    Create a new conversation with an initial message.
    Automatically gets Claude's response.
    """
    try:
        # Create conversation with title from first message
        title = request.initial_message[:50]  # First 50 chars as title
        conversation = ConversationService.create_conversation(db, title)
        
        # Add user message
        user_message = ConversationService.add_message(
            db, conversation.id, "user", request.initial_message
        )
        
        # Load relevant logs
        log_service = LogService()
        # Extract time range from user message (default 1 day if not specified)
        days_back = LogService.extract_time_range(request.initial_message)
        logs, source_files = log_service.load_logs_for_message(request.initial_message, days_back=days_back)

        # Get Claude response (with database session for user context)
        claude_service = ClaudeService()
        response_text, usage_data, log_files = claude_service.chat(
            db=db,
            messages=[],  # First message, no history
            new_message=request.initial_message,
            logs=logs
        )
        
        # Add assistant response
        ConversationService.add_message(
            db,
            conversation.id,
            "assistant",
            response_text,
            tokens_used=usage_data["total_tokens"],
            input_tokens=usage_data["input_tokens"],
            output_tokens=usage_data["output_tokens"],
            cost=usage_data["total_cost"],
            log_files_included=log_files
        )
        
        return {
            "conversation_id": conversation.id,
            "title": conversation.title,
            "created_at": conversation.created_at,
            "assistant_response": response_text
        }
        
    except Exception as e:
        logger.error(f"Error creating conversation: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/conversations", response_model=dict)
def list_conversations(
    archived: Optional[bool] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_dependency)
):
    """List all conversations."""
    conversations, total = ConversationService.list_conversations(
        db, archived=archived, limit=limit, offset=offset
    )
    
    result = []
    for conv in conversations:
        message_count = ConversationService.get_message_count(db, conv.id)
        result.append({
            "id": conv.id,
            "title": conv.title,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
            "is_archived": conv.is_archived,
            "message_count": message_count,
            "total_tokens": conv.total_tokens,
            "total_cost": conv.total_cost
        })
    
    return {
        "conversations": result,
        "total": total
    }


@router.get("/conversations/{conversation_id}", response_model=dict)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db_dependency)
):
    """Get conversation details with all messages."""
    conversation = ConversationService.get_conversation(db, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    messages = ConversationService.get_messages(db, conversation_id)
    
    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "is_archived": conversation.is_archived,
        "total_tokens": conversation.total_tokens,
        "total_cost": conversation.total_cost,
        "summary": conversation.summary,
        "messages": [MessageResponse.from_message(msg) for msg in messages]
    }


@router.post("/conversations/{conversation_id}/messages", response_model=dict)
def send_message(
    conversation_id: int,
    request: SendMessageRequest,
    db: Session = Depends(get_db_dependency)
):
    """Send a new message in a conversation."""
    # Verify conversation exists
    conversation = ConversationService.get_conversation(db, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    try:
        # Add user message
        ConversationService.add_message(
            db, conversation_id, "user", request.content
        )
        
        # Get conversation history
        all_messages = ConversationService.get_messages(db, conversation_id)
        message_count = len(all_messages)
        
        # Load relevant logs
        log_service = LogService()
        # Extract time range from user message (default 1 day if not specified)
        days_back = LogService.extract_time_range(request.content)
        logs, source_files = log_service.load_logs_for_message(request.content, days_back=days_back)

        # Build context with summary if needed
        summary = None
        if message_count > settings.context_message_limit:
            # Get or generate summary
            if not conversation.summary:
                # Generate summary of old messages
                claude_service = ClaudeService()
                old_messages = all_messages[:-settings.context_message_limit]
                summary = claude_service.generate_summary(old_messages)
                ConversationService.update_conversation(
                    db, conversation_id, summary=summary
                )
            else:
                summary = conversation.summary
        
        # Get Claude response (with database session for user context)
        claude_service = ClaudeService()
        response_text, usage_data, log_files = claude_service.chat(
            db=db,
            messages=all_messages,
            new_message=request.content,
            logs=logs,
            summary=summary
        )
        
        # Add assistant response
        assistant_message = ConversationService.add_message(
            db,
            conversation_id,
            "assistant",
            response_text,
            tokens_used=usage_data["total_tokens"],
            input_tokens=usage_data["input_tokens"],
            output_tokens=usage_data["output_tokens"],
            cost=usage_data["total_cost"],
            log_files_included=log_files
        )
        
        return MessageResponse.from_message(assistant_message).dict()
        
    except Exception as e:
        logger.error(f"Error sending message: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/conversations/{conversation_id}/archive", response_model=dict)
def archive_conversation(
    conversation_id: int,
    db: Session = Depends(get_db_dependency)
):
    """Archive a conversation."""
    conversation = ConversationService.archive_conversation(db, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    return {
        "success": True,
        "conversation_id": conversation.id,
        "is_archived": conversation.is_archived
    }


@router.post("/conversations/{conversation_id}/unarchive", response_model=dict)
def unarchive_conversation(
    conversation_id: int,
    db: Session = Depends(get_db_dependency)
):
    """Unarchive a conversation."""
    conversation = ConversationService.unarchive_conversation(db, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    return {
        "success": True,
        "conversation_id": conversation.id,
        "is_archived": conversation.is_archived
    }


@router.delete("/conversations/{conversation_id}", response_model=dict)
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db_dependency)
):
    """Delete a conversation."""
    success = ConversationService.delete_conversation(db, conversation_id)
    if not success:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    return {"success": True, "conversation_id": conversation_id}


@router.get("/logs/search", response_model=dict)
def search_logs(
    query: str = Query(..., min_length=1),
    service: Optional[str] = Query(None),
    date: Optional[str] = Query(None),
    db: Session = Depends(get_db_dependency)
):
    """Search log files."""
    log_service = LogService()
    results = log_service.search_logs(query, service, date)
    
    return {
        "results": results,
        "total_matches": len(results)
    }


@router.get("/stats", response_model=dict)
def get_stats(db: Session = Depends(get_db_dependency)):
    """Get overall usage statistics."""
    return ConversationService.get_stats(db)
