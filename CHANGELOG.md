# Loggy Changelog

## [Unreleased] - 2025-11-08

### Fixed
- **Service Test Button**: Fixed log sample lines extending beyond container boundary
  - Added `min-w-0` CSS class to flex container to allow proper text truncation
  - Log sample lines now properly truncate with ellipsis within the success box
  - Location: `app/api/html_routes.py:1378`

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
