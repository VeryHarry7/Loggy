from fastapi import APIRouter, Depends, Form, HTTPException, Request, Path
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime
import html
import traceback
import time
import logging
from jinja2 import Environment, FileSystemLoader
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.database import get_db_dependency
from app.services.conversation import ConversationService
from app.services.claude import ClaudeService
from app.services.logs import LogService

router = APIRouter()
logger = logging.getLogger(__name__)

# Rate limiter instance
limiter = Limiter(key_func=get_remote_address)

claude_service = ClaudeService()

# Set up Jinja2 environment for components
jinja_env = Environment(loader=FileSystemLoader('templates'))

def render_message(role: str, content: str, timestamp: str, tokens: int = 0, cost: float = 0.0, log_files: list = None) -> str:
    """
    Render a single message using the message component macro

    Args:
        role: 'user' or 'assistant'
        content: Message text (already escaped for security)
        timestamp: ISO format timestamp (UTC)
        tokens: Token count (for assistant messages)
        cost: Cost in USD (for assistant messages)
        log_files: List of log files included (for assistant messages)
    """
    # Load the message component template
    template = jinja_env.get_template('components/message.html')

    # Render the macro
    return template.module.render(
        role=role,
        content=content,
        timestamp=timestamp,
        tokens=tokens,
        cost=cost,
        log_files=log_files or []
    )


def render_alert(alert_type: str, message: str, dismissible: bool = False) -> str:
    """
    Render an alert using the alerts component macro

    Args:
        alert_type: 'error', 'success', 'warning', or 'info'
        message: Alert message text (will be escaped by template)
        dismissible: Whether to show a close button
    """
    # Load the alerts component template
    template = jinja_env.get_template('components/alerts.html')

    # Render the appropriate macro
    if alert_type == 'error':
        return template.module.error(message, dismissible)
    elif alert_type == 'success':
        return template.module.success(message, dismissible)
    elif alert_type == 'warning':
        return template.module.warning(message, dismissible)
    elif alert_type == 'info':
        return template.module.info(message, dismissible)
    else:
        raise ValueError(f"Invalid alert type: {alert_type}")


def render_authorization_popup(services: list, cost_estimate: dict, conversation_id: int) -> str:
    """
    Render authorization popup using the authorization_popup component macro

    Args:
        services: List of service names that need log access
        cost_estimate: Dict with 'estimated_cost', 'estimated_tokens', 'source_files'
        conversation_id: ID of the conversation
    """
    # Load the authorization popup component template
    template = jinja_env.get_template('components/authorization_popup.html')

    # Render the macro
    return template.module.render(services, cost_estimate, conversation_id)


def render_stats_dashboard(stats: dict) -> str:
    """
    Render stats dashboard using the stats_dashboard component macro

    Args:
        stats: Dict with statistics data including total_conversations, total_messages,
               total_tokens_used, total_cost, database_size_bytes, oldest_conversation_date
    """
    # Load the stats dashboard component template
    template = jinja_env.get_template('components/stats_dashboard.html')

    # Render the macro
    return template.module.render(stats)


