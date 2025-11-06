from fastapi import APIRouter, Depends, Form, HTTPException, Request, Path
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional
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
from app.services.services import ServicesService
from app.services.settings import SettingsService
from app.exceptions import NotFoundError, ValidationError, DatabaseError
from app.logging_config import DatabaseOperationLogger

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
            # Extract time range from user message (default 1 day if not specified)
            days_back = LogService.extract_time_range(message)
            logs, source_files = LogService.load_logs_for_message(message, days_back=days_back)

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
            input_tokens=usage_data['input_tokens'],
            output_tokens=usage_data['output_tokens'],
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
    Load all messages for a conversation with analytics
    """
    from app.exceptions import NotFoundError
    from jinja2 import Template

    # Validate conversation exists
    conversation = ConversationService.get_conversation(db, conversation_id)
    if not conversation:
        raise NotFoundError(resource="Conversation", identifier=conversation_id)

    # Get all messages
    messages = ConversationService.get_messages(db, conversation_id)

    # Build HTML
    html = ""

    # Add all messages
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
    Get usage statistics including log metadata
    """
    try:
        stats = ConversationService.get_stats(db)

        # Add log metadata to stats
        log_metadata = LogService.get_log_metadata()
        stats['log_metadata'] = log_metadata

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
        # Extract time range from user message (default 1 day if not specified)
        days_back = LogService.extract_time_range(last_user_msg.content)
        logs, source_files = LogService.load_logs_for_message(last_user_msg.content, days_back=days_back)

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
            input_tokens=usage_data['input_tokens'],
            output_tokens=usage_data['output_tokens'],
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
            input_tokens=usage_data['input_tokens'],
            output_tokens=usage_data['output_tokens'],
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


# ============================================================================
# SETTINGS ROUTES
# ============================================================================

@router.get("/settings")
async def settings_page():
    """
    Serve the settings page
    """
    try:
        with open('templates/settings.html', 'r') as f:
            html_content = f.read()
        return HTMLResponse(content=html_content)
    except Exception as e:
        logger.error(f"Error loading settings page: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Error loading settings page")


@router.get("/settings/services-list")
async def get_services_list(db: Session = Depends(get_db_dependency)):
    """
    Get list of all services with their log metadata
    Returns HTML for service items
    """
    try:
        services_with_logs = ServicesService.get_services_with_logs(db)

        # Load service item component
        template = jinja_env.get_template('components/service_item.html')

        html_parts = []
        for item in services_with_logs:
            html = template.module.render_service_item(
                service=item['service'],
                log_metadata=item['log_metadata'],
                has_logs=item['has_logs']
            )
            html_parts.append(html)

        return HTMLResponse(content='\n'.join(html_parts))

    except Exception as e:
        logger.error(f"Error getting services list: {traceback.format_exc()}")
        return HTMLResponse(
            content=render_alert('error', 'Error loading services'),
            status_code=500
        )


@router.get("/settings/unmonitored-containers")
async def get_unmonitored_containers(db: Session = Depends(get_db_dependency)):
    """
    Get running Docker containers that aren't monitored yet
    """
    try:
        unmonitored = ServicesService.get_unmonitored_containers(db)

        if not unmonitored:
            return HTMLResponse(content='')  # Empty response, no section shown

        # Build HTML for unmonitored containers
        html = '''
        <div class="bg-blue-900 bg-opacity-20 border border-blue-700 rounded-lg p-4">
            <h3 class="text-sm font-semibold text-blue-300 mb-3">
                🐳 Detected Running Containers
            </h3>
            <p class="text-xs text-gray-400 mb-3">
                These containers are running but not monitored. Click to add them.
            </p>
            <div class="space-y-2">
        '''

        for container in unmonitored:
            html += f'''
            <button
                class="w-full text-left px-4 py-3 bg-gray-700 hover:bg-gray-600 rounded-lg transition-colors"
                hx-post="/html/settings/service/quick-add"
                hx-vals='{{"name": "{container["name"]}", "display_name": "{container["suggested_display_name"]}"}}'
                hx-target="#services-list"
                hx-swap="afterbegin"
            >
                <div class="flex items-center justify-between">
                    <div>
                        <div class="text-white font-medium">{container["suggested_display_name"]}</div>
                        <div class="text-xs text-gray-400">{container["image"]}</div>
                    </div>
                    <svg class="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"></path>
                    </svg>
                </div>
            </button>
            '''

        html += '''
            </div>
        </div>
        '''

        return HTMLResponse(content=html)

    except Exception as e:
        logger.error(f"Error getting unmonitored containers: {traceback.format_exc()}")
        return HTMLResponse(content='')  # Fail silently for auto-detection


