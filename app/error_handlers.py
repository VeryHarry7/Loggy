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
from slowapi.errors import RateLimitExceeded

from app.exceptions import LoggyError

logger = logging.getLogger(__name__)


def is_htmx_request(request: Request) -> bool:
    """Check if the request is from HTMX."""
    return request.headers.get("HX-Request") == "true"


def wants_html(request: Request) -> bool:
    """Check if the request wants HTML response (HTMX or browser)."""
    # HTMX requests
    if request.headers.get("HX-Request") == "true":
        return True

    # Browser requests (check Accept header)
    accept = request.headers.get("Accept", "")
    return "text/html" in accept or "*/*" in accept


def render_error_html(
    title: str,
    message: str,
    status_code: int,
    details: str = None,
    show_retry: bool = True
) -> str:
    """
    Render an error message as HTML fragment for HTMX responses.

    Args:
        title: Error title (e.g., "Connection Error")
        message: User-friendly error message
        status_code: HTTP status code
        details: Optional technical details
        show_retry: Whether to show a retry button

    Returns:
        HTML string with error message (fragment only)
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


def render_error_page(
    title: str,
    message: str,
    status_code: int,
    details: str = None
) -> str:
    """
    Render a full HTML error page for browser requests.

    Args:
        title: Error title
        message: User-friendly error message
        status_code: HTTP status code
        details: Optional technical details

    Returns:
        Complete HTML page with error
    """
    error_fragment = render_error_html(title, message, status_code, details, show_retry=True)

    return f"""
    <!DOCTYPE html>
    <html class="dark">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{title} - Loggy</title>
        <script src="https://cdn.tailwindcss.com"></script>
        <style>
            .fade-in {{ animation: fadeIn 0.3s ease-in; }}
            @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
        </style>
    </head>
    <body class="bg-gray-900 text-gray-100 min-h-screen flex items-center justify-center p-6">
        <div class="max-w-4xl w-full">
            <div class="text-center mb-6">
                <h1 class="text-3xl font-bold text-blue-500">Loggy</h1>
                <p class="text-gray-400 mt-2">Unraid Log Analysis</p>
            </div>
            {error_fragment}
            <div class="text-center mt-6">
                <a href="/" class="text-blue-400 hover:text-blue-300 underline">← Back to Home</a>
            </div>
        </div>
    </body>
    </html>
    """


async def loggy_error_handler(request: Request, exc: LoggyError) -> Union[JSONResponse, HTMLResponse]:
    """
    Handle custom LoggyError exceptions.

    Returns JSON for API requests, HTML for browser/HTMX requests.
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

    # HTML request (HTMX or browser)
    if wants_html(request):
        title = exc.__class__.__name__.replace("Error", " Error")

        # HTMX request - return fragment
        if is_htmx_request(request):
            error_html = render_error_html(
                title=title,
                message=exc.user_message,
                status_code=exc.status_code,
                details=str(exc.details) if exc.details else None,
                show_retry=exc.status_code >= 500
            )
        else:
            # Browser request - return full page
            error_html = render_error_page(
                title=title,
                message=exc.user_message,
                status_code=exc.status_code,
                details=str(exc.details) if exc.details else None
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

    # HTML request (HTMX or browser)
    if wants_html(request):
        if is_htmx_request(request):
            # HTMX - return fragment
            error_html = render_error_html(
                title="Validation Error",
                message=error_message,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                details=str(errors),
                show_retry=False
            )
        else:
            # Browser - return full page
            error_html = render_error_page(
                title="Validation Error",
                message=error_message,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                details=str(errors)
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

    # HTML request (HTMX or browser)
    if wants_html(request):
        title_map = {
            404: "Not Found",
            403: "Forbidden",
            401: "Unauthorized",
            400: "Bad Request",
            500: "Server Error"
        }
        title = title_map.get(exc.status_code, f"Error {exc.status_code}")

        if is_htmx_request(request):
            # HTMX - return fragment
            error_html = render_error_html(
                title=title,
                message=str(exc.detail),
                status_code=exc.status_code,
                show_retry=exc.status_code >= 500
            )
        else:
            # Browser - return full page
            error_html = render_error_page(
                title=title,
                message=str(exc.detail),
                status_code=exc.status_code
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

    # HTML request (HTMX or browser)
    if wants_html(request):
        if is_htmx_request(request):
            # HTMX - return fragment
            error_html = render_error_html(
                title="Unexpected Error",
                message="An unexpected error occurred. The development team has been notified.",
                status_code=500,
                details=f"{type(exc).__name__}: {str(exc)}",
                show_retry=True
            )
        else:
            # Browser - return full page
            error_html = render_error_page(
                title="Unexpected Error",
                message="An unexpected error occurred. The development team has been notified.",
                status_code=500,
                details=f"{type(exc).__name__}: {str(exc)}"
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


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> Union[JSONResponse, HTMLResponse]:
    """
    Handle rate limit exceeded errors.
    Returns HTML for browser/HTMX, JSON for API requests.
    """
    logger.warning(
        f"Rate limit exceeded on {request.url.path}",
        extra={
            "path": request.url.path,
            "method": request.method,
            "client_ip": request.client.host
        }
    )

    message = "You've sent too many requests. Please wait a moment and try again."
    details = "Rate limits help protect the service from abuse. Please wait a minute and try again."

    # HTML request (HTMX or browser)
    if wants_html(request):
        if is_htmx_request(request):
            # HTMX - return fragment
            error_html = render_error_html(
                title="Rate Limit Exceeded",
                message=message,
                status_code=429,
                details=details,
                show_retry=False
            )
        else:
            # Browser - return full page
            error_html = render_error_page(
                title="Rate Limit Exceeded",
                message=message,
                status_code=429,
                details=details
            )

        return HTMLResponse(content=error_html, status_code=429)

    # API request - return JSON
    return JSONResponse(
        status_code=429,
        content={
            "error": "RateLimitExceeded",
            "message": message,
            "status_code": 429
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

    # Rate limit errors (must be before catch-all)
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

    # Catch-all for unexpected errors
    app.add_exception_handler(Exception, unhandled_exception_handler)

    logger.info("Error handlers registered successfully")
