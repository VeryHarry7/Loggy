# Loggy Development TODO

## Testing Requirements Before Launch

### High Priority - Service Description Feature
**Test Case**: Verify that service name recognition works WITHOUT descriptions
- Add a service with a custom name (e.g., "testies") but NO description
- Submit query: "check testies logs" or "what's wrong with testies"
- **Expected**: AI should recognize "testies" as a valid service and load its logs
- **Current Concern**: User suspects name matching might depend on descriptions (it shouldn't)

**Implementation Notes**:
- Service names are validated against `InferenceService.available_services` list
- This list comes from `monitored_services` table in database
- Descriptions are passed to Haiku as CONTEXT only ("testies: [description]")
- Name matching should work via the available services list, NOT descriptions

**If Test Fails**:
- Check that service names are being passed correctly to inference
- Verify Haiku prompt includes service names in the "Available Services" section
- Ensure inference validates services against the database list

### Phase Completion Testing
- [ ] Test all UI flows for adding/editing services
- [ ] Test service description generation (async background task)
- [ ] Test manual description editing
- [ ] Verify Docker discovery fully removed (no socket access)
- [ ] Test inference with services that have NO descriptions
- [ ] Test inference with services that DO have descriptions

## Recent Changes (Session 2025-11-07)

### Removed Docker Socket Mount
**Commit**: Removed `/var/run/docker.sock` mount from docker-compose.yml

**Why**:
- Docker discovery feature was removed in commit `a600ace` for security
- No Python code accesses Docker API
- Container runs as non-root (UID 99) and can't access socket anyway
- Mounting unused socket = unnecessary attack surface

**Architecture Clarification**:
- Log collection script (`aggregate-logs-enhanced.sh`) runs on **HOST** via cron
- Script has native Docker access on host system
- Script can collect from `docker:containername` sources
- Loggy container only needs READ access to aggregated logs (via ro mount)
- No Docker socket needed in container

**Testing**: Verify `docker:jellyfin` works after this change (it should - nothing functional changed)

---

## Pre-Release Requirements

### Log Collection Monitoring System
**Status**: Not yet implemented
**Priority**: Required before v1.0 release

**Requirements**:
1. Add database columns to track collection health:
   ```sql
   ALTER TABLE monitored_services ADD COLUMN last_collected_at TIMESTAMP;
   ALTER TABLE monitored_services ADD COLUMN last_collection_status TEXT; -- 'success', 'failed', 'skipped'
   ALTER TABLE monitored_services ADD COLUMN last_collection_lines INTEGER;
   ```

2. Update `aggregate-logs-enhanced.sh` to write collection status back to database after each run

3. Add UI indicators in Settings → Services:
   - 🟢 Green: Collected within 25 hours
   - 🟡 Yellow: 25-48 hours (warning - collection may be failing)
   - 🔴 Red: >48 hours (stale - collection definitely failing)

4. Show collection error details in UI (from `last_collection_status`)

5. Add alert banner on main page if ANY service hasn't collected in >48 hours

**Why This Matters**: Users configure log sources on their host system. If paths are wrong or permissions fail, logs won't collect but users won't know until they try to query. This monitoring system provides immediate feedback about collection health.

## Known Issues
None currently

## Future Enhancements
- Consider adding service name aliases/synonyms for better recognition
- Allow users to specify keywords/tags for services beyond descriptions
