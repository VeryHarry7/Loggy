# Loggy Changelog

## [2.0.0] - 2026-12-29

A rebuild. [docs/REVIEW.md](docs/REVIEW.md) has the reasons.

### Added
- Built-in log collection from Docker, syslog and log files, including stopped containers
- Answers that stream in, from Claude searching the logs over several steps
- Log search that works without AI
- Masking of passwords, tokens and API keys before a line is stored
- Optional password and a spending limit per question
- Unraid template, automated tests, and a published image

### Changed
- Uses Claude Sonnet 5.6 by default, with Opus 5.6 and Haiku 5.5 as choices
- Old databases are backed up and upgraded at the first start, and doubled costs are corrected

### Removed
- The scheduled collection scripts
- The approval step before logs are sent. Source switches and the spending limit replace it

## [Unreleased] - 2025-11-08

### Added - UI-Based API Key Management
- **AI Provider Settings UI**: New Settings tab for managing Anthropic API configuration
  - Visual API key input with show/hide toggle
  - Real-time API key validation with test connection button
  - Masked key display (e.g., `sk-ant-...AAA`) when configured
  - Current model display (Claude Sonnet 4.5)
  - Green status indicator when key is configured
  - Auto-loads settings on page load/refresh
  - Location: `templates/settings.html` (AI Provider tab)

- **Database-Based API Key Storage**:
  - API keys now stored in Settings database table
  - New methods: `SettingsService.get_api_key()`, `SettingsService.set_api_key()`
  - Validation method: `SettingsService.validate_api_key()` with test API call
  - Model configuration: `SettingsService.get_model()`, `SettingsService.set_model()`
  - Plain text storage (same security model as .env)
  - Location: `app/services/settings.py:214-278`

- **API Routes for Settings Management**:
  - `GET /html/settings/ai-provider` - Retrieve masked API key and model
  - `POST /html/settings/ai-provider` - Save API key with validation
  - `POST /html/settings/ai-provider/test` - Test connection with current/new key
  - Rate limiting: 10/min for save, 5/min for test
  - Location: `app/api/html_routes.py:1638-1741`

### Changed - API Key Configuration
- **Optional Environment Variable**: API key no longer required in `.env`
  - `config.py`: Changed `anthropic_api_key` from required to `Optional[str]`
  - Enables pure UI-based configuration workflow
  - Environment variable still supported as fallback
  - Location: `app/config.py:14`

- **ClaudeService Refactored**:
  - Database-first fallback strategy: DB → Environment → Error
  - New method: `ClaudeService.get_api_key_from_db_or_env()`
  - New factory: `ClaudeService.create_with_db_key()`
  - Logs API key source (database vs environment)
  - Location: `app/services/claude.py:37-80`

- **Model Configuration Updated**:
  - Default model: `claude-sonnet-4-5-20250929` (Sonnet 4.5, released Sep 29, 2025)
  - Previous: `claude-sonnet-4-20250514` (invalid model ID)
  - Validation now uses configured model dynamically (no hardcoding)
  - Location: `app/config.py:29`, `app/services/settings.py:257`

### Fixed
- **API Key Test Button**: Fixed multipart form parsing error
  - Issue: Empty FormData sent when input field empty, causing 400 "error parsing body"
  - Fix: Always send `api_key` field (empty string if not entered)
  - Backend handles empty string by testing stored database key
  - Type hint: Changed `api_key: str` to `api_key: Optional[str]` in Form parameter
  - Location: `templates/settings.html:773`, `app/api/html_routes.py:1691`

- **Page Refresh State**: Fixed settings not loading on page refresh
  - Issue: `loadAIProviderSettings()` only called when switching to AI tab, not on initial load
  - Fix: Added IIFE to call settings loader if AI tab is active on page load
  - Handles URL hash `#ai` correctly
  - Location: `templates/settings.html:886-893`

- **Service Test Button**: Fixed log sample lines extending beyond container boundary
  - Added `min-w-0` CSS class to flex container to allow proper text truncation
  - Log sample lines now properly truncate with ellipsis within the success box
  - Location: `app/api/html_routes.py:1378`

