"""
Loggy - Unraid Log Analysis Chat Application
Main FastAPI application entry point.
"""
import logging
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi import Request
from contextlib import asynccontextmanager

from app.database import init_db
from app.api.routes import router as api_router
from app.api.html_routes import router as html_router
from app.config import settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()  # Output to console
    ]
)

# Get logger for this module
logger = logging.getLogger(__name__)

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
# app.mount("/static", StaticFiles(directory="static"), name="static")

# Templates
templates = Jinja2Templates(directory="templates")

# Include API routes
app.include_router(api_router, prefix="/api")
app.include_router(html_router, prefix="/html")

# Frontend routes
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Main chat interface"""
    return templates.TemplateResponse("index.html", {"request": request})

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
