"""
Custom exception hierarchy for Loggy application.
All exceptions provide user-friendly messages and proper HTTP status codes.
"""
from typing import Optional, Dict, Any


class LoggyError(Exception):
    """
    Base exception for all Loggy-specific errors.
    Provides user-friendly messages and HTTP status codes.
    """
    def __init__(
        self,
        message: str,
        user_message: Optional[str] = None,
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None
    ):
        """
        Initialize LoggyError.

        Args:
            message: Technical error message (for logs)
            user_message: User-friendly message (for UI)
            status_code: HTTP status code to return
            details: Additional context for debugging
        """
        super().__init__(message)
        self.message = message
        self.user_message = user_message or "An unexpected error occurred. Please try again."
        self.status_code = status_code
        self.details = details or {}


class ValidationError(LoggyError):
    """Raised when input validation fails."""
    def __init__(self, message: str, field: Optional[str] = None, **kwargs):
        super().__init__(
            message=message,
            user_message=f"Invalid input: {message}",
            status_code=400,
            details={"field": field} if field else {}
        )


class NotFoundError(LoggyError):
    """Raised when a requested resource is not found."""
    def __init__(self, resource: str, identifier: Any, **kwargs):
        super().__init__(
            message=f"{resource} with ID {identifier} not found",
            user_message=f"The requested {resource.lower()} could not be found.",
            status_code=404,
            details={"resource": resource, "id": identifier}
        )


class DatabaseError(LoggyError):
    """Raised when database operations fail."""
    def __init__(self, operation: str, original_error: Optional[Exception] = None, **kwargs):
        message = f"Database {operation} failed"
        if original_error:
            message += f": {str(original_error)}"

        super().__init__(
            message=message,
            user_message="A database error occurred. Please try again later.",
            status_code=500,
            details={"operation": operation, "original_error": str(original_error) if original_error else None}
        )


class APIError(LoggyError):
    """Raised when external API calls fail (e.g., Claude API)."""
    def __init__(
        self,
        service: str,
        operation: str,
        original_error: Optional[Exception] = None,
        retryable: bool = True,
        **kwargs
    ):
        message = f"{service} API {operation} failed"
        if original_error:
            message += f": {str(original_error)}"

        user_message = (
            f"Unable to connect to {service}. " +
            ("Please try again." if retryable else "Please contact support.")
        )

        super().__init__(
            message=message,
            user_message=user_message,
            status_code=502 if retryable else 503,
            details={
                "service": service,
                "operation": operation,
                "retryable": retryable,
                "original_error": str(original_error) if original_error else None
            }
        )


class RateLimitError(LoggyError):
    """Raised when rate limits are exceeded."""
    def __init__(self, resource: str, limit: int, window: str, **kwargs):
        super().__init__(
            message=f"Rate limit exceeded for {resource}: {limit} per {window}",
            user_message=f"You've sent too many requests. Please wait a moment and try again.",
            status_code=429,
            details={"resource": resource, "limit": limit, "window": window}
        )


class ConfigurationError(LoggyError):
    """Raised when application configuration is invalid."""
    def __init__(self, setting: str, issue: str, **kwargs):
        super().__init__(
            message=f"Invalid configuration for {setting}: {issue}",
            user_message="The application is misconfigured. Please contact support.",
            status_code=500,
            details={"setting": setting, "issue": issue}
        )


class AuthorizationError(LoggyError):
    """Raised when log access authorization is required or denied."""
    def __init__(self, reason: str, **kwargs):
        super().__init__(
            message=f"Log authorization required: {reason}",
            user_message="Authorization is required to access sensitive logs.",
            status_code=403,
            details={"reason": reason}
        )


class ServiceUnavailableError(LoggyError):
    """Raised when a service is temporarily unavailable (circuit breaker)."""
    def __init__(self, service: str, reason: str = "Service is temporarily unavailable", **kwargs):
        super().__init__(
            message=f"{service} unavailable: {reason}",
            user_message=f"{service} is temporarily unavailable. Please try again in a few minutes.",
            status_code=503,
            details={"service": service, "reason": reason}
        )


class ConversationError(LoggyError):
    """Raised when conversation operations fail."""
    def __init__(self, operation: str, reason: str, **kwargs):
        super().__init__(
            message=f"Conversation {operation} failed: {reason}",
            user_message=f"Unable to {operation} conversation. {reason}",
            status_code=400,
            details={"operation": operation, "reason": reason}
        )


class LogProcessingError(LoggyError):
    """Raised when log file processing fails."""
    def __init__(self, log_file: str, reason: str, **kwargs):
        super().__init__(
            message=f"Failed to process log file {log_file}: {reason}",
            user_message=f"Unable to process log file. {reason}",
            status_code=500,
            details={"log_file": log_file, "reason": reason}
        )
