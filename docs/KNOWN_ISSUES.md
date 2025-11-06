# Loggy Known Issues

**Last Updated:** November 6, 2025

---

## 🔴 HIGH PRIORITY - For Inference Phase

### Claude Log Analysis Confusion

**Status:** Known Issue - To be addressed in Phase 3 (Inference)
**Discovered:** November 6, 2025
**Severity:** Medium - Affects user trust, but infrastructure is sound

#### The Problem

Claude provides inconsistent and contradictory responses when analyzing logs:

**Example from actual conversation:**
```
User: "Show me errors from the last 3 days on jellyfin"

Claude Response 1: "33 Jellyfin errors found vs 97 Sonarr errors"
Claude Response 2: "Logs span roughly 14 hours from Nov 4th 12:39 PM to Nov 5th 2:14 AM"
Claude Response 3: "Only about 14 hours from jellyfin-20251105.log file"
Claude Response 4: "I don't actually have access to your Jellyfin logs"
```

#### Root Causes

1. **Log Preprocessing** - The `preprocess_logs()` function summarizes logs heavily (~85% reduction), which may confuse Claude about what it's actually seeing

2. **Lack of Metadata** - Claude doesn't receive clear information about:
   - Which log files were loaded
   - What date range they cover
   - How many days of logs are included
   - Whether logs were truncated

3. **Keyword Matching Issues** - Current keyword matching loads unrelated services (loaded Sonarr when user only asked for Jellyfin)

4. **Hallucination** - When given partial/summarized data, Claude fills in gaps with plausible-sounding but incorrect information

#### What Works Correctly

✅ **Infrastructure is sound:**
- Log files have correct dates (all 2025, no 2024 files)
- Time range extraction works correctly ("last 3 days" → loads 3 files)
- File sizes are reasonable (358KB for 3 days, under 500KB limit)
- All 3 days of logs should be loaded successfully
- Container has latest code deployed

✅ **Technical implementation:**
- `LogService.extract_time_range()` - working ✅
- `LogService.load_logs_for_message()` - working ✅
- Multi-day log loading - working ✅
- Volume mounts - correct ✅

#### Impact

**User Experience:**
- Confusing responses that contradict themselves
- Reduced trust in analysis accuracy
- Unclear what logs are actually being analyzed
- False information about dates/services

**Does NOT Impact:**
- Log collection (still working)
- Log storage (all logs saved correctly)
- Time range functionality (loads correct number of days)
- Container operation (stable and healthy)

#### Solution Path (Phase 3: Inference)

When implementing the inference system, address this by:

1. **Better Service Selection**
   - Use AI inference instead of keyword matching
   - Only load logs for services actually mentioned
   - Example: "jellyfin errors" → only Jellyfin logs, not Sonarr

2. **Log Context Metadata**
   - Add metadata header to log context:
   ```
   LOGS PROVIDED:
   - Service: jellyfin
   - Files: jellyfin-20251103.log, jellyfin-20251104.log, jellyfin-20251105.log
   - Date Range: Nov 3-5, 2025 (3 days)
   - Total Size: 358KB (preprocessed to ~54KB)
   - Preprocessing: Yes (error extraction + deduplication)
   ```

3. **Improved Prompting**
   - Explicitly tell Claude what logs it has
   - Instruct Claude to reference metadata before analyzing
   - Add warning if logs were truncated or limited

4. **Date Range Awareness**
   - Pass explicit start/end dates to Claude
   - Include note about timezone (container uses PST)
   - Clarify "3 days ago" means specific dates

5. **Validation Step**
   - After inference, show user what will be loaded:
     - "I'll check Jellyfin logs from Nov 3-5 (3 days). Continue?"
   - Prevents loading wrong services
   - Sets clear expectations

#### Workarounds (Current)

For now, users can:
1. Be specific about service names in queries
2. Treat Claude's date references skeptically
3. Ask for specific dates if precision matters
4. Cross-reference Claude's analysis with actual log files if critical

#### Testing Needed (Post-Inference)

- [ ] Verify only requested services are loaded
- [ ] Confirm Claude correctly reports date ranges
- [ ] Test with various time ranges (1 day, 3 days, 1 week)
- [ ] Ensure Claude doesn't hallucinate log contents
- [ ] Validate metadata is included in Claude's context
- [ ] Check Claude references metadata in responses

---

## 🟡 MEDIUM PRIORITY

### Conversation Analytics Removed from UI

**Status:** Fixed - November 6, 2025
**Issue:** Analytics card was showing at top of every conversation
**Resolution:** Removed from template, tracking still active in database

---

## 🟡 MEDIUM PRIORITY - Security Considerations

### Auto-Detect Docker Containers Feature

**Status:** Active Feature - Security Trade-off
**Discovered:** November 6, 2025
**Severity:** Medium - Requires Docker socket access

#### The Feature

The Settings → Services tab includes an "Auto-Detected Containers" section that:
- Automatically discovers running Docker containers
- Suggests them for quick-add to monitored services
- Uses `docker ps` command via mounted Docker socket

#### Security Implications

**Current Implementation:**
```yaml
# docker-compose.yml
volumes:
  - /var/run/docker.sock:/var/run/docker.sock:rw
```

**Risk:** Docker socket access grants container significant privileges:
- Can list all containers on the host
- Can inspect container configurations
- With `:rw` access, could potentially manipulate other containers
- Escal

ation risk if Loggy container is compromised

**Mitigation Strategies (Future):**

1. **Option 1: Make it optional**
   - Add setting to disable auto-detection
   - Mount socket only when feature is enabled
   - Default: disabled for security-conscious users

2. **Option 2: Read-only access**
   - Change to `:ro` in docker-compose.yml
   - Still allows listing/inspection
   - Prevents container manipulation

3. **Option 3: Remove feature entirely**
   - Manual service configuration only
   - Most secure approach
   - Slightly less convenient UX

#### Current Recommendation

For now, feature remains active as:
- It's convenient for initial setup
- Most self-hosted users trust their environment
- Unraid users commonly mount Docker socket

**For security-conscious deployments:**
- Consider commenting out the socket mount in docker-compose.yml
- Service auto-detection will silently fail (no error shown)
- Manual service configuration still works perfectly

#### Future Work

- [ ] Add toggle in App Settings to enable/disable feature
- [ ] Change to read-only socket mount (`:ro`)
- [ ] Add warning in UI when feature is active
- [ ] Document security implications in README

---

## 🟢 LOW PRIORITY

### Multiple Docker Image Names

**Status:** Cleaned up - November 6, 2025
**Issue:** Had 3 different images (loggy:latest, workspace_loggy:latest, loggy-loggy:latest)
**Resolution:** Consolidated to single `workspace_loggy:latest` image via docker-compose

---

## 📝 Notes for Future Development

### Inference Phase Considerations (from roadmap)

When implementing Phase 3, also consider:

- **Should inference suggest time ranges?**
  - Example: "Recurring issue detected, suggest checking last week"

- **How to handle ambiguous temporal requests?**
  - Example: "when did this start?" → may need progressive expansion

- **Clarification prompts when historical context needed**
  - Example: "I see errors today, but should I check earlier days?"

- **Cost optimization for large time range requests**
  - Warn user if "last month" would load 30 days of logs
  - Suggest starting with smaller range

---

**END OF KNOWN ISSUES**
