from fastapi import APIRouter, Depends, Form, HTTPException, Request, Path
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from typing import Optional, List, Dict
import html
import traceback
import time
import logging
import os
import json
import asyncio
from jinja2 import Environment, FileSystemLoader
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.database import get_db_dependency, get_db
from app.services.conversation import ConversationService
from app.services.claude import ClaudeService
from app.services.logs import LogService
from app.services.services import ServicesService
from app.services.settings import SettingsService
from app.services.inference import InferenceService, HaikuUnavailableError, AnalysisMode
from app.exceptions import NotFoundError, ValidationError, DatabaseError
from app.logging_config import DatabaseOperationLogger
from app.utils.cost_estimation import estimate_cost_from_tokens, estimate_tokens_from_kb

router = APIRouter()
logger = logging.getLogger(__name__)

# Rate limiter instance
limiter = Limiter(key_func=get_remote_address)

claude_service = ClaudeService()
# Note: InferenceService is now created per-request with user's configured services

# Set up Jinja2 environment for components
jinja_env = Environment(loader=FileSystemLoader('templates'))

# AI description generation removed - Claude Haiku knows what these services are from training data

def render_message(
    role: str,
    content: str,
    timestamp: str,
    tokens: int = 0,
    cost: float = 0.0,
    log_files: list = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0
) -> str:
    """
    Render a single message using the message component macro

    Args:
        role: 'user' or 'assistant'
        content: Message text (already escaped for security)
        timestamp: ISO format timestamp (UTC)
        tokens: Token count (for assistant messages)
        cost: Cost in USD (for assistant messages)
        log_files: List of log files included (for assistant messages)
        input_tokens: Regular input tokens
        output_tokens: Output tokens
        cache_creation_tokens: Tokens written to cache
        cache_read_tokens: Tokens read from cache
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
        log_files=log_files or [],
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_tokens=cache_creation_tokens,
        cache_read_tokens=cache_read_tokens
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
    DEPRECATED: Use render_analysis_setup instead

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


def render_service_selector(
    available_services: list,
    default_selected: list,
    conversation_id: int,
    user_message: str,
    clarification: Optional[str] = None
) -> str:
    """
    DEPRECATED: Use render_analysis_setup instead

    Render service selector using the service_selector component macro

    Args:
        available_services: List of dicts with 'name', 'display_name', 'description'
        default_selected: List of service names to pre-select
        conversation_id: ID of the conversation
        user_message: The original user message
        clarification: Optional clarification question from inference
    """
    # Load the service selector component template
    template = jinja_env.get_template('components/service_selector.html')

    # Render the macro
    return template.module.render(
        available_services=available_services,
        default_selected=default_selected,
        conversation_id=conversation_id,
        user_message=user_message,
        clarification=clarification
    )


def render_analysis_setup(
    available_services: list,
    default_selected: list,
    conversation_id: int,
    user_message: str,
    clarification: Optional[str] = None,
    cost_estimate: Optional[dict] = None,
    show_service_grid: bool = True
) -> str:
    """
    Render unified analysis setup modal

    Args:
        available_services: List of dicts with 'name', 'display_name', 'description'
        default_selected: List of service names to pre-select
        conversation_id: ID of the conversation
        user_message: The original user message
        clarification: Optional clarification question from inference
        cost_estimate: Optional pre-calculated cost estimate dict
        show_service_grid: Whether to show service selection grid (False for authorization mode)
    """
    # Load the analysis setup component template
    template = jinja_env.get_template('components/analysis_setup.html')

    # Render the macro
    return template.module.render(
        available_services=available_services,
        default_selected=default_selected,
        conversation_id=conversation_id,
        user_message=user_message,
        clarification=clarification,
        cost_estimate=cost_estimate,
        show_service_grid=show_service_grid
    )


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


def get_available_services(db: Session) -> list:
    """
    Get list of available services for selection.

    Returns list of dicts with:
    - name: Service identifier and display name (e.g., 'jellyfin', 'radarr')
    - display_name: Capitalized version for UI (e.g., 'Jellyfin', 'Radarr')
    - description: Log source path
    """
    # Get monitored services from database
    monitored = ServicesService.get_all(db)

    services = []
    for svc in monitored:
        services.append({
            'name': svc.name,
            'display_name': svc.display_name or svc.name.capitalize(),
            'description': f"Source: {svc.log_source}"
        })

    # Add default services if none configured
    if not services:
        default_services = [
            {'name': 'jellyfin', 'display_name': 'Jellyfin', 'description': 'Docker container'},
            {'name': 'sabnzbd', 'display_name': 'SABnzbd', 'description': 'Docker container'},
            {'name': 'radarr', 'display_name': 'Radarr', 'description': 'Docker container'},
            {'name': 'sonarr', 'display_name': 'Sonarr', 'description': 'Docker container'},
            {'name': 'syslog', 'display_name': 'System', 'description': 'System logs'},
            {'name': 'nginx', 'display_name': 'Nginx', 'description': 'Web server'},
            {'name': 'docker', 'display_name': 'Docker', 'description': 'Container runtime'},
        ]
        services = default_services

    return services


def estimate_log_cost_from_inference(
    services: list,
    time_range_days: int,
    analysis_mode: AnalysisMode
) -> dict:
    """
    Estimate log loading cost based on inference results.

    Args:
        services: List of service names
        time_range_days: Number of days to load
        analysis_mode: Analysis mode (smart/focused/full)

    Returns:
        Dict with estimated_cost, estimated_tokens, source_files, total_size_kb, mode
    """
    from datetime import timedelta

    total_size_kb = 0
    source_files = []

    # Check each service's log files
    for service in services:
        for day_offset in range(time_range_days):
            date = (datetime.utcnow() - timedelta(days=day_offset)).strftime('%Y%m%d')
            log_path = LogService.get_log_file_path(service, date)

            if log_path and os.path.exists(log_path):
                size_kb = os.path.getsize(log_path) / 1024
                total_size_kb += size_kb
                source_files.append(f"{service}-{date}.log")

    # Apply empirical preprocessing factors based on actual observed behavior
    # NOTE: Preprocessing reduces size but adds structure (headers, grouping)
    # Factors derived from real-world token analysis

    # Constants for context overhead (system prompt, history, wrappers)
    CONTEXT_OVERHEAD_TOKENS = 1300  # Base overhead for all requests (tuned from real usage)

    if analysis_mode == AnalysisMode.SMART_SUMMARY:
        # Real behavior: 50% size reduction + 300 token formatting overhead
        # Preprocessing creates dense summary with pattern analysis
        processed_kb = total_size_kb * 0.5
        preprocessing_overhead = 300
    elif analysis_mode == AnalysisMode.FOCUSED:
        # Real behavior: 40% size reduction + 200 token overhead
        # Focused filtering with some structure
        processed_kb = total_size_kb * 0.6
        preprocessing_overhead = 200
    else:  # FULL_INSPECTION
        # Minimal preprocessing, just formatting
        processed_kb = total_size_kb * 1.0
        preprocessing_overhead = 150

    # Estimate tokens from processed log size
    log_tokens = estimate_tokens_from_kb(processed_kb) + preprocessing_overhead

    # Add context overhead (system prompt, conversation history, metadata)
    total_tokens = log_tokens + CONTEXT_OVERHEAD_TOKENS

    # Estimate cost from total tokens
    estimated_cost = estimate_cost_from_tokens(total_tokens)

    return {
        'estimated_cost': estimated_cost,
        'estimated_tokens': total_tokens,
        'source_files': source_files,
        'total_size_kb': processed_kb,  # Show preprocessed size, not raw
        'mode': analysis_mode.value,
        'needs_logs': bool(services)
    }


@router.post("/send-message/{conversation_id}")
@limiter.limit("10/minute")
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
    return await _process_message(
        request=request,
        conversation_id=conversation_id,
        message=message,
        db=db,
        is_new_conversation=False
    )


@router.post("/send-message-new")
@limiter.limit("10/minute")
async def send_message_new(
    request: Request,
    message: str = Form(..., min_length=1, max_length=5000),
    db: Session = Depends(get_db_dependency)
):
    """
    Create a new conversation and send the first message
    This endpoint is used when sending a message from the homescreen
    Delegates to send_message after creating the conversation
    """
    try:
        # Create a new conversation
        conversation = ConversationService.create_conversation(
            db=db,
            title="New Conversation"
        )

        logger.info(f"📝 Created new conversation {conversation.id} from homescreen message")

        # Now call the regular send_message endpoint logic inline
        # This avoids double-submit issues
        return await _process_message(
            request=request,
            conversation_id=conversation.id,
            message=message,
            db=db,
            is_new_conversation=True
        )

    except Exception as e:
        logger.error(f"Error creating conversation from homescreen: {traceback.format_exc()}")
        error_html = render_alert('error', f"Error creating conversation: {str(e)}")
        return HTMLResponse(content=error_html, status_code=500)


async def _process_message(
    request: Request,
    conversation_id: int,
    message: str,
    db: Session,
    is_new_conversation: bool = False
):
    """
    Shared logic for processing messages
    Used by both send_message and send_message_new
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
            title = message[:50] + "..." if len(message) > 50 else message
            ConversationService.update_conversation(db, conversation_id, title=title)

        # Store user message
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

        # Get conversation history for inference context
        messages = ConversationService.get_messages(db, conversation_id)

        # Get user's configured services for inference
        configured_services = ServicesService.get_enabled(db)
        available_service_names = [s.name for s in configured_services]

        # Fallback to defaults if no services configured
        if not available_service_names:
            available_service_names = ['jellyfin', 'radarr', 'sonarr', 'prowlarr', 'syslog', 'nginx', 'docker']
            logger.info(f"ℹ️ No services configured, using defaults: {available_service_names}")
        else:
            logger.info(f"✓ Using configured services: {available_service_names}")

        # Try AI-powered inference
        inference_result = None
        try:
            logger.info("🤖 Running inference to identify relevant services...")
            inference_service = InferenceService(
                available_services=available_service_names
            )
            inference_result = inference_service.analyze_intent(
                user_message=message,
                conversation_history=messages[:-1]
            )

            logger.info(
                f"✓ Inference complete: services={inference_result.services}, "
                f"confidence={inference_result.confidence:.2f}, "
                f"mode={inference_result.analysis_mode.value}"
            )

            # Check if clarification is needed
            if inference_result.needs_clarification:
                setup_html = render_analysis_setup(
                    available_services=get_available_services(db),
                    default_selected=inference_result.services,
                    conversation_id=conversation_id,
                    user_message=message,
                    clarification=inference_result.clarification_question,
                    cost_estimate=None,
                    show_service_grid=True
                )
                return HTMLResponse(content=user_html + setup_html)

            # Check for auto-escalation
            if inference_service.should_auto_escalate(messages, inference_result.confidence):
                logger.info("💡 Auto-escalation suggested")
                suggestion_html = render_alert('info',
                    'I notice we\'ve been troubleshooting this for a while. Would you like me to perform a complete log analysis?')
                inference_result.analysis_mode = AnalysisMode.FULL_INSPECTION

        except HaikuUnavailableError as e:
            logger.warning(f"⚠️  Inference unavailable: {e}")
            setup_html = render_analysis_setup(
                available_services=get_available_services(db),
                default_selected=[],
                conversation_id=conversation_id,
                user_message=message,
                clarification="Automatic service detection is currently unavailable. Please select services manually.",
                cost_estimate=None,
                show_service_grid=True
            )
            return HTMLResponse(content=user_html + setup_html)

        # Estimate log cost and show analysis setup if logs needed
        if inference_result and inference_result.services:
            cost_estimate = estimate_log_cost_from_inference(
                services=inference_result.services,
                time_range_days=inference_result.time_range_days,
                analysis_mode=inference_result.analysis_mode
            )

            logger.info(f"💰 Showing analysis setup (estimated: ${cost_estimate['estimated_cost']:.4f})")
            setup_html = render_analysis_setup(
                available_services=get_available_services(db),
                default_selected=inference_result.services,
                conversation_id=conversation_id,
                user_message=message,
                clarification=None,
                cost_estimate=cost_estimate,
                show_service_grid=True  # Allow user to modify service selection
            )
            return HTMLResponse(content=user_html + setup_html)

        # Proceed with analysis
        logs = {}
        source_files = []
        analysis_metadata = {}

        if inference_result and inference_result.services:
            logs, source_files = LogService.load_logs_for_message(
                message,
                days_back=inference_result.time_range_days,
                services_override=inference_result.services
            )

            analysis_metadata = {
                'files_analyzed': source_files,
                'mode': inference_result.analysis_mode.value,
                'services': inference_result.services,
                'time_range': f"{inference_result.time_range_days} day{'s' if inference_result.time_range_days > 1 else ''}",
                'inference_confidence': inference_result.confidence,
                'preprocessing_applied': inference_result.analysis_mode != AnalysisMode.FULL_INSPECTION
            }

        # Get conversation messages for context
        messages = ConversationService.get_messages(db, conversation_id)

        # Call Claude (with database session for user context)
        response_text, usage_data, log_files_used = claude_service.chat(
            db=db,
            messages=messages[:-1],
            new_message=message,
            logs=logs,
            summary=conversation.summary,
            log_metadata=analysis_metadata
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
            cache_creation_input_tokens=usage_data.get('cache_creation_input_tokens', 0),
            cache_read_input_tokens=usage_data.get('cache_read_input_tokens', 0),
            cost=usage_data['total_cost'],
            log_files_included=log_files_used,
            analysis_metadata=analysis_metadata if analysis_metadata else None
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
            log_files=log_files_used,
            input_tokens=assistant_message_obj.input_tokens,
            output_tokens=assistant_message_obj.output_tokens,
            cache_creation_tokens=assistant_message_obj.cache_creation_input_tokens,
            cache_read_tokens=assistant_message_obj.cache_read_input_tokens
        )

        # Log completion
        total_time = time.time() - request_start_time
        logger.info(f"[PERF] ✅ Request completed in {total_time:.2f}s | Tokens: {usage_data['total_tokens']} | Cost: ${usage_data['total_cost']:.4f}")

        # If this was from homescreen, add script to update URL and form
        if is_new_conversation:
            url_update_script = f"""
            <script>
                // Update URL to reflect new conversation
                window.history.pushState({{}}, '', '/?conversation_id={conversation_id}');

                // Update form action for future messages
                const form = document.getElementById('message-form');
                form.setAttribute('hx-post', '/html/send-message/{conversation_id}');

                // Sync AppState
                AppState.syncUI();

                // Refresh sidebar to show new conversation
                htmx.trigger('body', 'refreshSidebar');
            </script>
            """
            return HTMLResponse(content=user_html + assistant_html + url_update_script)

        return HTMLResponse(content=user_html + assistant_html)

    except Exception as e:
        logger.error(f"Error in _process_message: {traceback.format_exc()}")
        error_html = render_alert('error', f"Error: {str(e)}")
        return HTMLResponse(content=error_html, status_code=500)