@router.post("/send-message/{conversation_id}")
@limiter.limit("5/minute")
async def send_message(
    request: Request,
    conversation_id: int = Path(..., ge=1),
    message: str = Form(..., min_length=1, max_length=5000),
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

        # Check if logs are needed and estimate cost
        cost_estimate = LogService.estimate_log_cost(message)

        # If logs are needed and cost > $0.01, require authorization
        if cost_estimate['needs_logs'] and cost_estimate['estimated_cost'] > 0.01:
            # Return authorization request using component
            auth_html = render_authorization_popup(
                services=cost_estimate['services'],
                cost_estimate=cost_estimate,
                conversation_id=conversation_id
            )
            return HTMLResponse(content=user_html + auth_html)

        # Otherwise, proceed without logs or with low-cost logs
        logs = {}
        source_files = []
        if cost_estimate['needs_logs'] and cost_estimate['estimated_cost'] <= 0.01:
            logs, source_files = LogService.load_logs_for_message(message)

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
        error_html = render_alert('error', f"Error: {str(e)}")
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

            # Load conversation_item component
            conv_template = jinja_env.get_template('components/conversation_item.html')

            for conv in active_convs:
                messages = ConversationService.get_messages(db, conv.id)
                msg_count = len(messages)

                # Render conversation item using component
                html_content += conv_template.module.render(
                    conversation=conv,
                    message_count=msg_count,
                    is_archived=False
                )

            html_content += '</div>'
        
        # Archived conversations section
        if archived_convs:
            html_content += '<div class="mb-4"><h3 class="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2 px-2">📦 Archived</h3>'

            # Load conversation_item component (reuse from above if in same request)
            conv_template = jinja_env.get_template('components/conversation_item.html')

            for conv in archived_convs:
                messages = ConversationService.get_messages(db, conv.id)
                msg_count = len(messages)

                # Render conversation item using component
                html_content += conv_template.module.render(
                    conversation=conv,
                    message_count=msg_count,
                    is_archived=True
                )

            html_content += '</div>'
        
        return HTMLResponse(content=html_content)
        
    except Exception as e:
        logger.error(f"Error loading conversations list: {traceback.format_exc()}")
        return HTMLResponse(content=render_alert('error', 'Error loading conversations'), status_code=500)


@router.get("/conversation/{conversation_id}")
async def load_conversation(conversation_id: int = Path(..., ge=1), db: Session = Depends(get_db_dependency)):
    """
    Load all messages for a conversation
    """
    from app.exceptions import NotFoundError

    # Validate conversation exists
    conversation = ConversationService.get_conversation(db, conversation_id)
    if not conversation:
        raise NotFoundError(resource="Conversation", identifier=conversation_id)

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


@router.get("/new-conversation")
@limiter.limit("3/minute")
async def new_conversation(request: Request, db: Session = Depends(get_db_dependency)):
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
        return HTMLResponse(content=render_alert('error', 'Error creating conversation'), status_code=500)


@router.post("/archive/{conversation_id}")
async def archive_conversation(conversation_id: int = Path(..., ge=1), db: Session = Depends(get_db_dependency)):
    """
    Archive a conversation
    """
    try:
        ConversationService.archive_conversation(db, conversation_id)
        return HTMLResponse(content=render_alert('success', 'Archived'))
    except Exception as e:
        logger.error(f"Error archiving conversation: {traceback.format_exc()}")
        return HTMLResponse(content=render_alert('error', 'Error archiving conversation'), status_code=500)


@router.post("/unarchive/{conversation_id}")
async def unarchive_conversation(conversation_id: int = Path(..., ge=1), db: Session = Depends(get_db_dependency)):
    """
    Unarchive a conversation
    """
    try:
        ConversationService.unarchive_conversation(db, conversation_id)
        return HTMLResponse(content=render_alert('success', 'Unarchived'))
    except Exception as e:
        logger.error(f"Error unarchiving conversation: {traceback.format_exc()}")
        return HTMLResponse(content=render_alert('error', 'Error unarchiving conversation'), status_code=500)


@router.delete("/conversation/{conversation_id}")
async def delete_conversation(conversation_id: int = Path(..., ge=1), db: Session = Depends(get_db_dependency)):
    """
    Delete a conversation permanently
    """
    try:
        ConversationService.delete_conversation(db, conversation_id)
        return HTMLResponse(content=render_alert('success', 'Deleted'))
    except Exception as e:
        logger.error(f"Error deleting conversation: {traceback.format_exc()}")
        return HTMLResponse(content=render_alert('error', 'Error deleting conversation'), status_code=500)


@router.get("/export/{conversation_id}")
async def export_conversation(conversation_id: int = Path(..., ge=1), db: Session = Depends(get_db_dependency)):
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
        html_content = render_stats_dashboard(stats)
        return HTMLResponse(content=html_content)
        
    except Exception as e:
        logger.error(f"Error getting stats: {traceback.format_exc()}")
        return HTMLResponse(content=render_alert('error', 'Error loading stats'), status_code=500)


@router.post("/authorize-logs/{conversation_id}")
@limiter.limit("5/minute")
async def authorize_logs(
    request: Request,
    conversation_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_dependency)
):
    """
    User authorized log access - proceed with loading logs and calling Claude
    """
    try:
        request_start_time = time.time()

        # Get conversation
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Get the last user message (the one that triggered authorization)
        messages = ConversationService.get_messages(db, conversation_id)
        last_user_msg = None
        for msg in reversed(messages):
            if msg.role == "user":
                last_user_msg = msg
                break

        if not last_user_msg:
            raise HTTPException(status_code=400, detail="No user message found")

        # Load logs for the user's question
        logs, source_files = LogService.load_logs_for_message(last_user_msg.content)

        # Call Claude with logs
        response_text, usage_data, log_files_used = claude_service.chat(
            messages=messages,
            new_message=last_user_msg.content,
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
        logger.info(f"[PERF] ✅ Authorized log analysis completed in {total_time:.2f}s | Tokens: {usage_data['total_tokens']} | Cost: ${usage_data['total_cost']:.4f}")

        return HTMLResponse(content=assistant_html)

    except Exception as e:
        logger.error(f"Error in authorize_logs: {traceback.format_exc()}")
        error_html = render_alert('error', f"Error: {str(e)}")
        return HTMLResponse(content=error_html, status_code=500)


@router.post("/cancel-logs/{conversation_id}")
async def cancel_logs(
    conversation_id: int = Path(..., ge=1),
    db: Session = Depends(get_db_dependency)
):
    """
    User cancelled log access - respond without logs
    """
    try:
        # Get conversation
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Get the last user message
        messages = ConversationService.get_messages(db, conversation_id)
        last_user_msg = None
        for msg in reversed(messages):
            if msg.role == "user":
                last_user_msg = msg
                break

        if not last_user_msg:
            raise HTTPException(status_code=400, detail="No user message found")

        # Call Claude WITHOUT logs, but tell it the user declined
        # Prepend a system note to the user's message so Claude knows logs were declined
        message_with_context = f"[SYSTEM NOTE: The user declined to authorize log access for this request.]\n\nUser's question: {last_user_msg.content}"

        response_text, usage_data, log_files_used = claude_service.chat(
            messages=messages,
            new_message=message_with_context,
            logs={},  # No logs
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
            log_files_included=[]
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
            log_files=[]
        )

        logger.info(f"[INFO] User cancelled log access for conversation {conversation_id}")

        return HTMLResponse(content=assistant_html)

    except Exception as e:
        logger.error(f"Error in cancel_logs: {traceback.format_exc()}")
        error_html = render_alert('error', f"Error: {str(e)}")
        return HTMLResponse(content=error_html, status_code=500)