### Technical Details
**API Key Validation Flow**:
1. User enters API key in Settings → AI Provider tab
2. Clicks "Test Connection"
3. JavaScript sends key to `/html/settings/ai-provider/test`
4. Backend creates minimal test request (10 tokens, "Hi" message)
5. Returns success/error with model confirmation
6. On save, key stored in database Settings table

**Fallback Strategy**:
```python
# Priority order:
1. Database (SettingsService.get_api_key())
2. Environment (.env ANTHROPIC_API_KEY)
3. Error (ValueError raised)
```

**Empty Input Test Behavior**:
- Input empty + key in database → Tests stored key
- Input empty + no key anywhere → Error: "No API key configured"
- Input has value → Tests the provided key (new or replacement)

### Files Modified
- `/workspace/app/services/settings.py` - API key CRUD methods, validation
- `/workspace/app/services/claude.py` - Database-first fallback, factory method
- `/workspace/app/api/html_routes.py` - Settings routes, validation endpoint
- `/workspace/templates/settings.html` - AI Provider tab UI, JavaScript
- `/workspace/app/config.py` - Optional API key, Sonnet 4.5 model

### Security Notes
- API keys stored in database (plain text, volume-protected)
- Same security model as `.env` file storage
- Rate limiting on all API key endpoints
- Validation requires actual API call (prevents invalid keys)

## [2025-11-07]

### Added - Service Description System
- **Database Schema**: Added `description` column to `monitored_services` table (VARCHAR 500, nullable)
  - Migration script: `/app/migrations/add_service_description.py`
  - Supports AI-generated or user-provided descriptions

- **AI Description Generation**:
  - New method: `ServicesService.generate_description()` uses Claude Haiku
  - Async/non-blocking generation triggered on service creation
  - Cost-efficient: ~$0.0001 per description
  - Fallback to generic descriptions if API unavailable

- **Inference Integration**:
  - `InferenceService` now accepts `service_descriptions` parameter
  - Descriptions included in Haiku prompt for better context
  - Helps AI understand custom/unknown services (e.g., "testies")
  - Service names still validated independently of descriptions

- **UI Updates**:
  - Service descriptions displayed in Settings UI
  - Description field added to "Add Service" form (optional)
  - Description field added to "Edit Service" form
  - AI generates description if left blank during creation

### Removed - Docker Discovery (Security)
- Removed automatic Docker container detection (Docker socket access)
- Deleted routes:
  - `GET /html/settings/unmonitored-containers`
  - `POST /html/settings/service/quick-add`
- Deleted methods:
  - `ServicesService.detect_running_containers()`
  - `ServicesService.get_unmonitored_containers()`
- Removed UI section showing detected containers in Settings

### Changed
- Service creation now triggers async description generation
- Inference system dynamically loads services from database instead of hardcoded list
- `InferenceService.__init__()` accepts configurable services and descriptions

### Files Modified
- `/workspace/app/models/schema.py` - Added description column
- `/workspace/app/migrations/add_service_description.py` - New migration
- `/workspace/app/services/services.py` - Added generate_description(), removed Docker methods
- `/workspace/app/services/inference.py` - Added description support
- `/workspace/app/api/html_routes.py` - Integrated descriptions, removed Docker routes
- `/workspace/templates/settings.html` - Added description field, removed Docker section
- `/workspace/templates/components/service_item.html` - Display and edit descriptions

### Technical Details
**Description Generation Flow**:
1. User creates service via Settings UI
2. Service saved to database
3. Async task launched: `generate_service_description_background()`
4. Claude Haiku generates description based on service name
5. Description saved to database (non-blocking)
6. Next time user queries, description available for inference context

**Inference Flow with Descriptions**:
1. User submits query
2. System loads enabled services from database
3. Service names + descriptions passed to `InferenceService`
4. Haiku receives prompt with "Service Descriptions" section
5. Example: "- testies: Custom testing service"
6. Haiku uses descriptions as context, not for name matching
7. Service selection validated against available services list

### Security Notes
- Removed Docker socket access requirement
- All service management now manual via UI
- No subprocess calls to `docker ps`
- Reduced attack surface

---

## [Previous Releases]
See git history for earlier changes.
