"""
Configuration management for Loggy application.
Loads environment variables and provides centralized config access.
"""
from pydantic_settings import BaseSettings
from typing import Optional
import os

class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Configuration
    # API key is now optional - can be configured via Settings UI instead
    anthropic_api_key: Optional[str] = None
    
    # Path Configuration - Now reads from environment variables!
    # Defaults work for Docker container, can be overridden for host
    database_path: str = "/app/data/conversations.db"
    logs_aggregated_path: str = "/app/logs"
    exports_path: str = "/app/exports"

    # Database Configuration
    database_max_size_gb: float = 1.0
    min_retention_days: int = 90
    log_retention_days: int = 30
    
    # Claude Configuration
    # Sonnet 4.5 (latest, released Sep 29, 2025)
    claude_model: str = "claude-sonnet-4-5-20250929"
    max_tokens: int = 4096
    context_message_limit: int = 30  # Keep last 30 messages in full
    
    # Alert Configuration (optional)
    discord_webhook_url: Optional[str] = None
    
    # Pricing (per million tokens)
    input_token_cost: float = 3.00
    output_token_cost: float = 15.00
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

# Global settings instance
settings = Settings()
