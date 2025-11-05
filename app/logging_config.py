"""
Structured logging configuration for Loggy.
Provides JSON logging, correlation IDs, and request tracing.
"""
import logging
import json
import time
import uuid
from typing import Optional
from contextvars import ContextVar
from datetime import datetime

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

# Context variable for correlation ID (persists across async calls)
correlation_id_var: ContextVar[Optional[str]] = ContextVar('correlation_id', default=None)


class StructuredFormatter(logging.Formatter):
    """
    JSON formatter for structured logging.
    Outputs logs in JSON format for easy parsing and analysis.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        # Base log data
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Add correlation ID if available
        correlation_id = correlation_id_var.get()
        if correlation_id:
            log_data["correlation_id"] = correlation_id

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        # Add extra fields from the log record
        if hasattr(record, 'extra_data'):
            log_data.update(record.extra_data)

        return json.dumps(log_data)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware to generate and inject correlation IDs for request tracing.
    Each request gets a unique ID that persists throughout the request lifecycle.
    """

    async def dispatch(self, request: Request, call_next):
        """Process request with correlation ID."""
        # Generate or use existing correlation ID
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        correlation_id_var.set(correlation_id)

        # Add to request state for easy access
        request.state.correlation_id = correlation_id

        # Time the request
        start_time = time.time()

        # Process request
        try:
            response: Response = await call_next(request)

            # Calculate duration
            duration_ms = (time.time() - start_time) * 1000

            # Add correlation ID to response headers
            response.headers["X-Correlation-ID"] = correlation_id

            # Log request completion
            logger = logging.getLogger("loggy.requests")
            logger.info(
                f"{request.method} {request.url.path} - {response.status_code}",
                extra={
                    "extra_data": {
                        "method": request.method,
                        "path": request.url.path,
                        "query": str(request.url.query) if request.url.query else None,
                        "status_code": response.status_code,
                        "duration_ms": round(duration_ms, 2),
                        "client_ip": request.client.host if request.client else None,
                        "user_agent": request.headers.get("User-Agent"),
                        "htmx_request": request.headers.get("HX-Request") == "true"
                    }
                }
            )

            return response

        except Exception as e:
            # Log error
            duration_ms = (time.time() - start_time) * 1000
            logger = logging.getLogger("loggy.requests")
            logger.error(
                f"{request.method} {request.url.path} - ERROR",
                extra={
                    "extra_data": {
                        "method": request.method,
                        "path": request.url.path,
                        "duration_ms": round(duration_ms, 2),
                        "error": str(e),
                        "error_type": type(e).__name__
                    }
                },
                exc_info=True
            )
            raise


def get_correlation_id() -> Optional[str]:
    """Get the current request's correlation ID."""
    return correlation_id_var.get()


def configure_logging(level: str = "INFO", json_format: bool = True):
    """
    Configure application-wide logging.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        json_format: If True, use JSON format. If False, use plain text.
    """
    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))

    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Create console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, level.upper()))

    # Set formatter
    if json_format:
        formatter = StructuredFormatter()
    else:
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )

    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Configure specific loggers

    # Quiet down uvicorn access logs (we have our own middleware logging)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    # Quiet down SQLAlchemy (can be verbose)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    # Create app-specific loggers
    app_logger = logging.getLogger("loggy")
    app_logger.setLevel(getattr(logging, level.upper()))

    requests_logger = logging.getLogger("loggy.requests")
    requests_logger.setLevel(logging.INFO)

    db_logger = logging.getLogger("loggy.database")
    db_logger.setLevel(logging.INFO)

    api_logger = logging.getLogger("loggy.api")
    api_logger.setLevel(logging.INFO)

    logging.info("Structured logging configured", extra={"extra_data": {"level": level, "json_format": json_format}})


class DatabaseOperationLogger:
    """
    Context manager for logging database operations.
    Tracks duration and logs success/failure.
    """

    def __init__(self, operation: str, details: dict = None):
        """
        Initialize database operation logger.

        Args:
            operation: Name of the operation (e.g., "create_conversation")
            details: Additional context about the operation
        """
        self.operation = operation
        self.details = details or {}
        self.logger = logging.getLogger("loggy.database")
        self.start_time = None

    def __enter__(self):
        """Start timing the operation."""
        self.start_time = time.time()
        self.logger.debug(
            f"Database operation started: {self.operation}",
            extra={"extra_data": {"operation": self.operation, **self.details}}
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Log operation completion."""
        duration_ms = (time.time() - self.start_time) * 1000

        if exc_type is None:
            # Success
            self.logger.info(
                f"Database operation completed: {self.operation}",
                extra={
                    "extra_data": {
                        "operation": self.operation,
                        "duration_ms": round(duration_ms, 2),
                        "status": "success",
                        **self.details
                    }
                }
            )
        else:
            # Error
            self.logger.error(
                f"Database operation failed: {self.operation}",
                extra={
                    "extra_data": {
                        "operation": self.operation,
                        "duration_ms": round(duration_ms, 2),
                        "status": "error",
                        "error": str(exc_val),
                        "error_type": exc_type.__name__,
                        **self.details
                    }
                },
                exc_info=True
            )

        # Don't suppress exceptions
        return False


class APIOperationLogger:
    """
    Context manager for logging external API calls.
    Tracks duration, retries, and logs success/failure.
    """

    def __init__(self, service: str, operation: str, details: dict = None):
        """
        Initialize API operation logger.

        Args:
            service: Name of the service (e.g., "Claude API")
            operation: Operation being performed (e.g., "send_message")
            details: Additional context
        """
        self.service = service
        self.operation = operation
        self.details = details or {}
        self.logger = logging.getLogger("loggy.api")
        self.start_time = None
        self.retry_count = 0

    def __enter__(self):
        """Start timing the operation."""
        self.start_time = time.time()
        self.logger.debug(
            f"{self.service} operation started: {self.operation}",
            extra={
                "extra_data": {
                    "service": self.service,
                    "operation": self.operation,
                    **self.details
                }
            }
        )
        return self

    def record_retry(self, attempt: int, error: str):
        """Record a retry attempt."""
        self.retry_count = attempt
        self.logger.warning(
            f"{self.service} retry attempt {attempt} for {self.operation}",
            extra={
                "extra_data": {
                    "service": self.service,
                    "operation": self.operation,
                    "retry_attempt": attempt,
                    "error": error,
                    **self.details
                }
            }
        )

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Log operation completion."""
        duration_ms = (time.time() - self.start_time) * 1000

        if exc_type is None:
            # Success
            log_data = {
                "service": self.service,
                "operation": self.operation,
                "duration_ms": round(duration_ms, 2),
                "status": "success",
                **self.details
            }
            if self.retry_count > 0:
                log_data["retries"] = self.retry_count

            self.logger.info(
                f"{self.service} operation completed: {self.operation}",
                extra={"extra_data": log_data}
            )
        else:
            # Error
            self.logger.error(
                f"{self.service} operation failed: {self.operation}",
                extra={
                    "extra_data": {
                        "service": self.service,
                        "operation": self.operation,
                        "duration_ms": round(duration_ms, 2),
                        "status": "error",
                        "error": str(exc_val),
                        "error_type": exc_type.__name__,
                        "retries": self.retry_count,
                        **self.details
                    }
                },
                exc_info=True
            )

        # Don't suppress exceptions
        return False
