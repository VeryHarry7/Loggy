from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime
import html
import traceback
import time
import logging

from app.database import get_db_dependency
from app.services.conversation import ConversationService
from app.services.claude import ClaudeService
from app.services.logs import LogService

router = APIRouter()
logger = logging.getLogger(__name__)

claude_service = ClaudeService()

def render_message(role: str, content: str, timestamp: str, tokens: int = 0, cost: float = 0.0, log_files: list = None) -> str:
    """
    Render a single message as HTML
    
    Args:
        role: 'user' or 'assistant'
        content: Message text (will be escaped)
        timestamp: ISO format timestamp (UTC)
        tokens: Token count (for assistant messages)
        cost: Cost in USD (for assistant messages)
        log_files: List of log files included (for assistant messages)
    """
    # Escape content to prevent XSS
    safe_content = html.escape(content)
    
    # Keep timestamp as-is (UTC ISO format), JavaScript will convert to local time
    formatted_time = str(timestamp).replace(' ', 'T') + 'Z' if not str(timestamp).endswith('Z') else str(timestamp)
    
    if role == "user":
        return f"""
        <div class="flex justify-end mb-4 message-item">
            <div class="max-w-2xl">
                <div class="bg-blue-600 text-white rounded-lg px-4 py-3 shadow-lg">
                    <div class="whitespace-pre-wrap break-words">{safe_content}</div>
                </div>
                <div class="text-xs text-gray-400 mt-1 text-right">
                    <span class="timestamp-utc" data-timestamp="{formatted_time}">{formatted_time}</span>
                </div>
            </div>
        </div>
        """
    else:  # assistant
        log_badge = ""
        if log_files and len(log_files) > 0:
            log_names = html.escape(', '.join(log_files))
            log_badge = f'<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-green-900 text-green-200 ml-2" title="{log_names}">📋 {len(log_files)} log{"s" if len(log_files) > 1 else ""}</span>'
        
        return f"""
        <div class="flex justify-start mb-4 message-item">
            <div class="max-w-2xl">
                <div class="bg-gray-700 text-white rounded-lg px-4 py-3 shadow-lg">
                    <div class="whitespace-pre-wrap break-words">{safe_content}</div>
                </div>
                <div class="text-xs text-gray-400 mt-1">
                    <span class="timestamp-utc" data-timestamp="{formatted_time}">{formatted_time}</span>
                    <span class="mx-1">•</span>
                    <span>{tokens:,} tokens</span>
                    <span class="mx-1">•</span>
                    <span>${cost:.4f}</span>
                    {log_badge}
                </div>
            </div>
        </div>
        """