@router.post("/settings/service/toggle/{name}")
@limiter.limit("10/minute")
async def toggle_service(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$", max_length=100),
    db: Session = Depends(get_db_dependency)
):
    """
    Toggle service enabled status.

    Args:
        request: FastAPI request (for rate limiting)
        name: Service name (alphanumeric, dash, underscore only)
        db: Database session

    Returns:
        HTMLResponse with updated service item

    Raises:
        NotFoundError: If service doesn't exist
        RateLimitError: If rate limit exceeded
    """
    try:
        with DatabaseOperationLogger("toggle_service", {"service": name}):
            service = ServicesService.toggle(db, name)

            if not service:
                raise NotFoundError(resource="Service", identifier=name)

        # Get log metadata
        log_metadata = LogService.get_log_metadata(service.name).get(service.name)
        has_logs = log_metadata is not None and log_metadata.get('files', 0) > 0

        # Return updated service item
        template = jinja_env.get_template('components/service_item.html')
        html = template.module.render_service_item(
            service=service,
            log_metadata=log_metadata,
            has_logs=has_logs
        )

        return HTMLResponse(content=html)

    except NotFoundError:
        raise  # Let error handler format it
    except Exception as e:
        logger.error(f"Unexpected error in toggle_service: {traceback.format_exc()}")
        raise  # Let error handler format it


@router.post("/settings/service/add")
@limiter.limit("5/minute")
async def add_service(
    request: Request,
    name: str = Form(..., regex="^[a-zA-Z0-9_-]+$", min_length=1, max_length=100),
    display_name: str = Form(..., min_length=1, max_length=200),
    log_source: str = Form(..., min_length=1, max_length=500),
    enabled: bool = Form(False),
    db: Session = Depends(get_db_dependency)
):
    """
    Add a new custom service.

    Args:
        request: FastAPI request (for rate limiting)
        name: Service name (alphanumeric, dash, underscore only)
        display_name: Human-readable name
        log_source: Log source (will be prefixed with docker: or file:)
        enabled: Whether to enable immediately
        db: Database session

    Returns:
        HTMLResponse with new service item

    Raises:
        ValidationError: If service already exists or input invalid
        RateLimitError: If rate limit exceeded
    """
    try:
        # Format log_source based on type
        if not log_source.startswith('docker:') and not log_source.startswith('file:'):
            if '/' in log_source:
                log_source = f'file:{log_source}'
            else:
                log_source = f'docker:{log_source}'

        with DatabaseOperationLogger("create_service", {"name": name, "display_name": display_name}):
            service = ServicesService.create(
                db=db,
                name=name,
                display_name=display_name,
                log_source=log_source,
                enabled=enabled
            )

        # Return new service item HTML
        template = jinja_env.get_template('components/service_item.html')
        html = template.module.render_service_item(
            service=service,
            log_metadata=None,
            has_logs=False
        )

        return HTMLResponse(content=html)

    except IntegrityError as e:
        raise ValidationError(field="name", message=f'Service "{name}" already exists')
    except ValueError as e:
        raise ValidationError(field="log_source", message=str(e))
    except Exception as e:
        logger.error(f"Unexpected error in add_service: {traceback.format_exc()}")
        raise  # Let error handler format it


@router.post("/settings/service/quick-add")
@limiter.limit("10/minute")
async def quick_add_service(
    request: Request,
    name: str = Form(..., regex="^[a-zA-Z0-9_-]+$", min_length=1, max_length=100),
    display_name: str = Form(..., min_length=1, max_length=200),
    db: Session = Depends(get_db_dependency)
):
    """
    Quick-add a detected Docker container.

    Args:
        request: FastAPI request (for rate limiting)
        name: Container name
        display_name: Human-readable name
        db: Database session

    Returns:
        HTMLResponse with new service item or warning if already exists

    Raises:
        ValidationError: If input invalid
        RateLimitError: If rate limit exceeded
    """
    try:
        with DatabaseOperationLogger("quick_add_service", {"name": name}):
            service = ServicesService.create(
                db=db,
                name=name,
                display_name=display_name,
                log_source=f'docker:{name}',
                enabled=True  # Auto-enable detected containers
            )

        # Return new service item HTML
        template = jinja_env.get_template('components/service_item.html')
        html = template.module.render_service_item(
            service=service,
            log_metadata=None,
            has_logs=False
        )

        return HTMLResponse(content=html)

    except IntegrityError:
        # Already exists - return warning but don't fail
        return HTMLResponse(
            content=render_alert('warning', f'{display_name} is already configured'),
            status_code=200
        )
    except Exception as e:
        logger.error(f"Unexpected error in quick_add_service: {traceback.format_exc()}")
        raise  # Let error handler format it


