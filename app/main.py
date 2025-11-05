"""
Loggy - Unraid Log Analysis Chat Application
Main FastAPI application entry point.
"""
import logging
import os
from fastapi import FastAPI, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from contextlib import asynccontextmanager
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.database import init_db, get_db_dependency
from app.api.routes import router as api_router
from app.api.html_routes import router as html_router
from app.config import settings
from app.error_handlers import register_error_handlers
from app.logging_config import configure_logging, CorrelationIdMiddleware

# Configure structured logging
configure_logging(
    level=os.getenv("LOG_LEVEL", "INFO"),
    json_format=os.getenv("LOG_FORMAT", "json") == "json"
)

# Get logger for this module
logger = logging.getLogger("loggy.main")

# Lifespan context manager for startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    logger.info(f"✓ Database initialized at {settings.database_path}")
    yield
    # Shutdown
    logger.info("✓ Application shutting down")

app = FastAPI(
    title="Loggy - Unraid Log Chat",
    description="Chat with Claude AI about your Unraid server logs",
    version="1.0.0",
    lifespan=lifespan
)

# Configure rate limiting
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
# Rate limit error handler is registered in error_handlers.py

# Register error handlers for consistent error responses
register_error_handlers(app)

# Add correlation ID middleware for request tracing
app.add_middleware(CorrelationIdMiddleware)

# CORS configuration - SECURED
# Determine allowed origins
ALLOWED_ORIGINS = [
    "http://localhost:8181",
    "http://127.0.0.1:8181",
]

# Add server IP if available (for Unraid access)
if server_ip := os.getenv("SERVER_IP"):
    ALLOWED_ORIGINS.append(f"http://{server_ip}:8181")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "PUT"],
    allow_headers=["Content-Type", "Authorization"],
)

# Mount static files (CSS, JS)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Templates
templates = Jinja2Templates(directory="templates")

# Include API routes
app.include_router(api_router, prefix="/api")
app.include_router(html_router, prefix="/html")

# Frontend routes
@app.get("/", response_class=HTMLResponse)
async def home(request: Request, conversation_id: int = None, db: Session = Depends(get_db_dependency)):
    """Main chat interface"""
    from app.services.conversation import ConversationService
    from app.exceptions import ValidationError

    # Validate conversation_id if provided
    if conversation_id is not None:
        if conversation_id < 1:
            logger.warning(f"Invalid conversation_id {conversation_id} provided, must be >= 1")
            raise ValidationError(
                message=f"Invalid conversation ID: {conversation_id}",
                details={"conversation_id": conversation_id, "constraint": "must be >= 1"}
            )

    # Pass conversation_id to template (can be None for welcome screen)
    # Conversation will be created only when user explicitly requests it
    conversation = None
    if conversation_id:
        conversation = ConversationService.get_conversation(db, conversation_id)
        if not conversation:
            # Conversation doesn't exist - show error instead of silent redirect
            logger.warning(f"Attempted to access non-existent conversation {conversation_id}")
            from app.exceptions import NotFoundError
            raise NotFoundError(resource="Conversation", identifier=conversation_id)

    return templates.TemplateResponse("index.html", {
        "request": request,
        "conversation_id": conversation_id,
        "conversation": conversation
    })

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "database": str(settings.database_path),
        "logs_path": str(settings.logs_aggregated_path)
    }

@app.get("/api/health")
async def api_health_check():
    """Health check endpoint for Docker"""
    return {
        "status": "healthy",
        "version": "1.0.0"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
