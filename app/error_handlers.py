"""
FastAPI exception handlers for consistent error responses.
Handles both JSON API responses and HTML responses for HTMX.
"""
import logging
import traceback
from typing import Union

from fastapi import Request, status
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.exceptions import LoggyError

logger = logging.getLogger(__name__)


def is_htmx_request(request: Request) -> bool:
    """Check if the request is from HTMX."""
    return request.headers.get("HX-Request") == "true"


def render_error_html(
    title: str,
    message: str,
    status_code: int,
    details: str = None,
    show_retry: bool = True
) -> str:
    """
    Render an error message as HTML for HTMX responses.

    Args:
        title: Error title (e.g., "Connection Error")
        message: User-friendly error message
        status_code: HTTP status code
        details: Optional technical details
        show_retry: Whether to show a retry button

    Returns:
        HTML string with error message
    """
    # Color scheme based on status code
    if status_code >= 500:
        bg_color = "bg-red-900"
        border_color = "border-red-700"
        text_color = "text-red-200"
        icon = "⚠️"
    elif status_code >= 400:
        bg_color = "bg-yellow-900"
        border_color = "border-yellow-700"
        text_color = "text-yellow-200"
        icon = "ℹ️"
    else:
        bg_color = "bg-blue-900"
        border_color = "border-blue-700"
        text_color = "text-blue-200"
        icon = "ℹ️"

    retry_button = ""
    if show_retry and status_code >= 500:
        retry_button = """
        <button
            onclick="location.reload()"
            class="mt-3 px-4 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded transition-colors">
            Retry
        </button>
        """

    details_section = ""
    if details:
        details_section = f"""
        <details class="mt-2">
            <summary class="cursor-pointer text-sm opacity-75 hover:opacity-100">
                Technical Details
            </summary>
            <pre class="mt-2 text-xs opacity-75 overflow-x-auto">{details}</pre>
        </details>
        """

    return f"""
    <div class="flex justify-center mb-4 fade-in">
        <div class="{bg_color} border {border_color} {text_color} px-4 py-3 rounded-lg max-w-3xl">
            <div class="flex items-start">
                <span class="text-2xl mr-3">{icon}</span>
                <div class="flex-1">
                    <strong class="font-bold">{title}</strong>
                    <p class="mt-1">{message}</p>
                    {details_section}
                    {retry_button}
                </div>
            </div>
        </div>
    </div>
    """


async def loggy_error_handler(request: Request, exc: LoggyError) -> Union[JSONResponse, HTMLResponse]:
    """
    Handle custom LoggyError exceptions.

    Returns JSON for API requests, HTML for HTMX requests.
    """
    # Log the error with full context
    logger.error(
        f"LoggyError: {exc.message}",
        extra={
            "path": request.url.path,
            "method": request.method,
            "status_code": exc.status_code,
            "details": exc.details,
            "user_message": exc.user_message
        },
        exc_info=True
    )

    # HTMX request - return HTML
    if is_htmx_request(request):
        error_html = render_error_html(
            title=exc.__class__.__name__.replace("Error", " Error"),
            message=exc.user_message,
            status_code=exc.status_code,
            details=str(exc.details) if exc.details else None,
            show_retry=exc.status_code >= 500
        )
        return HTMLResponse(content=error_html, status_code=exc.status_code)

    # API request - return JSON
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.__class__.__name__,
            "message": exc.user_message,
            "details": exc.details,
            "status_code": exc.status_code
        }
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> Union[JSONResponse, HTMLResponse]:
    """
    Handle Pydantic validation errors from FastAPI.
    """
    errors = exc.errors()
    logger.warning(
        f"Validation error on {request.url.path}",
        extra={"errors": errors, "method": request.method}
    )

    # Format validation errors
    formatted_errors = []
    for error in errors:
        field = " -> ".join(str(loc) for loc in error["loc"])
        formatted_errors.append(f"{field}: {error['msg']}")

    error_message = "Invalid request: " + "; ".join(formatted_errors)

    # HTMX request - return HTML
    if is_htmx_request(request):
        error_html = render_error_html(
            title="Validation Error",
            message=error_message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=str(errors),
            show_retry=False
        )
        return HTMLResponse(content=error_html, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)

    # API request - return JSON
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "ValidationError",
            "message": error_message,
            "details": errors
        }
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> Union[JSONResponse, HTMLResponse]:
    """
    Handle standard HTTP exceptions from Starlette/FastAPI.
    """
    logger.warning(
        f"HTTP {exc.status_code} on {request.url.path}: {exc.detail}",
        extra={"status_code": exc.status_code, "method": request.method}
    )

    # HTMX request - return HTML
    if is_htmx_request(request):
        title_map = {
            404: "Not Found",
            403: "Forbidden",
            401: "Unauthorized",
            400: "Bad Request",
            500: "Server Error"
        }
        title = title_map.get(exc.status_code, f"Error {exc.status_code}")

        error_html = render_error_html(
            title=title,
            message=str(exc.detail),
            status_code=exc.status_code,
            show_retry=exc.status_code >= 500
        )
        return HTMLResponse(content=error_html, status_code=exc.status_code)

    # API request - return JSON
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "HTTPException", "message": str(exc.detail), "status_code": exc.status_code}
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> Union[JSONResponse, HTMLResponse]:
    """
    Catch-all handler for unexpected exceptions.
    Logs full traceback and returns generic error to user.
    """
    # Log with full traceback
    logger.error(
        f"Unhandled exception on {request.url.path}",
        extra={
            "method": request.method,
            "exception_type": type(exc).__name__,
            "traceback": traceback.format_exc()
        },
        exc_info=True
    )

    # HTMX request - return HTML
    if is_htmx_request(request):
        error_html = render_error_html(
            title="Unexpected Error",
            message="An unexpected error occurred. The development team has been notified.",
            status_code=500,
            details=f"{type(exc).__name__}: {str(exc)}",
            show_retry=True
        )
        return HTMLResponse(content=error_html, status_code=500)

    # API request - return JSON
    return JSONResponse(
        status_code=500,
        content={
            "error": "InternalServerError",
            "message": "An unexpected error occurred. Please try again later.",
            "details": {"exception_type": type(exc).__name__}
        }
    )


def register_error_handlers(app):
    """
    Register all error handlers with the FastAPI application.

    Call this from main.py during application setup.
    """
    # Custom Loggy errors
    app.add_exception_handler(LoggyError, loggy_error_handler)

    # Validation errors
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    # HTTP exceptions
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)

    # Catch-all for unexpected errors
    app.add_exception_handler(Exception, unhandled_exception_handler)

    logger.info("Error handlers registered successfully")
