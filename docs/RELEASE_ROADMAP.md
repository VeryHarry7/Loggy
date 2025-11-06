# Loggy Release Roadmap (v1.0)

**Date Created:** November 5, 2025
**Target Release:** TBD
**Current Status:** Pre-Release Development

---

## Executive Summary

This roadmap outlines the work needed to take Loggy from its current state to a production-ready v1.0 release. Based on feature requirements and architectural considerations, we've identified 6 major workstreams organized into Pre-Release and Post-Release phases.

**Current State:**
- ✅ Core functionality working (chat, conversation management, basic log loading)
- ✅ Security hardening complete (XSS, rate limiting, path traversal protection)
- ✅ Template components and state management refactored
- ✅ Token analytics foundation in place
- ⚠️ Log selection is keyword-based (brittle)
- ⚠️ No settings/configuration UI
- ⚠️ Docker partially implemented but untested
- ❌ Single AI provider (Claude only)

---

## Release Blockers vs. Post-Release Features

### MUST HAVE for v1.0 (Release Blockers)
1. Settings Menu (Service Configuration)
2. Log Visibility Fix
3. Docker Deployment & Testing
4. Community Template Creation
5. Basic Documentation

### SHOULD HAVE for v1.0 (Important but not blocking)
6. Inference System (improved log selection)
7. Improved Log Processing (better token efficiency)

### NICE TO HAVE for v2.0 (Post-Release)
8. Multi-AI Provider Support
9. Live Log Analysis & Hardware Monitoring
10. Advanced Analytics Dashboard

---

## Phase Breakdown

---

## PHASE 1: SETTINGS MENU & SERVICE CONFIGURATION (CRITICAL)
**Priority:** 🔴 HIGH - Release Blocker
**Estimated Effort:** 2-3 weeks
**Dependencies:** None

### Overview
Create a comprehensive settings interface where users can configure services, provide environment context, and customize Loggy's behavior. This is the foundation for user customization and is essential for release.

### 1.1 Database Schema for Settings

**Goal:** Add settings table to store configuration

**Tasks:**
- [ ] Create `settings` table in schema
  ```sql
  CREATE TABLE settings (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL,
      category TEXT NOT NULL,  -- 'service', 'context', 'app', 'ai'
      data_type TEXT NOT NULL, -- 'string', 'boolean', 'json', 'integer'
      updated_at TIMESTAMP,
      description TEXT
  );
  ```
- [ ] Create migration script for settings table
- [ ] Add default settings entries:
  - `user_context` (TEXT) - User's environment info
  - `ai_provider` (TEXT) - 'claude', 'openai', 'gemini', 'local'
  - `log_retention_days` (INTEGER)
  - `enable_log_preprocessing` (BOOLEAN)
- [ ] Test migration on dev database

**Files to Create/Modify:**
- `app/models/schema.py` - Add Settings model
- `app/migrations/add_settings_table.py` - Migration script
- `app/services/settings.py` - Settings management service

**Acceptance Criteria:**
- ✅ Settings table exists with proper constraints
- ✅ Migration runs successfully on existing database
- ✅ Default settings are populated
- ✅ Settings service can CRUD settings

---

### 1.2 Service Management UI

**Goal:** Web interface for enabling/disabling services and configuring log sources

**Tasks:**
- [ ] Create settings page template (`templates/settings.html`)
- [ ] Add route `/settings` to serve settings page
- [ ] Create "Services" tab with service list:
  - Service name (display_name)
  - Enable/disable checkbox
  - Log source (docker:container or file:/path)
  - Edit/Save buttons
- [ ] Add "Add Custom Service" functionality
  - Form to add new service
  - Validate log source exists (docker container or file path)
  - Test connection before saving
- [ ] Auto-detect running containers:
  - Scan `docker ps` output
  - Suggest services not yet monitored
  - One-click enable
- [ ] Create HTML routes for HTMX interactions:
  - `POST /html/settings/service/enable/{name}`
  - `POST /html/settings/service/disable/{name}`
  - `POST /html/settings/service/add`
  - `GET /html/settings/services-list` (reload list)
- [ ] Update `monitored_services` table when services change
- [ ] Add visual feedback (success/error messages)

**Files to Create/Modify:**
- `templates/settings.html` - Main settings page
- `templates/components/service_item.html` - Service list item component
- `app/api/html_routes.py` - Add settings routes
- `app/services/service_manager.py` - Service management logic

**Design Mockup:**
```
┌─────────────────────────────────────────────┐
│  ⚙ Settings                                 │
├─────────────────────────────────────────────┤
│  [Services] [Context] [App Settings] [AI]   │  ← Tabs
├─────────────────────────────────────────────┤
│                                              │
│  Monitored Services                          │
│  ───────────────────────                     │
│                                              │
│  ☑ Jellyfin Media Server                    │
│     docker:jellyfin                          │
│     [Edit] [Test Logs]                       │
│                                              │
│  ☑ SABnzbd                                   │
│     docker:sabnzbd                           │
│     [Edit] [Test Logs]                       │
│                                              │
│  ☐ Plex Media Server (disabled)              │
│     docker:plex                              │
│     [Edit] [Test Logs]                       │
│                                              │
│  [+ Add Custom Service]                      │
│                                              │
│  Suggested Services (auto-detected):         │
│  • radarr (docker:radarr) [+ Enable]        │
│  • sonarr (docker:sonarr) [+ Enable]        │
│                                              │
└─────────────────────────────────────────────┘
```

**Acceptance Criteria:**
- ✅ User can view all monitored services
- ✅ User can enable/disable services with checkbox
- ✅ User can add custom service with name + log source
- ✅ Auto-detection suggests running containers
- ✅ "Test Logs" button shows recent log excerpt
- ✅ Changes persist to database
- ✅ UI updates without page reload (HTMX)