@router.get("/settings/service/test/{name}")
@limiter.limit("10/minute")
async def test_service_connection(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$", max_length=100),
    db: Session = Depends(get_db_dependency)
):
    """
    Test log connection for a service.

    Args:
        request: FastAPI request (for rate limiting)
        name: Service name
        db: Database session

    Returns:
        HTMLResponse with test results

    Raises:
        NotFoundError: If service doesn't exist
        RateLimitError: If rate limit exceeded
    """
    try:
        # Verify service exists first
        service = ServicesService.get_by_name(db, name)
        if not service:
            raise NotFoundError(resource="Service", identifier=name)

        # Test the connection
        result = ServicesService.test_log_connection(db, name)

        if result['success']:
            html = f'''
            <div class="mt-3 p-3 bg-green-900 bg-opacity-20 border border-green-700 rounded-lg">
                <div class="flex items-start space-x-2">
                    <svg class="w-5 h-5 text-green-400 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path>
                    </svg>
                    <div class="flex-1">
                        <div class="text-sm font-medium text-green-300">{html.escape(result['message'])}</div>
                        <div class="mt-2 text-xs text-gray-400">
                            <div><strong>Available files:</strong></div>
                            <ul class="list-disc list-inside ml-2 mt-1">
                                {''.join(f'<li>{html.escape(f)}</li>' for f in result['log_files'][:3])}
                            </ul>
                        </div>
                        {f'<div class="mt-2 text-xs text-gray-400"><strong>Sample (first 3 lines):</strong><pre class="mt-1 p-2 bg-gray-800 rounded text-xs overflow-x-auto">{html.escape(chr(10).join(result["sample_lines"][:3]))}</pre></div>' if result['sample_lines'] else ''}
                    </div>
                </div>
            </div>
            '''
        else:
            html = f'''
            <div class="mt-3 p-3 bg-red-900 bg-opacity-20 border border-red-700 rounded-lg">
                <div class="flex items-start space-x-2">
                    <svg class="w-5 h-5 text-red-400 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
                    </svg>
                    <div class="flex-1">
                        <div class="text-sm font-medium text-red-300">{html.escape(result['message'])}</div>
                        <div class="mt-1 text-xs text-gray-400">
                            Make sure log aggregation is running and collecting logs for this service.
                        </div>
                    </div>
                </div>
            </div>
            '''

        return HTMLResponse(content=html)

    except NotFoundError:
        raise  # Let error handler format it
    except Exception as e:
        logger.error(f"Unexpected error in test_service_connection: {traceback.format_exc()}")
        raise  # Let error handler format it


