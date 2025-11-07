# Release Preparation TODOs

**Date Created:** November 6, 2025
**Status:** Testing Phase → Pre-Release

---

## 🔒 CRITICAL: Personal Information Scrubbing

### Issue
The codebase currently contains references to the developer's personal setup (services, configurations, etc.) that should be removed or made configurable before public release.

### Actions Required

#### 1. Hardcoded Service Lists
**Files to Review:**
- `app/services/inference.py:47-50` - `AVAILABLE_SERVICES` list
- `app/services/claude.py` - System prompt examples
- `app/services/logs.py` - Service-specific keywords
- `app/services/query_analyzer.py` - Service keywords
- `app/api/html_routes.py` - Available services in UI

**Recommendation:**
- ✅ Keep common services (Jellyfin, Radarr, Sonarr, Prowlarr, SABnzbd) as examples
- ❌ Remove any user-specific service names
- 🔧 Make inference check **actual configured services** from database instead of hardcoded list
- 📝 Add note that users must add their services via Settings → User Context

**Implementation:**
```python
# BEFORE (current):
AVAILABLE_SERVICES = ['jellyfin', 'sabnzbd', 'radarr', ...]  # Hardcoded

# AFTER (proposed):
def get_available_services(db: Session) -> List[str]:
    """Get services that are actually configured by the user."""
    configured = ServicesService.get_all(db)
    return [s.name for s in configured]
```

#### 2. Example/Placeholder Text
**Files to Review:**
- `templates/settings.html` - Placeholder text mentions specific setup
  - "My Unraid server is named 'HomeServer'"
  - "I have Plex, Radarr/Sonarr, SABnzbd, Jellyfin"
  - GPU model references

**Recommendation:**
- Replace with generic examples
- Make it clear these are examples, not actual configuration

#### 3. Default Service List in Templates
**Files:**
- `app/api/html_routes.py` - Line with SABnzbd in available_services dict

**Recommendation:**
- Query database for configured services
- Show "No services configured" if empty
- Guide users to Settings → Services to add their setup

#### 4. Inference Service Improvements
**Current Issue:**
Test 3 shows inference suggesting "zabnzb" even though it's not configured. This happens because:
1. Inference uses hardcoded service list
2. Doesn't validate against actual configured services
3. Can suggest services the user doesn't have

**Fix Required:**
```python
# In send_message endpoint:
configured_services = [s.name for s in ServicesService.get_all(db)]
inference_result = InferenceService.analyze_intent(
    message,
    conversation_history,
    available_services=configured_services  # Pass actual services
)
```

---

## 🐛 Bugs Fixed in This Session

### Bug #8: Authorization Bypass ✅ FIXED
- **File:** `app/api/html_routes.py:356-357`
- **Issue:** Authorization only showed for queries >$0.05, bypassing for most queries
- **Fix:** Always require authorization when accessing logs

### Bug #9: Service Selector Form Error ✅ FIXED
- **File:** `templates/components/service_selector.html:106`
- **Issue:** `user_message` sent as JSON via hx-vals, but endpoint expects Form data
- **Fix:** Added hidden input field, updated hx-include

### Bug #10: Rate Limits Too Low ✅ FIXED
- **Files:** `app/api/html_routes.py` (multiple endpoints)
- **Changes:**
  - `/send-message`: 5/min → 10/min
  - `/new-conversation`: 3/min → 6/min
  - `/authorize-logs`: 5/min → 10/min

---

## 📋 Pre-Release Checklist

### Code Quality
- [ ] Remove/replace all personal setup references
- [ ] Make inference use database services list
- [ ] Add "Getting Started" documentation
- [ ] Test with completely empty database
- [ ] Ensure setup wizard/first-run experience works

### Documentation
- [ ] README with setup instructions
- [ ] Service configuration guide
- [ ] User Context best practices
- [ ] Docker deployment guide
- [ ] Environment variables documentation

### Testing
- [ ] Test with no services configured
- [ ] Test with only 1 service configured
- [ ] Test inference accuracy with various setups
- [ ] Test authorization flow thoroughly
- [ ] Test service selector UI edge cases
- [ ] Test rate limiting recovery

### Security
- [ ] Ensure no API keys in code
- [ ] Validate all user inputs
- [ ] Review authorization logic
- [ ] Check for SQL injection vectors
- [ ] Review XSS protections (already done Phase 1.3)

### Performance
- [ ] Monitor inference costs on various queries
- [ ] Verify preprocessing reduces tokens by 85%+
- [ ] Check database query performance
- [ ] Validate rate limits are reasonable

---

## 📝 Notes for Developer

### Current State (Nov 6, 2025)
- ✅ Backend fully functional
- ✅ Core AI services working
- ✅ Authorization flow fixed
- ✅ Icon dependencies complete
- ✅ Rate limits adjusted for testing
- ⚠️ Personal setup info needs scrubbing
- ⚠️ Inference should check configured services

### Recommended Next Steps
1. Complete current test round (Tests 2-5)
2. Implement dynamic service list in inference
3. Scrub personal info from examples
4. Write deployment documentation
5. Test with fresh database
6. Create Docker image
7. Deploy to production

---

## 🔍 Known Limitations

### Inference Service
- Currently suggests services from hardcoded list
- Doesn't check if service is actually configured
- May suggest unavailable services (like SABnzbd in Test 3)

**Workaround:** User can manually select from service selector UI

**Proper Fix:** Make inference query database for configured services

### User Context
- Currently optional
- Not enforced during onboarding
- Users might skip adding their setup info

**Recommendation:** Make User Context a required first step, or show prominent setup wizard on first run

---

**Last Updated:** November 6, 2025
**Next Review:** After Test Round 2 complete