---

### 1.3 User Context Field

**Goal:** Allow users to provide environment-specific context that Claude uses for better answers

**Tasks:**
- [ ] Create "Context" tab in settings
- [ ] Add large text field (textarea) for user context
- [ ] Provide suggested information to include:
  ```
  Suggested context to provide:
  • Hardware: CPU, RAM, GPU (for transcoding)
  • Unraid version and configuration
  • Docker network setup
  • Storage configuration (cache drives, array setup)
  • Use cases (media streaming, downloads, etc.)
  • Specific quirks or customizations
  ```
- [ ] Store context in settings table as `user_context`
- [ ] Modify `ClaudeService` to include context in system prompt:
  ```python
  system_prompt = f"""You are Loggy, an AI assistant for troubleshooting an Unraid server.

  USER'S ENVIRONMENT:
  {user_context}

  Use this context to provide tailored advice and specific commands when helping the user.
  """
  ```
- [ ] Add character count and save indicator
- [ ] Auto-save on blur or manual save button

**Design Mockup:**
```
┌─────────────────────────────────────────────┐
│  ⚙ Settings                                 │
├─────────────────────────────────────────────┤
│  [Services] [Context] [App Settings] [AI]   │
├─────────────────────────────────────────────┤
│                                              │
│  Environment Context                         │
│  ─────────────────────                       │
│                                              │
│  Provide information about your environment │
│  to help Loggy give better, more tailored   │
│  responses:                                  │
│                                              │
│  Suggested Information:                      │
│  • Hardware specs (CPU, RAM, GPU)           │
│  • Unraid version and configuration         │
│  • Docker network setup                     │
│  • Storage configuration                    │
│  • Use cases and workflows                  │
│                                              │
│  ┌──────────────────────────────────────┐  │
│  │ My Environment:                      │  │
│  │                                       │  │
│  │ Hardware:                            │  │
│  │ - Intel i7-12700K                    │  │
│  │ - 64GB DDR4 RAM                      │  │
│  │ - Intel Arc A380 (for transcoding)   │  │
│  │                                       │  │
│  │ Setup:                               │  │
│  │ - Unraid 6.12.6                      │  │
│  │ - Custom bridge network for apps     │  │
│  │ - Cache: 2TB NVMe                    │  │
│  │                                       │  │
│  │ Use Cases:                           │  │
│  │ - Jellyfin for media streaming       │  │
│  │ - SABnzbd for Usenet downloads       │  │
│  │                                       │  │
│  └──────────────────────────────────────┘  │
│                                              │
│  [Save Context]            652 characters    │
│                                              │
└─────────────────────────────────────────────┘
```

**Acceptance Criteria:**
- ✅ User can enter environment context
- ✅ Context saves to database
- ✅ Claude receives context in system prompt
- ✅ Responses reflect user's specific environment
- ✅ Character count displays
- ✅ Auto-save or manual save works

---

### 1.4 App Settings Tab

**Goal:** General application configuration

**Tasks:**
- [ ] Create "App Settings" tab
- [ ] Add configurable settings:
  - Log retention days (default: 30)
  - Max log size to load (default: 500KB)
  - Enable/disable log preprocessing
  - Max tokens per request (default: 4096)
  - Export directory path
- [ ] Save to settings table
- [ ] Load settings on app startup
- [ ] Validate settings before saving
- [ ] Show restart required if needed

**Acceptance Criteria:**
- ✅ Settings display with current values
- ✅ User can modify settings
- ✅ Settings persist to database
- ✅ App uses new settings after save/restart

---

### 1.5 Navigation Integration

**Goal:** Add settings link to main UI

**Tasks:**
- [ ] Add ⚙ Settings button to header/sidebar
- [ ] Create settings icon in `templates/components/icons.html`
- [ ] Add route to main navigation
- [ ] Ensure settings page uses same layout as main app
- [ ] Add breadcrumb/back navigation

**Acceptance Criteria:**
- ✅ Settings accessible from main UI
- ✅ Settings page matches app styling
- ✅ Navigation works smoothly

---

## PHASE 2: LOG VISIBILITY & DISCOVERY (CRITICAL)
**Priority:** 🔴 HIGH - Release Blocker
**Estimated Effort:** 1 week
**Dependencies:** None

### Overview
Fix the bug where Loggy doesn't see all available logs. Improve log discovery, time range detection, and potentially rename logs for consistency.

### 2.1 Log Discovery Audit

**Goal:** Understand why logs aren't being detected

**Current Issue:**
- Multiple jellyfin logs exist (jellyfin-20251031.log, jellyfin-20251101.log, etc.)
- Loggy only sees one, thinks there's only 24 hours of logs
- Other services may have similar issues

**Tasks:**
- [ ] Review `LogService.get_log_file_path()` logic
- [ ] Check if method only looks for today's log
- [ ] Identify if date parsing is the issue
- [ ] Test with multiple date ranges
- [ ] Document current behavior vs. expected

**Files to Review:**
- `app/services/logs.py` - `get_log_file_path()`, `load_logs_for_message()`

**Acceptance Criteria:**
- ✅ Root cause identified
- ✅ Document created with findings

---

### 2.2 Multi-Day Log Support

**Goal:** Support loading logs from multiple days

**Tasks:**
- [ ] Modify `get_log_file_path()` to accept date range
- [ ] Add `get_available_log_dates(service)` method:
  ```python
  def get_available_log_dates(service: str) -> List[str]:
      """Get all dates that have logs for this service."""
      # Scan logs directory for service-YYYYMMDD.log files
      # Return sorted list of dates
  ```
- [ ] Update `load_logs_for_message()` to support time ranges:
  - Default: Last 24 hours
  - User can specify "last 3 days", "last week", etc.