@router.post("/settings/service/update/{name}")
@limiter.limit("10/minute")
async def update_service(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$", max_length=100),
    display_name: str = Form(...),
    log_source: str = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Update a service.
    """
    try:
        # Update the service
        service = ServicesService.update(
            db,
            name=name,
            display_name=display_name,
            log_source=log_source
        )

        # Get log metadata
        log_metadata = LogService.get_log_metadata(name)
        has_logs = log_metadata is not None and log_metadata.get('files', 0) > 0

        # Render updated service item
        template = jinja_env.get_template('components/service_item.html')
        html = template.module.render_service_item(
            service=service,
            log_metadata=log_metadata.get(name) if log_metadata else None,
            has_logs=has_logs
        )

        logger.info(f"Service updated: {name}")
        return HTMLResponse(content=html)

    except ValueError as e:
        logger.warning(f"Service not found for update: {name}")
        raise NotFoundError(resource="Service", identifier=name)
    except Exception as e:
        logger.error(f"Error updating service: {traceback.format_exc()}")
        raise


@router.delete("/settings/service/delete/{name}")
@limiter.limit("10/minute")
async def delete_service(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$", max_length=100),
    db: Session = Depends(get_db_dependency)
):
    """
    Delete a service.
    """
    try:
        deleted = ServicesService.delete(db, name)

        if not deleted:
            raise NotFoundError(resource="Service", identifier=name)

        logger.info(f"Service deleted: {name}")
        return HTMLResponse(content="", status_code=200)

    except NotFoundError:
        raise
    except Exception as e:
        logger.error(f"Error deleting service: {traceback.format_exc()}")
        raise


@router.get("/settings/context")
async def get_context(db: Session = Depends(get_db_dependency)):
    """
    Get current user context
    Returns the context as plain text to populate textarea
    """
    try:
        context = SettingsService.get_user_context(db)
        return HTMLResponse(content=context if context else "")
    except Exception as e:
        logger.error(f"Error loading context: {traceback.format_exc()}")
        return HTMLResponse(content="")


@router.post("/settings/context")
@limiter.limit("10/minute")
async def save_context(
    request: Request,
    context: str = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Save user context
    """
    try:
        # Get or create the user_context setting
        setting = SettingsService.get(db, 'user_context')

        if setting:
            # Update existing
            SettingsService.set(db, 'user_context', context)
        else:
            # Create new
            SettingsService.create(
                db,
                key='user_context',
                value=context,
                category='context',
                data_type='string',
                description='User-provided context about their server environment'
            )

        logger.info(f"User context updated ({len(context)} characters)")
        return HTMLResponse(content="", status_code=200)

    except Exception as e:
        logger.error(f"Error saving context: {traceback.format_exc()}")
        raise


@router.get("/settings/app")
async def get_app_settings(db: Session = Depends(get_db_dependency)):
    """
    Get current app settings values
    Returns JSON with current settings
    """
    try:
        settings = {
            'enable_log_preprocessing': SettingsService.get_value(db, 'enable_log_preprocessing', True),
            'max_log_size_kb': SettingsService.get_value(db, 'max_log_size_kb', 500),
            'default_days_back': SettingsService.get_value(db, 'default_days_back', 1),
            'enable_inference': SettingsService.get_value(db, 'enable_inference', False),
            'max_tokens_per_request': SettingsService.get_value(db, 'max_tokens_per_request', 100000),
            'context_message_limit': SettingsService.get_value(db, 'context_message_limit', 30),
        }

        from fastapi.responses import JSONResponse
        return JSONResponse(content=settings)
    except Exception as e:
        logger.error(f"Error loading app settings: {traceback.format_exc()}")
        return JSONResponse(content={
            'enable_log_preprocessing': True,
            'max_log_size_kb': 500,
            'default_days_back': 1,
            'enable_inference': False,
            'max_tokens_per_request': 100000,
            'context_message_limit': 30,
        })


@router.post("/settings/app")
@limiter.limit("10/minute")
async def save_app_settings(
    request: Request,
    enable_log_preprocessing: Optional[str] = Form(None),
    max_log_size_kb: int = Form(...),
    default_days_back: int = Form(...),
    enable_inference: Optional[str] = Form(None),
    max_tokens_per_request: int = Form(...),
    context_message_limit: int = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Save application settings
    """
    try:
        settings_to_save = {
            'enable_log_preprocessing': (enable_log_preprocessing == 'true', 'app', 'boolean'),
            'max_log_size_kb': (max_log_size_kb, 'app', 'integer'),
            'default_days_back': (default_days_back, 'app', 'integer'),
            'enable_inference': (enable_inference == 'true' if enable_inference else False, 'ai', 'boolean'),
            'max_tokens_per_request': (max_tokens_per_request, 'ai', 'integer'),
            'context_message_limit': (context_message_limit, 'app', 'integer'),
        }

        for key, (value, category, data_type) in settings_to_save.items():
            setting = SettingsService.get(db, key)

            if setting:
                # Update existing
                SettingsService.set(db, key, value)
            else:
                # Create new
                SettingsService.create(
                    db,
                    key=key,
                    value=value,
                    category=category,
                    data_type=data_type
                )

        logger.info(f"Application settings updated")
        return HTMLResponse(content="", status_code=200)

    except Exception as e:
        logger.error(f"Error saving app settings: {traceback.format_exc()}")
        raise