@router.post("/send-message/{conversation_id}")
async def send_message(
    conversation_id: int,
    message: str = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Send a user message and get Claude's response
    Returns HTML for both user and assistant messages
    """
    # Escape user input immediately to prevent XSS
    message = html.escape(message.strip())
    
    request_start_time = time.time()
    
    try:
        # Log start
        logger.info(f"[PERF] 📨 Starting message processing for conversation {conversation_id}")
        
        # Validate conversation exists
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Update title if this is the first message
        if conversation.title == "New Conversation":
            # Message is already escaped, safe to use
            title = message[:50] + "..." if len(message) > 50 else message
            ConversationService.update_conversation(db, conversation_id, title=title)
        
        # Store user message (already escaped)
        user_message_obj = ConversationService.add_message(
            db=db,
            conversation_id=conversation_id,
            role="user",
            content=message,
            tokens_used=0,
            cost=0.0
        )
        
        # Render user message HTML
        user_html = render_message(
            role="user",
            content=user_message_obj.content,
            timestamp=user_message_obj.timestamp
        )
        
        # Load relevant logs
        logs_result = LogService.load_logs_for_message(message)
        
        if isinstance(logs_result, dict) and logs_result.get("needs_clarification"):
            # Return clarification request
            clarification_html = render_message(
                role="assistant",
                content=f"What's having issues - {', '.join(logs_result['options'])}?",
                timestamp=datetime.utcnow().isoformat(),
                tokens=50,
                cost=0.0002
            )
            return HTMLResponse(content=user_html + clarification_html)
        
        # Get logs dict
        logs = logs_result if isinstance(logs_result, dict) else {}
        
        # Get conversation messages for context
        messages = ConversationService.get_messages(db, conversation_id)
        
        # Call Claude
        response_text, usage_data, log_files_used = claude_service.chat(
            messages=messages[:-1],  # Exclude the message we just added
            new_message=message,
            logs=logs,
            summary=conversation.summary
        )
        
        # Store assistant response
        assistant_message_obj = ConversationService.add_message(
            db=db,
            conversation_id=conversation_id,
            role="assistant",
            content=response_text,
            tokens_used=usage_data['total_tokens'],
            cost=usage_data['total_cost'],
            log_files_included=log_files_used
        )
        
        # Update conversation totals
        ConversationService.update_conversation(
            db,
            conversation_id,
            total_tokens=conversation.total_tokens + usage_data['total_tokens'],
            total_cost=conversation.total_cost + usage_data['total_cost']
        )
        
        # Render assistant message HTML
        assistant_html = render_message(
            role="assistant",
            content=assistant_message_obj.content,
            timestamp=assistant_message_obj.timestamp,
            tokens=assistant_message_obj.tokens_used,
            cost=assistant_message_obj.cost,
            log_files=log_files_used
        )
        
        # Log completion
        total_time = time.time() - request_start_time
        logger.info(f"[PERF] ✅ Request completed in {total_time:.2f}s | Tokens: {usage_data['total_tokens']} | Cost: ${usage_data['total_cost']:.4f}")
        
        return HTMLResponse(content=user_html + assistant_html)
        
    except Exception as e:
        logger.error(f"Error in send_message: {traceback.format_exc()}")
        error_html = f'<div class="text-red-500 p-4">Error: {html.escape(str(e))}</div>'
        return HTMLResponse(content=error_html, status_code=500)


@router.get("/conversations-list")
async def get_conversations_list(db: Session = Depends(get_db_dependency)):
    """
    Return HTML for the conversations sidebar
    """
    try:
        # Get active conversations
        active_convs, _ = ConversationService.list_conversations(
            db=db,
            archived=False,
            limit=50
        )
        
        # Get archived conversations  
        archived_convs, _ = ConversationService.list_conversations(
            db=db,
            archived=True,
            limit=50
        )
        
        html_content = ""
        
        # Active conversations section
        if active_convs:
            html_content += '<div class="mb-4"><h3 class="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2 px-2">Active</h3>'
            
            for conv in active_convs:
                messages = ConversationService.get_messages(db, conv.id)
                msg_count = len(messages)
                
                # Escape title for safe display
                safe_title = html.escape(conv.title[:47] + "..." if len(conv.title) > 50 else conv.title)
                
                timestamp_utc = conv.updated_at.strftime('%Y-%m-%dT%H:%M:%SZ') if hasattr(conv.updated_at, 'strftime') else str(conv.updated_at)
                
                html_content += f"""
                <div class="conversation-item px-2 py-2 mb-1 rounded cursor-pointer hover:bg-gray-700 transition-colors"
                     hx-get="/html/conversation/{conv.id}"
                     hx-target="#messages"
                     hx-swap="innerHTML"
                     data-conversation-id="{conv.id}"
                     data-conversation-title="{html.escape(conv.title)}"
                     data-conversation-archived="false">
                    <div class="text-sm font-medium text-white truncate">{safe_title}</div>
                    <div class="text-xs text-gray-400 mt-1">
                        <span class="timestamp-utc" data-timestamp="{timestamp_utc}">Loading...</span>
                        <span class="mx-1">•</span>
                        <span>{msg_count} messages</span>
                    </div>
                </div>
                """
            
            html_content += '</div>'
        
        # Archived conversations section
        if archived_convs:
            html_content += '<div class="mb-4"><h3 class="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2 px-2">📦 Archived</h3>'
            
            for conv in archived_convs:
                messages = ConversationService.get_messages(db, conv.id)
                msg_count = len(messages)
                
                # Escape title for safe display
                safe_title = html.escape(conv.title[:47] + "..." if len(conv.title) > 50 else conv.title)
                
                timestamp_utc = conv.updated_at.strftime('%Y-%m-%dT%H:%M:%SZ') if hasattr(conv.updated_at, 'strftime') else str(conv.updated_at)
                
                html_content += f"""
                <div class="conversation-item px-2 py-2 mb-1 rounded cursor-pointer hover:bg-gray-700 transition-colors opacity-60"
                     hx-get="/html/conversation/{conv.id}"
                     hx-target="#messages"
                     hx-swap="innerHTML"
                     data-conversation-id="{conv.id}"
                     data-conversation-title="{html.escape(conv.title)}"
                     data-conversation-archived="true">
                    <div class="text-sm font-medium text-white truncate">{safe_title}</div>
                    <div class="text-xs text-gray-400 mt-1">
                        <span class="timestamp-utc" data-timestamp="{timestamp_utc}">Loading...</span>
                        <span class="mx-1">•</span>
                        <span>{msg_count} messages</span>
                    </div>
                </div>
                """
            
            html_content += '</div>'
        
        return HTMLResponse(content=html_content)
        
    except Exception as e:
        logger.error(f"Error loading conversations list: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500 p-2'>Error loading conversations</div>", status_code=500)


@router.get("/conversation/{conversation_id}")
async def load_conversation(conversation_id: int, db: Session = Depends(get_db_dependency)):
    """
    Load all messages for a conversation
    """
    try:
        # Validate conversation exists
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Get all messages
        messages = ConversationService.get_messages(db, conversation_id)
        
        # Build HTML
        html = ""
        
        for msg in messages:
            import json
            log_files = json.loads(msg.log_files_included) if msg.log_files_included else []
            
            html += render_message(
                role=msg.role,
                content=msg.content,
                timestamp=msg.timestamp,
                tokens=msg.tokens_used,
                cost=msg.cost,
                log_files=log_files
            )
        
        return HTMLResponse(content=html if html else '<div class="text-gray-400 text-center py-8">No messages yet</div>')
        
    except Exception as e:
        logger.error(f"Error loading conversation: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500 p-4'>Error loading conversation</div>", status_code=500)


@router.get("/new-conversation")
async def new_conversation(db: Session = Depends(get_db_dependency)):
    """
    Create a new conversation and return its ID
    """
    try:
        conversation = ConversationService.create_conversation(
            db=db,
            title="New Conversation"
        )
        
        # Return JavaScript to update the page
        return HTMLResponse(content=f"""
        <script>
            window.location.href = '/?conversation_id={conversation.id}';
        </script>
        """)
        
    except Exception as e:
        logger.error(f"Error creating conversation: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500'>Error creating conversation</div>", status_code=500)


@router.post("/archive/{conversation_id}")
async def archive_conversation(conversation_id: int, db: Session = Depends(get_db_dependency)):
    """
    Archive a conversation
    """
    try:
        ConversationService.archive_conversation(db, conversation_id)
        return HTMLResponse(content="<div class='text-green-500'>Archived</div>")
    except Exception as e:
        logger.error(f"Error archiving conversation: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500'>Error</div>", status_code=500)


@router.post("/unarchive/{conversation_id}")
async def unarchive_conversation(conversation_id: int, db: Session = Depends(get_db_dependency)):
    """
    Unarchive a conversation
    """
    try:
        ConversationService.unarchive_conversation(db, conversation_id)
        return HTMLResponse(content="<div class='text-green-500'>Unarchived</div>")
    except Exception as e:
        logger.error(f"Error unarchiving conversation: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500'>Error</div>", status_code=500)


@router.delete("/conversation/{conversation_id}")
async def delete_conversation(conversation_id: int, db: Session = Depends(get_db_dependency)):
    """
    Delete a conversation permanently
    """
    try:
        ConversationService.delete_conversation(db, conversation_id)
        return HTMLResponse(content="<div class='text-green-500'>Deleted</div>")
    except Exception as e:
        logger.error(f"Error deleting conversation: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500'>Error</div>", status_code=500)


@router.get("/export/{conversation_id}")
async def export_conversation(conversation_id: int, db: Session = Depends(get_db_dependency)):
    """
    Export conversation as markdown and trigger browser download
    """
    try:
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        messages = ConversationService.get_messages(db, conversation_id)
        
        # Build markdown content
        safe_title = html.escape(conversation.title)
        markdown = f"# {safe_title}\n\n"
        markdown += f"**Created:** {conversation.created_at}\n"
        markdown += f"**Messages:** {len(messages)}\n"
        markdown += f"**Total Cost:** ${conversation.total_cost:.4f}\n\n"
        markdown += "---\n\n"
        
        for i, msg in enumerate(messages, 1):
            role_label = "User" if msg.role == "user" else "Assistant"
            markdown += f"### Message {i} - {role_label}\n"
            markdown += f"**Timestamp:** {msg.timestamp}\n\n"
            markdown += f"{msg.content}\n\n"
            
            if msg.role == "assistant":
                markdown += f"*Tokens: {msg.tokens_used} | Cost: ${msg.cost:.4f}*\n\n"
            
            markdown += "---\n\n"
        
        # Return as downloadable file
        filename = f"conversation-{conversation_id}-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.md"
        
        return StreamingResponse(
            iter([markdown.encode()]),
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        logger.error(f"Error exporting conversation: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Export failed")


@router.get("/stats")
async def get_stats(db: Session = Depends(get_db_dependency)):
    """
    Get usage statistics
    """
    try:
        stats = ConversationService.get_stats(db)
        
        html_content = f"""
        <div class="space-y-4">
            <div class="grid grid-cols-2 gap-4">
                <div class="bg-gray-700 p-4 rounded">
                    <div class="text-gray-400 text-sm">Total Conversations</div>
                    <div class="text-2xl font-bold">{stats['total_conversations']}</div>
                </div>
                <div class="bg-gray-700 p-4 rounded">
                    <div class="text-gray-400 text-sm">Total Messages</div>
                    <div class="text-2xl font-bold">{stats['total_messages']}</div>
                </div>
                <div class="bg-gray-700 p-4 rounded">
                    <div class="text-gray-400 text-sm">Total Tokens</div>
                    <div class="text-2xl font-bold">{stats['total_tokens']:,}</div>
                </div>
                <div class="bg-gray-700 p-4 rounded">
                    <div class="text-gray-400 text-sm">Total Cost</div>
                    <div class="text-2xl font-bold">${stats['total_cost']:.2f}</div>
                </div>
            </div>
            
            <div class="bg-gray-700 p-4 rounded">
                <div class="text-gray-400 text-sm mb-2">Database Info</div>
                <div class="text-sm">Size: {stats['database_size_mb']:.2f} MB</div>
                <div class="text-sm">Oldest: {stats.get('oldest_conversation_date', 'N/A')}</div>
            </div>
        </div>
        """
        
        return HTMLResponse(content=html_content)
        
    except Exception as e:
        logger.error(f"Error getting stats: {traceback.format_exc()}")
        return HTMLResponse(content="<div class='text-red-500'>Error loading stats</div>", status_code=500)