@router.get("/conversations-list")
async def get_conversations_list(db: Session = Depends(get_db_dependency)):
    """
    Return HTML for the conversations sidebar
    Only shows conversations with at least one message (no empty conversations)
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
        # Filter out conversations with no messages
        active_with_messages = []
        for conv in active_convs:
            messages = ConversationService.get_messages(db, conv.id)
            if len(messages) > 0:  # Only include conversations with at least one message
                active_with_messages.append((conv, len(messages)))

        if active_with_messages:
            html_content += '<div class="mb-4"><h3 class="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2 px-2">Active</h3>'

            # Load conversation_item component
            conv_template = jinja_env.get_template('components/conversation_item.html')

            for conv, msg_count in active_with_messages:
                # Render conversation item using component
                html_content += conv_template.module.render(
                    conversation=conv,
                    message_count=msg_count,
                    is_archived=False
                )

            html_content += '</div>'

        # Archived conversations section
        # Filter out conversations with no messages
        archived_with_messages = []
        for conv in archived_convs:
            messages = ConversationService.get_messages(db, conv.id)
            if len(messages) > 0:  # Only include conversations with at least one message
                archived_with_messages.append((conv, len(messages)))

        if archived_with_messages:
            html_content += '<div class="mb-4"><h3 class="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2 px-2">📦 Archived</h3>'

            # Load conversation_item component (reuse from above if in same request)
            conv_template = jinja_env.get_template('components/conversation_item.html')

            for conv, msg_count in archived_with_messages:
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
            log_files=log_files,
            input_tokens=msg.input_tokens,
            output_tokens=msg.output_tokens,
            cache_creation_tokens=msg.cache_creation_input_tokens,
            cache_read_tokens=msg.cache_read_input_tokens
        )

    return HTMLResponse(content=html if html else '<div class="text-gray-400 text-center py-8">No messages yet</div>')


@router.get("/new-conversation")
@limiter.limit("6/minute")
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
@limiter.limit("10/minute")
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

        # Call Claude with logs (with database session for user context)
        response_text, usage_data, log_files_used = claude_service.chat(
            db=db,
            messages=messages[:-1],  # Exclude the last user message (passed as new_message)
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
            cache_creation_input_tokens=usage_data.get('cache_creation_input_tokens', 0),
            cache_read_input_tokens=usage_data.get('cache_read_input_tokens', 0),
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
            log_files=log_files_used,
            input_tokens=assistant_message_obj.input_tokens,
            output_tokens=assistant_message_obj.output_tokens,
            cache_creation_tokens=assistant_message_obj.cache_creation_input_tokens,
            cache_read_tokens=assistant_message_obj.cache_read_input_tokens
        )

        # Log completion
        total_time = time.time() - request_start_time
        logger.info(f"[PERF] ✅ Authorized log analysis completed in {total_time:.2f}s | Tokens: {usage_data['total_tokens']} | Cost: ${usage_data['total_cost']:.4f}")

        # Remove analysis setup modal with out-of-band swap
        modal_removal = f'<div id="analysis-setup-{conversation_id}" hx-swap-oob="true"></div>'

        return HTMLResponse(content=assistant_html + modal_removal)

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
            db=db,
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
            cache_creation_input_tokens=usage_data.get('cache_creation_input_tokens', 0),
            cache_read_input_tokens=usage_data.get('cache_read_input_tokens', 0),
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
            log_files=[],
            input_tokens=assistant_message_obj.input_tokens,
            output_tokens=assistant_message_obj.output_tokens,
            cache_creation_tokens=assistant_message_obj.cache_creation_input_tokens,
            cache_read_tokens=assistant_message_obj.cache_read_input_tokens
        )

        logger.info(f"[INFO] User cancelled log access for conversation {conversation_id}")

        # Remove analysis setup modal with out-of-band swap
        modal_removal = f'<div id="analysis-setup-{conversation_id}" hx-swap-oob="true"></div>'

        return HTMLResponse(content=assistant_html + modal_removal)

    except Exception as e:
        logger.error(f"Error in cancel_logs: {traceback.format_exc()}")
        error_html = render_alert('error', f"Error: {str(e)}")
        return HTMLResponse(content=error_html, status_code=500)


@router.post("/analyze-with-selection/{conversation_id}")
async def analyze_with_selection(
    request: Request,
    conversation_id: int = Path(..., ge=1),
    services: List[str] = Form(...),
    time_range: int = Form(...),
    analysis_mode: str = Form(...),
    user_message: str = Form(...),
    clarification_response: Optional[str] = Form(None),
    db: Session = Depends(get_db_dependency)
):
    """
    Analyze logs with manually selected services (fallback when inference fails or user overrides).

    Args:
        services: List of selected service names
        time_range: Number of days to analyze
        analysis_mode: "smart", "focused", or "full"
        user_message: Original user message
        clarification_response: Optional additional context from user
    """
    request_start_time = time.time()

    try:
        # Validate conversation
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Get conversation history
        messages = ConversationService.get_messages(db, conversation_id)

        # Parse analysis mode
        try:
            mode = AnalysisMode(analysis_mode)
        except ValueError:
            mode = AnalysisMode.SMART_SUMMARY

        logger.info(
            f"📋 Manual selection: services={services}, "
            f"time_range={time_range}d, mode={mode.value}"
        )

        # Estimate cost for confirmation
        cost_estimate = estimate_log_cost_from_inference(
            services=services,
            time_range_days=time_range,
            analysis_mode=mode
        )

        # Require authorization for significant cost (>$0.05)
        if cost_estimate['estimated_cost'] > 0.05:
            logger.info(f"💰 Cost ${cost_estimate['estimated_cost']:.4f} requires confirmation")
            setup_html = render_analysis_setup(
                available_services=get_available_services(db),
                default_selected=services,
                conversation_id=conversation_id,
                user_message=user_message,
                clarification=f"This analysis will cost approximately ${cost_estimate['estimated_cost']:.4f}. Please confirm to proceed.",
                cost_estimate=cost_estimate,
                show_service_grid=False  # Don't allow changing services in confirmation step
            )
            return HTMLResponse(content=setup_html)

        # Handle clarification response if provided
        effective_message = user_message
        clarification_html = ""

        if clarification_response and clarification_response.strip():
            # Append to effective message for Claude
            effective_message = f"{user_message}\n\n[Additional context from user]: {clarification_response.strip()}"
            logger.info(f"📝 User provided clarification: {clarification_response[:100]}...")

            # Store clarification as a user message in the database
            clarification_message_obj = ConversationService.add_message(
                db=db,
                conversation_id=conversation_id,
                role="user",
                content=clarification_response.strip(),
                tokens_used=0,
                cost=0.0
            )

            # Render clarification as user message HTML
            clarification_html = render_message(
                role="user",
                content=clarification_message_obj.content,
                timestamp=clarification_message_obj.timestamp
            )

        # Load logs with selected services
        logs, source_files = LogService.load_logs_for_message(
            user_message=effective_message,
            days_back=time_range,
            services_override=services
        )

        # Build analysis metadata
        analysis_metadata = {
            'files_analyzed': source_files,
            'mode': mode.value,
            'services': services,
            'time_range': f"{time_range} day{'s' if time_range > 1 else ''}",
            'manual_selection': True,  # Flag that this was manually selected
            'preprocessing_applied': mode != AnalysisMode.FULL_INSPECTION
        }

        # Call Claude with metadata (with database session for user context)
        response_text, usage_data, log_files_used = claude_service.chat(
            db=db,
            messages=messages,
            new_message=effective_message,  # Use message with clarification if provided
            logs=logs,
            summary=conversation.summary,
            log_metadata=analysis_metadata
        )

        # Store assistant response with metadata
        assistant_message_obj = ConversationService.add_message(
            db=db,
            conversation_id=conversation_id,
            role="assistant",
            content=response_text,
            tokens_used=usage_data['total_tokens'],
            input_tokens=usage_data['input_tokens'],
            output_tokens=usage_data['output_tokens'],
            cache_creation_input_tokens=usage_data.get('cache_creation_input_tokens', 0),
            cache_read_input_tokens=usage_data.get('cache_read_input_tokens', 0),
            cost=usage_data['total_cost'],
            log_files_included=log_files_used,
            analysis_metadata=analysis_metadata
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
            log_files=log_files_used,
            input_tokens=assistant_message_obj.input_tokens,
            output_tokens=assistant_message_obj.output_tokens,
            cache_creation_tokens=assistant_message_obj.cache_creation_input_tokens,
            cache_read_tokens=assistant_message_obj.cache_read_input_tokens
        )

        # Log completion
        total_time = time.time() - request_start_time
        logger.info(
            f"[PERF] ✅ Manual selection analysis completed in {total_time:.2f}s | "
            f"Tokens: {usage_data['total_tokens']} | Cost: ${usage_data['total_cost']:.4f}"
        )

        # Remove analysis setup modal with out-of-band swap
        modal_removal = f'<div id="analysis-setup-{conversation_id}" hx-swap-oob="true"></div>'

        # Return clarification (if any) + assistant response + modal removal
        return HTMLResponse(content=clarification_html + assistant_html + modal_removal)

    except Exception as e:
        logger.error(f"Error in analyze_with_selection: {traceback.format_exc()}")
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
    log_source: str = Form(..., min_length=1, max_length=500),
    enabled: bool = Form(False),
    db: Session = Depends(get_db_dependency)
):
    """
    Add a new custom service.

    Args:
        request: FastAPI request (for rate limiting)
        name: Service name (alphanumeric, dash, underscore only) - also used as display name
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

        # Auto-generate display_name from name (capitalize each word)
        display_name = name.replace('_', ' ').replace('-', ' ').title()

        with DatabaseOperationLogger("create_service", {"name": name, "display_name": display_name}):
            service = ServicesService.create(
                db=db,
                name=name,
                display_name=display_name,
                log_source=log_source,
                enabled=enabled
            )

        # AI description generation removed - not needed

        # Return new service item HTML
        template = jinja_env.get_template('components/service_item.html')
        html_content = template.module.render_service_item(
            service=service,
            log_metadata=None,
            has_logs=False
        )

        return HTMLResponse(content=html_content)

    except IntegrityError as e:
        raise ValidationError(field="name", message=f'Service "{name}" already exists')
    except ValueError as e:
        raise ValidationError(field="log_source", message=str(e))
    except Exception as e:
        logger.error(f"Unexpected error in add_service: {traceback.format_exc()}")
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
            response_html = f'''
            <div class="mt-3 p-3 bg-green-900 bg-opacity-20 border border-green-700 rounded-lg">
                <div class="flex items-start space-x-2">
                    <svg class="w-5 h-5 text-green-400 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path>
                    </svg>
                    <div class="flex-1 min-w-0">
                        <div class="text-sm font-medium text-green-300">{html.escape(result['message'])}</div>
                        <div class="mt-2 text-xs text-gray-400">
                            <div><strong>Available files:</strong></div>
                            <ul class="list-disc list-inside ml-2 mt-1">
                                {''.join(f'<li>{html.escape(f)}</li>' for f in result['log_files'][:3])}
                            </ul>
                        </div>
                        {('<div class="mt-2 text-xs text-gray-400"><strong>Sample (first 3 lines):</strong><div class="mt-1 p-2 bg-gray-800 rounded text-xs space-y-1">' + ''.join(f'<div class="truncate">{html.escape(line)}</div>' for line in result["sample_lines"][:3]) + '</div></div>') if result['sample_lines'] else ''}
                    </div>
                </div>
            </div>
            '''
        else:
            response_html = f'''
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

        return HTMLResponse(content=response_html)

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
    log_source: str = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Update a service (only log source can be changed - name and display_name are derived from service name).
    """
    try:
        # Update the service (display_name stays the same, derived from name)
        service = ServicesService.update(
            db,
            name=name,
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


@router.get("/settings/ai-provider")
async def get_ai_provider_settings(db: Session = Depends(get_db_dependency)):
    """
    Get AI provider settings (API key and model)
    """
    try:
        api_key = SettingsService.get_api_key(db)
        model = SettingsService.get_model(db)

        # Mask API key for security (show only first/last 4 chars)
        masked_key = ""
        if api_key:
            if len(api_key) > 12:
                masked_key = f"{api_key[:7]}...{api_key[-4:]}"
            else:
                masked_key = "***"

        return {
            "api_key_configured": bool(api_key),
            "api_key_masked": masked_key,
            "model": model,
            "using_env_fallback": not bool(api_key)
        }

    except Exception as e:
        logger.error(f"Error getting AI provider settings: {traceback.format_exc()}")
        raise


@router.post("/settings/ai-provider")
@limiter.limit("10/minute")
async def save_ai_provider_settings(
    request: Request,
    api_key: str = Form(...),
    db: Session = Depends(get_db_dependency)
):
    """
    Save AI provider settings (API key)
    """
    try:
        # Validate API key is not empty
        if not api_key or api_key.strip() == "":
            return JSONResponse(
                content={"success": False, "message": "API key cannot be empty"},
                status_code=400
            )

        # Validate API key format (basic check)
        if not api_key.startswith("sk-ant-"):
            return JSONResponse(
                content={"success": False, "message": "Invalid API key format. Anthropic keys start with 'sk-ant-'"},
                status_code=400
            )

        # Save to database
        SettingsService.set_api_key(db, api_key.strip())

        logger.info("API key updated successfully")
        return JSONResponse(
            content={"success": True, "message": "API key saved successfully"},
            status_code=200
        )

    except Exception as e:
        logger.error(f"Error saving AI provider settings: {traceback.format_exc()}")
        return JSONResponse(
            content={"success": False, "message": str(e)},
            status_code=500
        )


@router.post("/settings/ai-provider/test")
@limiter.limit("5/minute")
async def test_ai_provider_connection(
    request: Request,
    api_key: Optional[str] = Form(None),
    db: Session = Depends(get_db_dependency)
):
    """
    Test API key connection.
    If no API key provided, tests the currently configured key from database.
    """
    try:
        # If no API key provided in form, get from database
        key_to_test = api_key
        if not key_to_test:
            key_to_test = SettingsService.get_api_key(db)
            if not key_to_test:
                return JSONResponse(
                    content={
                        "success": False,
                        "message": "No API key configured. Please enter an API key first."
                    },
                    status_code=400
                )

        # Validate the API key
        result = await SettingsService.validate_api_key(key_to_test)

        if result['valid']:
            return JSONResponse(
                content={
                    "success": True,
                    "message": result['message'],
                    "model": result.get('model', 'claude-sonnet-4-5-20250929')
                },
                status_code=200
            )
        else:
            return JSONResponse(
                content={
                    "success": False,
                    "message": result['message']
                },
                status_code=400
            )

    except Exception as e:
        logger.error(f"Error testing AI provider connection: {traceback.format_exc()}")
        return JSONResponse(
            content={
                "success": False,
                "message": f"Connection test failed: {str(e)}"
            },
            status_code=500
        )


