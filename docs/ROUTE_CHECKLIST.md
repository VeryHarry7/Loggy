# Route Development Checklist

**MANDATORY: Use this checklist for EVERY new route added to the application.**

---

## Before Writing Any Route

- [ ] Read this checklist
- [ ] Review Phase 1 documentation (`REFACTORING_PROGRESS.md`)
- [ ] Understand which exceptions to use (`app/exceptions.py`)
- [ ] Understand which loggers to use (`app/logging_config.py`)

---

## Route Implementation Checklist

### 1. Rate Limiting (Phase 1.3 - Security)

- [ ] **Add rate limiting decorator** if route modifies data or is expensive
  ```python
  @router.post("/my-route")
  @limiter.limit("5/minute")  # Adjust rate based on sensitivity
  async def my_route(request: Request, ...):  # Request parameter required!
  ```

**When to rate limit:**
- ✅ All POST/PUT/DELETE routes
- ✅ All routes that call external APIs
- ✅ All routes that query database extensively
- ❌ Simple GET routes for static content

**Rate limit guidelines:**
- User actions (send message, delete): `5/minute`
- Config changes (toggle service, update settings): `10/minute`
- Read operations (list services): `30/minute`

---

### 2. Input Validation (Phase 1.3 - Security)

- [ ] **Use FastAPI validators** on all parameters
  ```python
  from fastapi import Path, Form

  name: str = Path(..., regex="^[a-zA-Z0-9_-]+$"),  # Validate format
  message: str = Form(..., min_length=1, max_length=5000)  # Validate length
  ```

- [ ] **Validate format, length, and type**
- [ ] **Use regex for string patterns** where appropriate
- [ ] **Set min/max bounds** on integers

---

### 3. Custom Exceptions (Phase 1.1 - Error Handling)

- [ ] **Use custom exceptions** instead of manual error responses
  ```python
  from app.exceptions import NotFoundError, ValidationError, DatabaseError

  # DON'T do this:
  if not service:
      return HTMLResponse(content=render_alert('error', 'Not found'), status_code=404)

  # DO this:
  if not service:
      raise NotFoundError(resource="Service", identifier=name)
  ```

**Available exceptions:**
- `NotFoundError(resource, identifier)` - Resource not found (404)
- `ValidationError(field, message)` - Invalid input (400)
- `DatabaseError(operation, original_error)` - Database failure (500)
- `APIError(service, operation, original_error, retryable)` - External API failure (502/503)
- `RateLimitError(limit, window)` - Rate limit exceeded (429)
- `AuthorizationError(resource, action)` - Access denied (403)

---

### 4. Operation Logging (Phase 1.2 - Structured Logging)

- [ ] **Use operation loggers** for database and API calls
  ```python
  from app.logging_config import DatabaseOperationLogger, APIOperationLogger

  # Database operations:
  with DatabaseOperationLogger("create_service", {"name": name}):
      service = ServicesService.create(db, name, display_name, log_source)

  # API operations:
  with APIOperationLogger("Claude", "inference", {"message": message}) as logger:
      result = claude.analyze_intent(message)
      if retry:
          logger.record_retry(attempt=2, error="Timeout")
  ```

**When to use:**
- ✅ All database writes (create, update, delete)
- ✅ All external API calls
- ✅ Long-running operations (>1s expected)
- ❌ Simple reads or lookups

---

### 5. Error Handling Pattern (Phase 1.1 - Error Handling)

- [ ] **Use try/except with custom exceptions**
- [ ] **Let error handlers format the response**
- [ ] **Don't manually create error HTML** (error handlers do this)

```python
@router.post("/my-route")
@limiter.limit("10/minute")
async def my_route(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$"),
    db: Session = Depends(get_db_dependency)
):
    """Route description."""
    try:
        # Log the operation
        with DatabaseOperationLogger("my_operation", {"name": name}):
            # Do the work
            result = MyService.do_something(db, name)

            # Raise exceptions for errors
            if not result:
                raise NotFoundError(resource="Item", identifier=name)

        # Return success response
        return HTMLResponse(content=render_template(...))

    except NotFoundError:
        raise  # Let error handler format it
    except DatabaseError:
        raise  # Let error handler format it
    except Exception as e:
        # Log unexpected errors, then re-raise
        logger.error(f"Unexpected error in my_route: {traceback.format_exc()}")
        raise  # Error handler will show generic 500 error
```

**DON'T do manual error handling:**
```python
# ❌ BAD - Don't do this:
except Exception as e:
    logger.error(f"Error: {e}")
    return HTMLResponse(
        content=render_alert('error', str(e)),
        status_code=500
    )

# ✅ GOOD - Let error handler deal with it:
except Exception as e:
    logger.error(f"Error: {traceback.format_exc()}")
    raise
```

---

### 6. Security Checks (Phase 1.3 - Security)

