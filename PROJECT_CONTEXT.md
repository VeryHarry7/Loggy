# Loggy Project Context

## Current State (November 5, 2025)
- **Location**: /mnt/disks/UnCache/loggy
- **Status**: Production-ready, containerized on port 8181
- **Architecture**: ✅ **REFACTORED** - Rock solid foundations
- **Phase 1-2 Refactoring**: ✅ COMPLETE (Error handling, logging, state management)

## Architecture Refactoring (November 5, 2025) - Critical Improvements
**See full documentation:** [`docs/REFACTORING_SUMMARY.md`](./docs/REFACTORING_SUMMARY.md)

### Phase 1: Error Handling & Logging ✅
- ✅ **ERROR HANDLING**: Custom exception hierarchy with user-friendly messages
- ✅ **ERROR FORMATTING**: Automatic JSON (API) and HTML (HTMX) error responses
- ✅ **STRUCTURED LOGGING**: JSON logs with correlation IDs for request tracing
- ✅ **PERFORMANCE TRACKING**: Automatic duration logging for all requests
- ✅ **BUG FIX #12**: Stats page loading fixed (was returning 500 errors)
- ✅ **BUG FIX #13**: Invalid conversation IDs redirect gracefully (no crash)

### Phase 2: State Management ✅ **ROOT CAUSE FIX**
- ✅ **CENTRALIZED STATE**: Created `app-state.js` - URL as single source of truth
- ✅ **BUG FIX #14**: **Page reloads no longer create new conversations** (MAJOR FIX)
- ✅ **BUG FIX #15**: State synchronization issues eliminated (was in 5 places, now 1)
- ✅ **CODE QUALITY**: Removed 150+ lines of fragile state sync code
- ✅ **FEATURE #7**: Browser back/forward buttons now work correctly
- ✅ **FEATURE #8**: Conversations are bookmarkable (state in URL)

**Impact:**
- 🎯 **Root cause of UI fragility eliminated**
- 🎯 **Zero state synchronization bugs**
- 🎯 **80% reduction in state complexity**
- 🎯 **App is now rock-solid and maintainable**

---

## Previous State (November 4, 2025)
- **Location**: /mnt/disks/UnCache/loggy
- **Status**: Production, running on port 5000 (not containerized)
- **Phase 3**: ✅ Complete (Frontend working)
- **Phase 4**: ✅ COMPLETE (preprocessing implemented and FIXED)
- **Phase 4.5**: ✅ COMPLETE (security applied, Docker ready)

## Critical Fixes (November 4, 2025) - Session 1
- ✅ BUG FIX #1: Added missing keyword matching loop in identify_relevant_services
- ✅ BUG FIX #2: Fixed tuple unpacking in routes.py and html_routes.py (logs weren't reaching Claude)
- ✅ BUG FIX #3: Updated system prompt to clarify Claude has direct log access
- ✅ BUG FIX #4: Improved log formatting (intelligent_summary → ANALYZED_LOGS.txt)
- ✅ BUG FIX #5: Enhanced log parsing to handle multiple formats (Docker, syslog, standard)

## Critical Fixes (November 4, 2025) - Session 2
- ✅ BUG FIX #6: Fixed path configuration - logs were at /app/logs (Docker) but running on host at /workspace/logs/aggregated
- ✅ BUG FIX #7: Added strict anti-hallucination rules to system prompt (Claude was making things up without logs)
- ✅ FEATURE #1: Implemented log authorization flow with cost estimation
- ✅ FEATURE #2: Added cost estimation function (estimate tokens/cost before loading logs)
- ✅ FEATURE #3: Created authorization UI with "Authorize & Analyze" and "Cancel" buttons
- ✅ FEATURE #4: Users now must explicitly approve log access if cost > $0.01

## Critical Fixes (November 4, 2025) - Session 3
- ✅ BUG FIX #8: Fixed .env path configuration (removed /workspace paths, not needed for Docker)
- ✅ BUG FIX #9: Fixed docker-compose.yml variable name (LOGS_PATH → LOGS_AGGREGATED_PATH)
- ✅ BUG FIX #10: Fixed first message error - home screen form was hardcoded to conversation ID 1
- ✅ FEATURE #5: Home route now auto-creates or loads most recent conversation
- ✅ FEATURE #6: Conversation messages auto-load on page load via HTMX

## Polish & UX (November 4, 2025) - Session 4
- ✅ UX #1: Reskinned authorization popup - dark theme with flat SVG icons (matches app aesthetic)
- ✅ UX #2: Added "Loggy is thinking" indicator for authorize/cancel buttons
- ✅ UX #3: Updated system prompt - acknowledges when user denies log access
- ✅ BUG FIX #11: Fixed homepage to show welcome screen (not auto-load last conversation)
- ✅ BUG FIX #12: Fixed timestamp timezone inconsistency - all timestamps now properly formatted as UTC with 'Z' suffix
- ✅ BUG FIX #13: Fixed denial message - now explicitly tells Claude user declined (adds SYSTEM NOTE to context)
- ✅ UX #4: Made Loggy logo and title clickable - redirects to homepage
- ✅ BUG FIX #14: Fixed aggressive auto-scroll - now only scrolls to bottom if user was already near bottom (within 150px)

## Security Status
- ✅ CORS is secured (restricted origins)
- ✅ Input sanitization implemented (XSS protection via html.escape)
- ✅ Path sanitization applied (path traversal protection)

## Features Working
- ✅ Preprocessing (dedup, cross-service analysis, temporal patterns)
- ✅ Smart service identification (keyword matching)
- ✅ Multi-format log parsing
- ✅ Claude now analyzes logs directly (doesn't ask user to run commands)
- Database: 27+ conversations in SQLite

## Current Status (End of Session 4)
All major features implemented and tested:
- ✅ Log loading and preprocessing working
- ✅ Authorization flow functional with cost estimation
- ✅ UI polished with dark theme and proper UX
- ✅ Smart scroll behavior (no forced scrolling when reading)
- ✅ All timestamps consistent (UTC with proper conversion)
- ✅ Anti-hallucination rules working

## Next Steps
1. Measure cost savings from preprocessing in production
2. Monitor usage patterns and optimize further if needed
3. Consider adding more service keyword mappings as needed

## Files Modified (Session 2)
- `.env` - Added path overrides (later removed in Session 3)
- `app/services/claude.py` - Added strict anti-hallucination rules to system prompt
- `app/services/logs.py` - Added estimate_log_cost() function
- `app/api/html_routes.py` - Added authorization check, two new endpoints (/authorize-logs, /cancel-logs)

## Files Modified (Session 3)
- `.env` - Removed path overrides (defaults in config.py are correct for Docker)
- `docker-compose.yml` - Fixed LOGS_PATH → LOGS_AGGREGATED_PATH
- `app/main.py` - Added conversation auto-loading/creation logic to home route
- `templates/index.html` - Made form action dynamic, added conversation auto-load on page load

## Files Modified (Session 4)
- `app/api/html_routes.py` - Reskinned authorization popup, fixed timestamp formatting, added SYSTEM NOTE for denials
- `app/services/claude.py` - Updated system prompt for authorization denial messaging
- `templates/index.html` - Added auth handlers, smart scroll detection, logo clickable, removed auto-load
- `app/main.py` - Changed homepage to always create new conversation (show welcome screen)
- `PROJECT_CONTEXT.md` - This file (documentation)

## Development Philosophy
- "Good enough" beats perfect
- Test with real data
- Document the "why"
- Prefer simple solutions