- [ ] Add date range parameter to chat interface (future enhancement)
- [ ] Merge multi-day logs efficiently (don't exceed token limits)

**Files to Modify:**
- `app/services/logs.py` - Add multi-day support
- `app/api/html_routes.py` - Accept date range parameter (optional)

**Acceptance Criteria:**
- ✅ Can load logs from multiple days
- ✅ All available logs are detected
- ✅ Defaults to reasonable time range (24-48 hours)
- ✅ Doesn't exceed token limits

---

### 2.3 Log File Naming Review

**Goal:** Decide if log file naming needs to change

**Current Naming:** `service-YYYYMMDD.log`
**Issues:** None apparent, but let's review

**Discussion Points:**
- Is `YYYYMMDD` format clear? (Yes, ISO-ish)
- Should we include time in filename? (No, one file per day is good)
- Should we include file size or line count in metadata? (Maybe in UI)
- Do we need a log manifest file? (Probably overkill)

**Tasks:**
- [ ] Review current naming with user
- [ ] Decide on any changes needed
- [ ] Document naming convention
- [ ] Update aggregation scripts if needed

**Acceptance Criteria:**
- ✅ Naming convention documented
- ✅ Any necessary changes implemented
- ✅ Aggregation scripts updated

---

### 2.4 Log Metadata Display

**Goal:** Show users what logs are available and time ranges

**Tasks:**
- [ ] Add "Available Logs" section to UI (maybe in stats or settings)
- [ ] Display:
  - Service name
  - Date range (earliest → latest)
  - File count
  - Total size
  - Last updated
- [ ] Add to stats dashboard or create new "System Info" page
- [ ] Update in real-time (or on page load)

**Design Mockup:**
```
┌─────────────────────────────────────────────┐
│  Available Logs                              │
├─────────────────────────────────────────────┤
│  Jellyfin                                    │
│    Files: 6 files                            │
│    Range: Oct 31 → Nov 5 (6 days)           │
│    Size: 1.4 MB                              │
│    Last Updated: 2 hours ago                 │
│                                              │
│  Jellyseerr                                  │
│    Files: 6 files                            │
│    Range: Oct 31 → Nov 5 (6 days)           │
│    Size: 8.9 MB                              │
│    Last Updated: 2 hours ago                 │
│                                              │
│  SABnzbd                                     │
│    Files: 0 files                            │
│    ⚠ No logs available                       │
│                                              │
└─────────────────────────────────────────────┘
```

**Acceptance Criteria:**
- ✅ Users can see what logs are available
- ✅ Time ranges are accurate
- ✅ Missing logs are clearly indicated
- ✅ UI is informative and helpful

---

## PHASE 3: INFERENCE SYSTEM (IMPORTANT)
**Priority:** 🟡 MEDIUM - Should have for v1.0
**Estimated Effort:** 2 weeks
**Dependencies:** Phase 1 (Settings) - optional

### Overview
Replace brittle keyword matching with AI-powered inference to determine which logs are relevant to a user's query. This significantly improves accuracy and user experience while reducing costs from loading wrong logs.

### 3.1 Inference Architecture Design

**Goal:** Design the inference system

**Current Problem:**
- "My media is buffering" → keyword matching fails (no keywords match)
- Falls back to loading ALL logs or just syslog
- Wastes tokens or misses relevant logs

**Proposed Solution:**
- Send user message to Claude with lightweight inference prompt
- Claude returns: relevant services, confidence, clarification needed
- Based on confidence, decide strategy:
  - High confidence (>0.8) → Load logs immediately
  - Medium confidence (0.5-0.8) → Quick confirmation ("Checking Jellyfin logs?")
  - Low confidence (<0.5) → Ask for clarification first

**📝 NOTE - Historical Log Handling:**
The inference system should also extract and respect time range requests from user queries.
Current implementation (as of Nov 6, 2025):
- `LogService.extract_time_range()` extracts time ranges from user messages
- Default: 1 day (last 24 hours)
- Supports: "last week", "past 3 days", "yesterday", etc.
- During inference phase, consider:
  - Should inference also suggest time ranges? (e.g., "recurring issue detected, suggest checking last week")
  - How to handle ambiguous requests? (e.g., "when did this start?" → may need progressive expansion)
  - Clarification prompts when historical context needed
  - Cost optimization for large time range requests

**⚠️ KNOWN ISSUE - Claude Log Analysis Confusion:**
See `/workspace/docs/KNOWN_ISSUES.md` for details. Claude currently provides inconsistent/contradictory responses when analyzing logs. This MUST be addressed during inference phase by:
- Adding log metadata to context (which files, date ranges, preprocessing applied)
- Improving prompting to prevent hallucination
- Better service selection (only load what's needed)
- Clear validation steps with user

**Tasks:**
- [ ] Design inference prompt:
  ```python
  inference_prompt = """Given this user message, identify which services are relevant:

  User message: "{user_message}"

  Available services: jellyfin, sabnzbd, radarr, sonarr, syslog, network, gpu, docker

  Respond in JSON:
  {
    "services": ["service1", "service2"],
    "confidence": 0.0-1.0,
    "reasoning": "brief explanation",
    "needs_clarification": true/false
  }
  """
  ```
- [ ] Estimate token cost: ~200 tokens input + ~100 tokens output = 300 tokens = $0.0024
- [ ] Compare to cost of loading wrong logs: 20,000+ tokens = $0.06+
- [ ] ROI: 25x cost savings when inference prevents wrong logs
- [ ] Design clarification flow for low confidence

**Acceptance Criteria:**
- ✅ Inference system design documented
- ✅ Cost-benefit analysis complete
- ✅ Decision tree for confidence levels defined

---

### 3.2 Inference Service Implementation

**Goal:** Implement the inference service

**Tasks:**
- [ ] Create `InferenceService` class in `app/services/inference.py`
- [ ] Add `analyze_intent()` method:
  ```python
  def analyze_intent(self, message: str, conversation_history: List[Message] = None) -> InferenceResult:
      """
      Analyze user message to determine relevant services.
      Returns: InferenceResult with services, confidence, and clarification needs.
      """
  ```
- [ ] Use Claude Haiku for inference (cheaper: $0.25/$1.25 per M tokens)
- [ ] Cache inference results for similar queries (optional optimization)
- [ ] Add timeout and error handling
- [ ] Log inference decisions for debugging

**Files to Create:**
- `app/services/inference.py` - Inference service
- `app/models/inference.py` - InferenceResult model

**Acceptance Criteria:**
- ✅ Inference service works correctly
- ✅ Returns services with confidence score
- ✅ Handles errors gracefully
- ✅ Logs decisions for review

---

### 3.3 Integration with Message Handler

**Goal:** Use inference before loading logs

**Tasks:**
- [ ] Modify `send_message()` route handler
- [ ] Add inference step before `load_logs_for_message()`:
  ```python
  # Before loading logs, run inference
  inference_result = InferenceService.analyze_intent(user_message)

  if inference_result.needs_clarification:
      # Send clarification question to user
      return render_clarification_prompt(inference_result)

  # Load logs based on inference
  logs = LogService.load_specific_logs(inference_result.services)
  ```
- [ ] Add clarification UI for low confidence queries
- [ ] Add "Override" option if inference is wrong
- [ ] Track inference accuracy over time

**Design - Clarification Flow:**
```
User: "my media is buffering"
  ↓
Inference: {services: ["jellyfin"], confidence: 0.6}
  ↓
Loggy: "I'll check Jellyfin logs for buffering issues.
       Should I also check system resources? [Yes] [No] [Custom]"
  ↓
User clicks [Yes]
  ↓
Load: jellyfin + syslog
```

**Acceptance Criteria:**
- ✅ Inference runs before log loading
- ✅ High confidence → automatic loading
- ✅ Low confidence → clarification prompt
- ✅ User can override inference
- ✅ Accuracy tracking in place

---

### 3.4 Fallback to Keyword Matching

**Goal:** Keep keyword matching as fallback

**Tasks:**
- [ ] If inference fails or times out, fall back to keyword matching
- [ ] Add setting to disable inference (use keywords only)
- [ ] Log when fallback occurs
- [ ] Measure inference vs. keyword accuracy

**Acceptance Criteria:**
- ✅ Keyword matching still works as fallback
- ✅ Graceful degradation on inference failure
- ✅ User can disable inference if desired

---

## PHASE 4: LOG PROCESSING OPTIMIZATION (IMPORTANT)
**Priority:** 🟡 MEDIUM - Should have for v1.0
**Estimated Effort:** 1 week
**Dependencies:** None

### Overview
Ensure log processing is as efficient as possible to minimize token usage. The `preprocess_logs()` function already exists and looks good, but we need to verify it's being used optimally and improve where possible.

### 4.1 Review Current Log Processing

**Goal:** Audit current implementation

**Tasks:**
- [ ] Review `LogService.preprocess_logs()` implementation
  - Already does: error detection, deduplication, cross-service patterns
  - Already does: intelligent summary, temporal context
  - Looks solid! ✅
- [ ] Test with real log files:
  - Input: 25KB of raw logs
  - Output: How many KB? (should be ~2-3KB)
- [ ] Measure token reduction:
  - Before: Full logs
  - After: Preprocessed summary
  - Target: 85-95% reduction
- [ ] Identify any issues or improvements needed

**Acceptance Criteria:**
- ✅ Current processing audited
- ✅ Token reduction measured
- ✅ Improvement opportunities identified

---

### 4.2 Enhance Log Processing (if needed)

**Goal:** Improve preprocessing if audit reveals issues

**Potential Improvements:**
- [ ] Better deduplication algorithm (if not working well)
- [ ] Smarter context window (surrounding lines)
- [ ] Severity-based filtering (prioritize CRITICAL > ERROR > WARN)
- [ ] Add log statistics to summary (error rate, patterns)
- [ ] Compress repetitive stack traces

**Tasks:**
- [ ] Implement identified improvements
- [ ] Test with diverse log files
- [ ] Measure token savings
- [ ] Ensure context preservation

**Acceptance Criteria:**
- ✅ Improvements implemented
- ✅ Token usage reduced
- ✅ Context preserved
- ✅ No loss of important information

---

### 4.3 Query-Based Log Filtering

**Goal:** Only include relevant parts of logs based on user query

**Current:** All errors/warnings included
**Proposed:** Filter to query-relevant sections

**Example:**
```
User: "Why is Jellyfin transcoding failing?"
  ↓
Load full Jellyfin logs
  ↓
Filter to: Lines containing "transcode", "ffmpeg", "codec", "fail", "error"
  ↓
Send filtered subset (much smaller)
```

**Tasks:**
- [ ] Add query-aware filtering to `preprocess_logs()`
- [ ] Extract keywords from user query
- [ ] Filter log lines to relevant sections
- [ ] Keep surrounding context (±3 lines)
- [ ] Measure token savings

**Acceptance Criteria:**
- ✅ Query-based filtering implemented
- ✅ Token usage reduced further
- ✅ Relevant context preserved

---

## PHASE 5: DOCKER & DEPLOYMENT (CRITICAL)
**Priority:** 🔴 HIGH - Release Blocker
**Estimated Effort:** 1-2 weeks
**Dependencies:** None
**Status:** ✅ **INFRASTRUCTURE COMPLETE** (November 6, 2025)
**Distribution:** 🔒 **ON HOLD** - Awaiting Phase 3 & 4 completion

### Status Update (November 6, 2025)

**What Was Completed:**
- ✅ Multi-stage Dockerfile optimized (425 MB, -19% size reduction)
- ✅ Smart docker-entrypoint.sh with validation and user feedback
- ✅ docker-compose.simple.yml (quick start)
- ✅ docker-compose.production.yml (full-featured with resource limits)
- ✅ .env.example with all 22 configuration options documented
- ✅ build.sh (automated builds with version tagging)
- ✅ install.sh (one-command installation wizard)
- ✅ unraid-template.xml (Community Apps template)
- ✅ Enhanced log aggregation script
- ✅ Comprehensive testing (4/4 tests passed)
- ✅ Performance validated (72 MB RAM, 1ms response)
- ✅ Security hardened (non-root user, read-only logs)

**What Is Postponed:**
- ⏸️ Push to Docker Hub - Waiting for Phase 3 & 4
- ⏸️ Submit to Unraid Community Apps - Waiting for Phase 3 & 4
- ⏸️ Public documentation - Waiting for Phase 3 & 4

**Reason for Hold:**
Phase 5 infrastructure is production-ready, but the application itself needs Phase 3 (Inference System) and Phase 4.2-4.3 (Query Filtering) to be feature-complete before public release.

**Current Version:** v0.9.0-dev (infrastructure ready, features incomplete)
**Target:** Complete Phases 3 & 4 before v1.0 public release

**Documentation Created:**
- test-results.md (11 KB) - Comprehensive test report
- PHASE5_REVIEW.md (19 KB) - Complete infrastructure review

---

### Overview
Finalize Docker setup, test thoroughly, and create Unraid community template. This is essential for release.

### 5.1 Docker Configuration Finalization

**Goal:** Complete and test Docker setup

**Current State:**
- ✅ Dockerfile exists
- ✅ User setup (UID 99)
- ⚠️ Needs testing
- ❌ No docker-compose.yml

**Tasks:**
- [ ] Review Dockerfile:
  - Check all dependencies installed
  - Verify user permissions
  - Test health check
  - Confirm volume mounts
- [ ] Create `docker-compose.yml`:
  ```yaml
  version: '3.8'
  services:
    loggy:
      build: .
      container_name: loggy
      ports:
        - "8181:5000"
      volumes:
        - /mnt/user/appdata/loggy/data:/app/data
        - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro
        - /mnt/user/appdata/loggy/exports:/app/exports
        - /var/run/docker.sock:/var/run/docker.sock:ro
      environment:
        - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
        - TZ=America/Los_Angeles
      restart: unless-stopped
  ```
- [ ] Add `.dockerignore` file
- [ ] Test container build
- [ ] Test container run
- [ ] Verify volume mounts work
- [ ] Test log aggregation from inside container

**Acceptance Criteria:**
- ✅ Container builds successfully
- ✅ Container runs without errors
- ✅ All volumes mounted correctly
- ✅ Application accessible on port 8181
- ✅ Docker socket access works (if needed)

---

### 5.2 Migration Scripts in Docker

**Goal:** Ensure database migrations run in Docker

**Tasks:**
- [ ] Add migration runner to container startup:
  - Check if migrations needed
  - Run migrations automatically
  - Log migration status
- [ ] Add entrypoint script (`docker-entrypoint.sh`):
  ```bash
  #!/bin/bash
  # Run migrations
  python /app/app/migrations/add_token_columns.py
  python /app/app/migrations/add_settings_table.py

  # Start application
  exec "$@"
  ```
- [ ] Update Dockerfile to use entrypoint
- [ ] Test migrations on fresh database
- [ ] Test migrations on existing database

**Acceptance Criteria:**
- ✅ Migrations run automatically on startup
- ✅ Fresh installs work
- ✅ Upgrades work without data loss
- ✅ Migration failures are logged

---

### 5.3 Log Aggregation Script in Docker

**Goal:** Ensure aggregation script works in Docker

**Tasks:**
- [ ] Include aggregation script in container
- [ ] Add cron job inside container:
  ```
  */1 * * * * /app/scripts/aggregate-logs.sh >> /app/data/aggregation.log 2>&1
  ```
- [ ] OR use external cron (Unraid User Scripts)
- [ ] Test script execution from container
- [ ] Verify logs are collected
- [ ] Check permissions on log files

**Decision Point:** Should aggregation run inside or outside container?
- **Inside:** Container is fully self-contained, easier for users
- **Outside:** Better separation of concerns, more flexible

**Acceptance Criteria:**
- ✅ Aggregation script works in chosen mode
- ✅ Logs are collected correctly
- ✅ Permissions are correct
- ✅ Users can configure schedule

---

### 5.4 Testing & Validation

**Goal:** Comprehensive testing of Docker deployment

**Test Plan:**
1. [ ] Fresh installation test:
   - Create clean directory structure
   - Run docker-compose up
   - Verify database created
   - Verify migrations run
   - Access UI
   - Send test message
   - Check logs collected

2. [ ] Upgrade test:
   - Start with old version
   - Upgrade to new version
   - Verify data preserved
   - Verify migrations run
   - Test all features work

3. [ ] Restart test:
   - Stop container
   - Start container
   - Verify state preserved
   - Verify conversations intact

4. [ ] Volume test:
   - Delete container
   - Recreate container
   - Verify data persists

5. [ ] Performance test:
   - Send multiple messages
   - Load large logs
   - Check memory usage
   - Check CPU usage
   - Verify no memory leaks

**Acceptance Criteria:**
- ✅ All tests pass
- ✅ No data loss scenarios
- ✅ Performance is acceptable
- ✅ Known issues documented

---

### 5.5 Community Template Creation

**Goal:** Create Unraid Community Applications template

**Tasks:**
- [ ] Create template XML file:
  ```xml
  <?xml version="1.0"?>
  <Container version="2">
    <Name>Loggy</Name>
    <Repository>your-dockerhub/loggy:latest</Repository>
    <Overview>AI-powered log analysis for Unraid</Overview>
    <Category>Tools:</Category>
    <WebUI>http://[IP]:[PORT:8181]/</WebUI>
    <Icon>https://your-url/loggy-icon.png</Icon>
    <ExtraParams/>
    <PostArgs/>
    <CPUset/>
    <DateInstalled>...</DateInstalled>
    <DonateText/>
    <DonateLink/>
    <Requires>Claude API key</Requires>
    <Config Name="API Key" Target="ANTHROPIC_API_KEY" Default="" Mode="" Description="Your Claude API key" Type="Variable" Display="always" Required="true" Mask="true"/>
    <Config Name="WebUI" Target="5000" Default="8181" Mode="tcp" Description="Web interface port" Type="Port" Display="always" Required="true"/>
    <Config Name="Data" Target="/app/data" Default="/mnt/user/appdata/loggy/data" Mode="rw" Description="Database storage" Type="Path" Display="advanced" Required="true"/>
    <Config Name="Logs" Target="/app/logs" Default="/mnt/user/appdata/loggy/logs/aggregated" Mode="ro" Description="Aggregated logs directory" Type="Path" Display="advanced" Required="true"/>
    <Config Name="Exports" Target="/app/exports" Default="/mnt/user/appdata/loggy/exports" Mode="rw" Description="Conversation exports" Type="Path" Display="advanced" Required="false"/>
  </Container>
  ```
- [ ] Create Docker Hub repository
- [ ] Build and push Docker image
- [ ] Test template installation on fresh Unraid
- [ ] Create installation guide
- [ ] Create screenshots for Community Apps

**Acceptance Criteria:**
- ✅ Template XML is valid
- ✅ Template installs correctly
- ✅ All parameters configurable
- ✅ Documentation complete
- ✅ Icon and branding ready

---

## PHASE 6: MULTI-AI PROVIDER SUPPORT (POST-RELEASE)
**Priority:** 🟢 LOW - Nice to have for v2.0
**Estimated Effort:** 2-3 weeks
**Dependencies:** Phase 1 (Settings) complete

### Overview
Add support for multiple AI providers (ChatGPT, Gemini, local models) with user-configurable selection. This is a significant architectural change and should be post-release.

### 6.1 AI Provider Abstraction

**Goal:** Create abstraction layer for multiple AI providers

**Tasks:**
- [ ] Design `AIProvider` interface:
  ```python
  class AIProvider(ABC):
      @abstractmethod
      def chat(self, messages: List[Message], max_tokens: int) -> AIResponse:
          pass

      @abstractmethod
      def calculate_cost(self, usage: Dict) -> Dict:
          pass

      @abstractmethod
      def get_models(self) -> List[str]:
          pass
  ```
- [ ] Implement providers:
  - `ClaudeProvider` (existing, refactored)
  - `OpenAIProvider` (new)
  - `GeminiProvider` (new)
  - `LocalProvider` (Ollama, LM Studio, etc.)
- [ ] Add provider selection to settings
- [ ] Migrate existing `ClaudeService` to new interface

**Files to Create:**
- `app/services/ai/provider.py` - Base interface
- `app/services/ai/claude.py` - Claude implementation
- `app/services/ai/openai.py` - OpenAI implementation
- `app/services/ai/gemini.py` - Gemini implementation
- `app/services/ai/local.py` - Local model implementation
- `app/services/ai/factory.py` - Provider factory

**Acceptance Criteria:**
- ✅ Abstraction layer works
- ✅ Claude provider still works
- ✅ Architecture supports multiple providers
- ✅ Easy to add new providers

---

### 6.2 Provider Configuration

**Goal:** Allow users to configure AI providers

**Tasks:**
- [ ] Add "AI" tab to settings
- [ ] Add provider selection dropdown:
  - Claude (Anthropic)
  - ChatGPT (OpenAI)
  - Gemini (Google)
  - Local (Ollama/LM Studio)
- [ ] Add provider-specific settings:
  - API key (if needed)
  - Model selection
  - Base URL (for local)
  - Temperature, top_p, etc.
- [ ] Store in settings table
- [ ] Validate configuration before saving
- [ ] Test connection before activating

**Design Mockup:**
```
┌─────────────────────────────────────────────┐
│  ⚙ Settings                                 │
├─────────────────────────────────────────────┤
│  [Services] [Context] [App Settings] [AI]   │
├─────────────────────────────────────────────┤
│                                              │
│  AI Provider                                 │
│  ───────────                                 │
│                                              │
│  Select Provider:                            │
│  ○ Claude (Anthropic)                        │
│  ○ ChatGPT (OpenAI)                          │
│  ○ Gemini (Google)                           │
│  ○ Local Model (Ollama/LM Studio)            │
│                                              │
│  [Claude Settings]                           │
│  ┌──────────────────────────────────────┐  │
│  │ API Key: sk-ant-***************      │  │
│  │ Model: claude-sonnet-4-20250514      │  │
│  │ Max Tokens: 4096                     │  │
│  └──────────────────────────────────────┘  │
│                                              │
│  [Test Connection] [Save]                    │
│                                              │
└─────────────────────────────────────────────┘
```

**Acceptance Criteria:**
- ✅ User can select provider
- ✅ Provider-specific settings work
- ✅ Test connection validates setup
- ✅ Settings persist
- ✅ Only one provider active at a time

---

### 6.3 Provider Implementation

**Goal:** Implement each AI provider

**Tasks per Provider:**

**OpenAI (ChatGPT):**
- [ ] Add `openai` package to requirements
- [ ] Implement chat completions API
- [ ] Map message format
- [ ] Calculate costs (GPT-4, GPT-3.5, etc.)
- [ ] Handle rate limits
- [ ] Add error handling

**Google (Gemini):**
- [ ] Add `google-generativeai` package
- [ ] Implement Gemini API
- [ ] Map message format
- [ ] Calculate costs
- [ ] Handle safety settings
- [ ] Add error handling

**Local (Ollama/LM Studio):**
- [ ] Support OpenAI-compatible API
- [ ] Add base URL configuration
- [ ] No API key needed
- [ ] No cost tracking (free)
- [ ] Handle connection errors
- [ ] Add model listing

**Acceptance Criteria (per provider):**
- ✅ Can send messages
- ✅ Can receive responses
- ✅ Cost calculation works (if applicable)
- ✅ Error handling works
- ✅ Rate limiting respected

---

### 6.4 UI Updates

**Goal:** Update UI to support multiple providers

**Tasks:**
- [ ] Show active provider in header/footer
- [ ] Update cost display for different providers
- [ ] Show provider-specific icons
- [ ] Update stats dashboard for multi-provider
- [ ] Add provider to conversation metadata

**Acceptance Criteria:**
- ✅ Users know which provider is active
- ✅ Costs display correctly for each provider
- ✅ Stats track provider usage

---

### 6.5 Testing & Migration

**Goal:** Test all providers and migrate existing data

**Tasks:**
- [ ] Test each provider individually
- [ ] Test switching between providers
- [ ] Ensure existing conversations work with new system
- [ ] Add provider to existing messages (migration)
- [ ] Update exports to include provider info

**Acceptance Criteria:**
- ✅ All providers work
- ✅ Switching providers works
- ✅ Existing data preserved
- ✅ No breaking changes

---

## PHASE 7: LIVE LOG ANALYSIS & MONITORING (POST-RELEASE)
**Priority:** 🟢 LOW - Future feature (v2.0+)
**Estimated Effort:** 4-6 weeks
**Dependencies:** All previous phases

### Overview
Real-time log analysis and hardware monitoring. This is a major feature that requires significant architectural changes and should be considered for a future major version.

### 7.1 Architecture Design

**Goal:** Design real-time monitoring system

**Challenges:**
- Current system uses static log files
- Real-time requires log tailing (docker logs -f)
- Need to store real-time data efficiently
- Need to trigger alerts/analysis automatically

**Proposed Architecture:**
```
┌────────────────────────────────────────┐
│  Background Log Tailer                  │
│  (Separate process/container)           │
│                                          │
│  • Tails logs from all active services │
│  • Buffers in memory (ring buffer)     │
│  • Detects patterns in real-time       │
│  • Triggers alerts on critical errors  │
│  • Stores last 1000 lines per service  │
└────────────────────────────────────────┘
           ↓
┌────────────────────────────────────────┐
│  Real-Time Analysis Engine              │
│                                          │
│  • Pattern detection                    │
│  • Anomaly detection                    │
│  • Cross-service correlation            │
│  • Alert generation                     │
└────────────────────────────────────────┘
           ↓
┌────────────────────────────────────────┐
│  WebSocket Server                       │
│                                          │
│  • Push updates to web UI               │
│  • Live log viewer                       │
│  • Real-time metrics                    │
└────────────────────────────────────────┘
```

**Tasks:**
- [ ] Design architecture
- [ ] Prototype log tailer
- [ ] Design WebSocket integration
- [ ] Plan data storage
- [ ] Estimate resource usage

**Acceptance Criteria:**
- ✅ Architecture designed
- ✅ Feasibility validated
- ✅ Resource requirements known
- ✅ Go/no-go decision made

---

### 7.2 Hardware Monitoring Integration

**Goal:** Monitor system resources (CPU, RAM, disk, network)

**Data Sources:**
- `/proc/stat` - CPU usage
- `/proc/meminfo` - Memory usage
- `df -h` - Disk space
- `smartctl` - SMART data
- `sensors` - Temperature
- `nvidia-smi` / `intel_gpu_top` - GPU usage

**Tasks:**
- [ ] Add monitoring service
- [ ] Collect metrics every 30 seconds
- [ ] Store in time-series format (SQLite or InfluxDB?)
- [ ] Display in UI
- [ ] Correlate with log events

**Acceptance Criteria:**
- ✅ Metrics collected
- ✅ Metrics stored efficiently
- ✅ Metrics displayed in UI
- ✅ Alerts on thresholds

---

### 7.3 Real-Time UI

**Goal:** Live log viewer and metrics dashboard

**Features:**
- Live log stream (WebSocket)
- Auto-pause when user scrolls up
- Filter by service and level
- Real-time metrics graphs
- Alert notifications

**Tasks:**
- [ ] Add WebSocket support to FastAPI
- [ ] Create live log component
- [ ] Add metrics graphs (Chart.js?)
- [ ] Add alert system
- [ ] Test with high log volume

**Acceptance Criteria:**
- ✅ Live logs display correctly
- ✅ Metrics update in real-time
- ✅ Performance is acceptable
- ✅ No memory leaks

---

## DOCUMENTATION & RELEASE PREP
**Priority:** 🔴 HIGH - Release Blocker
**Estimated Effort:** 1 week
**Dependencies:** All core features complete

### Documentation Tasks

- [ ] User Guide:
  - Installation instructions
  - Initial setup
  - Using the chat interface
  - Managing services
  - Understanding costs
  - Troubleshooting

- [ ] Administrator Guide:
  - Docker deployment
  - Configuration options
  - Log aggregation setup
  - Backup and restore
  - Security best practices

- [ ] Developer Guide:
  - Architecture overview
  - Code structure
  - Adding new features
  - Contributing guidelines

- [ ] API Documentation:
  - REST endpoints
  - Response formats
  - Error codes

- [ ] Changelog:
  - Version history
  - Breaking changes
  - Migration guides

### Release Checklist

- [ ] All release blocker features complete
- [ ] All tests passing
- [ ] Docker build tested
- [ ] Community template ready
- [ ] Documentation complete
- [ ] README updated
- [ ] LICENSE file added
- [ ] Security audit complete
- [ ] Performance tested
- [ ] Known issues documented
- [ ] Release notes written
- [ ] GitHub release created
- [ ] Docker image published
- [ ] Community Apps submission

---

## RELEASE TIMELINE ESTIMATE

### Pre-Release (v1.0-beta)
**Target:** 4-6 weeks from start

**Week 1-2: Settings Menu (Phase 1)**
- Database schema
- Service management UI
- Context field
- App settings

**Week 3: Log Visibility (Phase 2)**
- Multi-day support
- Log discovery
- Metadata display

**Week 4-5: Inference & Optimization (Phases 3-4)**
- Inference system
- Log processing review
- Query-based filtering

**Week 6: Docker & Testing (Phase 5)**
- Docker finalization
- Comprehensive testing
- Community template

**Week 6: Documentation & Release Prep**
- Write documentation
- Final testing
- Release v1.0-beta

### v1.0 Release
**Target:** 2-4 weeks after beta

- Beta testing period
- Bug fixes from beta
- Final documentation polish
- Release v1.0

### Post-Release (v2.0)
**Target:** 2-3 months after v1.0

**Phase 6: Multi-AI Support (2-3 weeks)**
- Provider abstraction
- OpenAI integration
- Gemini integration
- Local model support

**Phase 7: Live Monitoring (4-6 weeks)**
- Architecture implementation
- Hardware monitoring
- Real-time UI
- Testing and optimization

---

## RISK ASSESSMENT

### High Risk Items

1. **Docker Deployment**
   - Risk: Complex volume mounts, permission issues
   - Mitigation: Thorough testing on fresh Unraid
   - Contingency: Detailed troubleshooting guide

2. **Log Aggregation in Docker**
   - Risk: Docker socket access, permission issues
   - Mitigation: Test with various configurations
   - Contingency: Fallback to external script

3. **Inference System**
   - Risk: Adds latency, costs money, might not work well
   - Mitigation: Fast model (Haiku), fallback to keywords
   - Contingency: Make it optional, can disable

4. **Multi-AI Provider**
   - Risk: Complex abstraction, API differences
   - Mitigation: Start with one provider, add iteratively
   - Contingency: Claude-only for v1.0

### Medium Risk Items

1. **Settings UI Complexity**
   - Risk: Many settings, complex interactions
   - Mitigation: Good UX design, progressive disclosure
   - Contingency: Phase settings rollout

2. **Log Visibility Bug**
   - Risk: Root cause might be deeper than expected
   - Mitigation: Thorough investigation first
   - Contingency: Document workaround

3. **Performance at Scale**
   - Risk: Large databases, many logs
   - Mitigation: Pagination, lazy loading
   - Contingency: Performance optimization phase

---

## SUCCESS METRICS

### v1.0 Release Criteria

Must Have:
- ✅ All release blocker features complete
- ✅ Docker deployment works on fresh Unraid
- ✅ No critical bugs
- ✅ Basic documentation complete
- ✅ Community template approved

### User Success Metrics

- Average cost per conversation: < $0.10 (with inference)
- Query accuracy: > 90% (correct logs loaded)
- User setup time: < 15 minutes
- Bug reports: < 5 critical in first month
- User retention: > 80% after 1 month

### Technical Metrics

- Test coverage: > 70%
- Build time: < 5 minutes
- Container size: < 500MB
- Memory usage: < 512MB
- Response time: < 3 seconds (95th percentile)

---

## SUMMARY & NEXT STEPS

### Immediate Priorities (Next 2 Weeks)

1. **Start Phase 1: Settings Menu**
   - Begin with database schema
   - Most critical for release
   - Blocks AI provider support

2. **Fix Phase 2: Log Visibility**
   - Can work in parallel
   - Critical bug fix
   - Relatively quick

3. **Plan Phase 5: Docker Testing**
   - Schedule testing time
   - Set up test environment
   - Create test plan

### Decision Points

**Decision 1: Inference for v1.0?**
- Pros: Better UX, lower costs, competitive advantage
- Cons: Adds complexity, development time
- **Recommendation:** Yes, but make it optional

**Decision 2: Multi-AI for v1.0?**
- Pros: User choice, broader appeal
- Cons: Significant work, testing burden
- **Recommendation:** No, defer to v2.0

**Decision 3: Log aggregation location?**
- Option A: Inside container (self-contained)
- Option B: Outside container (flexible)
- **Recommendation:** Inside for v1.0, external option for advanced users

**Decision 4: Live monitoring for v1.0?**
- Pros: Killer feature, high value
- Cons: Major architectural change, high risk
- **Recommendation:** Definitely defer to v2.0+

### Questions for User

1. Does the overall timeline (4-6 weeks to v1.0-beta) work for you?
2. Do you agree with prioritization (Settings > Log Visibility > Inference)?
3. Do you want inference in v1.0 or defer to v1.1?
4. Do you want multi-AI in v1.0 or v2.0?
5. Any features missing from this roadmap?
6. Any features we should cut to ship faster?

---

**END OF ROADMAP**

*This document will be updated as work progresses and decisions are made.*