- [ ] **Path traversal protection** for file operations
- [ ] **Input sanitization** for user-provided strings
- [ ] **SQL injection protection** (SQLAlchemy does this, but verify)
- [ ] **XSS protection** (Jinja2 auto-escapes, don't use `| safe`)

```python
# Path traversal protection:
import os
from app.config import settings

safe_path = os.path.abspath(os.path.join(settings.allowed_dir, user_input))
if not safe_path.startswith(settings.allowed_dir):
    raise ValidationError(field="path", message="Invalid path")
```

---

### 7. Component Usage (Phase 3 - Templates)

- [ ] **Use template components** instead of inline HTML
- [ ] **Use component macros** for reusable UI elements

```python
# Use existing components:
from templates.components import render_alert, render_service_item

# Load templates via Jinja:
template = jinja_env.get_template('components/my_component.html')
html = template.module.render_my_component(data)
```

---

### 8. Documentation

- [ ] **Add docstring** to route function
- [ ] **Describe parameters** in docstring
- [ ] **Document expected behavior**

```python
@router.post("/my-route")
@limiter.limit("10/minute")
async def my_route(
    request: Request,
    name: str = Path(..., regex="^[a-zA-Z0-9_-]+$"),
    db: Session = Depends(get_db_dependency)
):
    """
    Do something with a resource.

    Args:
        request: FastAPI request (for rate limiting)
        name: Resource name (alphanumeric, dash, underscore only)
        db: Database session

    Returns:
        HTMLResponse with result

    Raises:
        NotFoundError: If resource doesn't exist
        ValidationError: If name format invalid
        RateLimitError: If rate limit exceeded
    """
```

---

## After Writing Route

### Self-Review Checklist

- [ ] Rate limiting added?
- [ ] Input validation on all parameters?
- [ ] Using custom exceptions?
- [ ] Using operation loggers?
- [ ] Error handling follows pattern?
- [ ] Security checks for file/path operations?
- [ ] Using template components?
- [ ] Docstring added?
- [ ] Tested with invalid input?
- [ ] Tested error cases?

---

## Route Template

Copy this template for new routes:

```python
@router.post("/resource/{id}/action")
@limiter.limit("10/minute")
async def action_resource(
    request: Request,  # Required for rate limiting
    id: int = Path(..., ge=1),  # Validate: ID must be >= 1
    field: str = Form(..., min_length=1, max_length=500),  # Validate length
    db: Session = Depends(get_db_dependency)
):
    """
    Perform action on resource.

    Args:
        request: FastAPI request (for rate limiting)
        id: Resource ID
        field: User input field
        db: Database session

    Returns:
        HTMLResponse with result

    Raises:
        NotFoundError: If resource not found
        ValidationError: If input invalid
    """
    try:
        # Use operation logger for the work
        with DatabaseOperationLogger("action_resource", {"id": id, "field": field}):
            # Do the work
            result = ResourceService.perform_action(db, id, field)

            # Check for errors
            if not result:
                raise NotFoundError(resource="Resource", identifier=id)

        # Return success response using component
        template = jinja_env.get_template('components/resource_item.html')
        html = template.module.render_resource_item(result)
        return HTMLResponse(content=html)

    except NotFoundError:
        raise  # Let error handler format it
    except ValidationError:
        raise  # Let error handler format it
    except Exception as e:
        logger.error(f"Unexpected error in action_resource: {traceback.format_exc()}")
        raise  # Error handler will show generic 500 error
```

---

## Common Mistakes to Avoid

### ❌ DON'T:
```python
# 1. Manual error responses
return HTMLResponse(content=render_alert('error', 'Failed'), status_code=500)

# 2. No rate limiting on POST routes
@router.post("/important-action")
async def important_action(...):  # Missing @limiter.limit()

# 3. No input validation
name: str = Path(...)  # Missing regex/min/max validation

# 4. No operation logging
result = Service.create(db, data)  # Missing DatabaseOperationLogger

# 5. Catching exceptions but not re-raising
except Exception as e:
    logger.error(f"Error: {e}")
    # Oops, forgot to raise or return error!
```

### ✅ DO:
```python
# 1. Use custom exceptions
raise NotFoundError(resource="Resource", identifier=id)

# 2. Add rate limiting
@router.post("/important-action")
@limiter.limit("5/minute")
async def important_action(request: Request, ...):

# 3. Validate all inputs
name: str = Path(..., regex="^[a-zA-Z0-9_-]+$", max_length=100)

# 4. Log operations
with DatabaseOperationLogger("create_resource", {"name": name}):
    result = Service.create(db, name)

# 5. Re-raise exceptions
except Exception as e:
    logger.error(f"Error: {traceback.format_exc()}")
    raise  # Let error handler deal with it
```

---

## Verification Script

Run this before marking a phase complete:

```bash
# Check for missing rate limiters on POST routes
grep -n "@router.post" app/api/*.py | while read line; do
    file=$(echo $line | cut -d: -f1)
    lineno=$(echo $line | cut -d: -f2)
    next_line=$((lineno + 1))
    if ! sed -n "${next_line}p" "$file" | grep -q "@limiter.limit"; then
        echo "⚠️  Missing rate limiter: $file:$lineno"
    fi
done

# Check for manual error responses (should use exceptions)
grep -n "return HTMLResponse.*status_code=5" app/api/*.py

# Check for missing operation loggers in service calls
grep -n "Service\." app/api/*.py | grep -v "with.*Logger"
```

---

## When to Update This Checklist

- After adding new architecture patterns
- After security reviews
- After finding common mistakes
- After major refactoring phases

---

**REMEMBER: If you skip these patterns, you create technical debt that will need to be fixed later!**

**Last Updated:** November 6, 2025
