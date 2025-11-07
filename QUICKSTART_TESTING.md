# Loggy v1.0 - Quick Start Testing Guide
**For:** Integration testing and validation
**Estimated Time:** 2-3 hours

---

## 🚀 QUICK START

### Step 1: Environment Setup (10 minutes)

```bash
# 1. Navigate to project
cd /workspace

# 2. Install dependencies (if not already installed)
pip install -r requirements.txt

# 3. Set API key
export ANTHROPIC_API_KEY="sk-ant-..."

# 4. Run database migration
python3 migrations/add_analysis_metadata.py

# 5. Verify migration
sqlite3 loggy.db "PRAGMA table_info(messages);" | grep analysis_metadata
# Should show: analysis_metadata|TEXT|1||0
```

### Step 2: Create Sample Log Files (15 minutes)

```bash
# Create logs directory
mkdir -p /workspace/logs/aggregated

# Create sample jellyfin logs
cat > /workspace/logs/aggregated/jellyfin-20251106.log <<'EOF'
2025-11-06T14:32:15 [INFO] Jellyfin starting up
2025-11-06T14:32:20 [ERROR] Buffer underrun detected during playback
2025-11-06T14:32:21 [WARN] Transcoding process stalled
2025-11-06T14:32:25 [INFO] Attempting recovery
2025-11-06T14:32:30 [ERROR] Buffer underrun detected during playback
2025-11-06T14:32:35 [ERROR] Buffer underrun detected during playback
2025-11-06T14:32:40 [INFO] Playback resumed successfully
2025-11-06T14:33:00 [ERROR] Timeout connecting to transcode service
2025-11-06T14:33:05 [CRITICAL] Transcoding service crashed
EOF

# Create sample nginx logs
cat > /workspace/logs/aggregated/nginx-20251106.log <<'EOF'
2025-11-06T14:32:00 [INFO] nginx started
2025-11-06T14:32:30 [ERROR] Connection timeout to backend
2025-11-06T14:32:35 [ERROR] Connection timeout to backend
2025-11-06T14:33:00 [ERROR] Connection timeout to backend
2025-11-06T14:33:05 [ERROR] Backend service unreachable
EOF

# Create sample syslog
cat > /workspace/logs/aggregated/syslog-20251106.log <<'EOF'
Nov  6 14:32:00 server kernel: disk read error
Nov  6 14:32:15 server kernel: disk timeout
Nov  6 14:33:00 server kernel: filesystem remounted read-only
EOF
```

### Step 3: Start Application (5 minutes)

```bash
# Start server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# In another terminal, verify health
curl http://localhost:8000/health
# Should return: {"status":"healthy"}
```

---

## 🧪 TEST SCENARIOS

### Test 1: Inference Service Selection (10 minutes)

**Goal:** Verify AI correctly identifies relevant services

**Test Cases:**

```bash
# Test 1a: Clear service identification
Message: "Why is Jellyfin buffering during playback?"
Expected:
  - Inference identifies: ["jellyfin"]
  - Confidence: >0.8
  - Mode: smart_summary
  - Auto-loads logs

# Test 1b: Multiple services
Message: "Downloads keep failing with connection errors"
Expected:
  - Inference identifies: ["sabnzbd", "radarr", "sonarr"]
  - Confidence: 0.5-0.8
  - Shows confirmation or clarification

# Test 1c: Vague query
Message: "Something is slow"
Expected:
  - Inference shows clarification
  - Fallback to manual selector
  - User can choose services
```

**How to Test:**
1. Open http://localhost:8000
2. Create new conversation
3. Send test message
4. Observe inference behavior
5. Check logs for: `🤖 Running inference...`

**Success Criteria:**
- ✅ Inference runs without errors
- ✅ Correct services identified (>80% accuracy)
- ✅ Appropriate confidence levels
- ✅ Fallback works when needed

---

### Test 2: Pattern Detection (15 minutes)

**Goal:** Verify PatternAnalyzer groups errors correctly

**Test Cases:**

```bash
# Using the sample logs created above
Message: "What errors are in the Jellyfin logs?"

Expected Output Should Include:
  - Pattern: "Buffer underrun detected" - 3 occurrences
  - Pattern: "Timeout connecting" - 1 occurrence
  - Pattern: "Transcoding service crashed" - 1 occurrence
  - Context variants detected
  - Significance assessed (normal/degrading/critical)
```

**How to Test:**
1. Send message requesting Jellyfin analysis
2. Check Claude's response for pattern analysis section
3. Verify errors are grouped, not repeated
4. Check for "## Pattern Analysis: jellyfin" section

**Success Criteria:**
- ✅ Duplicate errors grouped into patterns
- ✅ Occurrence counts accurate
- ✅ Context variants identified
- ✅ Significance assessed correctly

---

### Test 3: Query-Based Filtering (10 minutes)

**Goal:** Verify QueryAnalyzer filters to relevant lines

**Test Cases:**

```bash
# Test 3a: Specific query
Message: "Show me buffer errors in Jellyfin"
Expected:
  - Only buffer-related lines included
  - Other lines filtered out
  - Context lines (±3) preserved

# Test 3b: General query
Message: "What's happening with Jellyfin?"
Expected:
  - All lines included (no filtering)
  - Full context preserved
```

**How to Test:**
1. Check Claude response for "🔍 Query-Based Filtering Applied"
2. Verify filtered content is relevant
3. Check logs for: `✓ Query-based filtering applied`

**Success Criteria:**
- ✅ Filtering applied when appropriate
- ✅ Relevant lines kept
- ✅ Context preserved
- ✅ ~50% additional reduction

---

### Test 4: Metadata Headers (5 minutes)

**Goal:** Verify Claude receives proper context

**Test Case:**

```bash
Message: "Analyze Jellyfin logs from today"

Expected in Claude's context:
=== LOG ANALYSIS CONTEXT ===
Services Loaded: jellyfin
Files Analyzed: 1 file(s)
  Files: jellyfin-20251106.log
Time Range: 1 day
Analysis Mode: Smart Summary (~10% tokens)
Preprocessing: Applied (error extraction, deduplication, pattern detection)
Service Selection Confidence: 95%
===========================
```

**How to Test:**
1. Send message
2. Check if Claude mentions specific files/services
3. Verify Claude doesn't give contradictory responses
4. Check for confusion about what it's seeing

**Success Criteria:**
- ✅ Metadata header present in context
- ✅ Claude references specific files correctly
- ✅ No contradictory statements
- ✅ Clear understanding of what was analyzed

---

### Test 5: Manual Selection Fallback (10 minutes)

**Goal:** Verify fallback UI works when inference unavailable

**Test Cases:**

```bash
# Test 5a: Simulate Haiku failure
# (Temporarily use invalid API key or mock error)

Expected:
  - Service selector UI appears
  - All services listed
  - Time range selector works
  - Mode selector works
  - Cost estimate updates

# Test 5b: User override
# (After inference runs, user wants different services)

Expected:
  - User can override inference
  - Manual selection works
  - Metadata tracks manual_selection: true
```

**How to Test:**
1. Send message
2. Wait for service selector to appear
3. Select services manually
4. Choose time range and mode
5. Verify cost updates dynamically
6. Submit and verify analysis runs

**Success Criteria:**
- ✅ Selector UI displays correctly
- ✅ All options functional
- ✅ Cost estimation accurate
- ✅ Submission works
- ✅ Analysis completes

---

### Test 6: Authorization Popup (5 minutes)

**Goal:** Verify enhanced authorization shows details

**Test Case:**

```bash
Message: "Analyze last 7 days of Jellyfin and Nginx logs"
# (Should exceed $0.05 threshold)

Expected Popup Shows:
  - Services: jellyfin, nginx
  - Files: X file(s)
  - Mode: Smart Summary (~10% tokens, preprocessed)
  - Size: ~XXX KB (~87% reduction applied)
  - Estimated cost: $X.XXXX (~X,XXX tokens)
```

**How to Test:**
1. Send message that loads many logs
2. Wait for authorization popup
3. Verify all fields present and accurate
4. Check layout and styling

**Success Criteria:**
- ✅ All fields display correctly
- ✅ Mode shown with description
- ✅ Size and reduction percentage shown
- ✅ Cost estimate accurate
- ✅ Professional appearance

---

### Test 7: Dynamic Context Expansion (10 minutes)

**Goal:** Verify Claude can request more context

**Test Cases:**

```bash
# Test 7a: Request more context
User: "What errors are in Jellyfin logs?"
Claude: [Lists errors]
User: "Show me more context around line 4523"

Expected:
  - Claude can request context expansion
  - LogService.expand_context() called
  - Additional lines returned
  - Formatted with line numbers

# Test 7b: Search logs
User: "Search for 'buffer' in the logs"

Expected:
  - LogService.search_log_for_pattern() called
  - Matching sections returned with context
```

**How to Test:**
1. Have conversation about logs
2. Ask for specific line ranges
3. Ask to search for patterns
4. Verify formatted output appears

**Success Criteria:**
- ✅ Context expansion works
- ✅ Line numbers shown
- ✅ Search functionality works
- ✅ Formatted output readable

---

### Test 8: Cross-Service Correlation (10 minutes)

**Goal:** Verify TimeNormalizer enables correlation

**Test Case:**

```bash
# Using sample logs with synchronized errors
Message: "What errors occurred around 14:33:00?"

Expected:
  - TimeNormalizer parses all formats
  - Events from multiple services correlated
  - Timeline shows:
    14:33:00 [jellyfin] Timeout connecting
    14:33:00 [nginx] Connection timeout
    14:33:05 [jellyfin] Service crashed
    14:33:05 [nginx] Backend unreachable
```

**How to Test:**
1. Create logs with simultaneous errors
2. Ask about specific time period
3. Verify Claude correlates events
4. Check for cross-service pattern detection

**Success Criteria:**
- ✅ Timestamps normalized
- ✅ Events correlated by time
- ✅ Cross-service patterns detected
- ✅ Timeline coherent

---

### Test 9: Log Rotation Handling (15 minutes)

**Goal:** Verify rotation doesn't break continuity

**Test Cases:**

```bash
# Test 9a: Simulate rotation
1. Analyze jellyfin-20251106.log
2. "Rotate" file: mv jellyfin-20251106.log jellyfin-20251106.log.1
3. Create new jellyfin-20251106.log
4. Continue conversation

Expected:
  - LogRotationHandler finds .1 file
  - References maintained
  - Continuity preserved

# Test 9b: Check rotation detection
Expected:
  - Content hash mismatch detected
  - Rotated file found by hash
  - User notified of rotation
```

**How to Test:**
1. Start conversation with logs
2. Manually rotate log files
3. Continue conversation
4. Verify system finds rotated files

**Success Criteria:**
- ✅ Rotated files found
- ✅ Content hash matching works
- ✅ Continuity maintained
- ✅ User informed if needed

---

### Test 10: Cost Accuracy (10 minutes)

**Goal:** Verify cost estimates match actual costs

**Test Case:**

```bash
# For each test above:
1. Note estimated cost from authorization popup
2. Complete analysis
3. Check actual cost from usage_data
4. Calculate accuracy: |estimated - actual| / actual

Target: <10% error
```

**How to Test:**
1. Enable detailed logging
2. Compare estimates to actual
3. Track across multiple queries
4. Calculate average error rate

**Success Criteria:**
- ✅ Cost estimates within 10% of actual
- ✅ Token counts accurate
- ✅ No unexpected charges
- ✅ Consistent accuracy

---

## 📊 PERFORMANCE BENCHMARKS

### Target Metrics

| Metric | Target | Test Method |
|--------|--------|-------------|
| Inference Latency | <500ms | Time from message send to inference complete |
| Preprocessing Speed | <2s for 100KB | Time to preprocess typical log set |
| Token Reduction | 85-95% | Compare original vs. preprocessed size |
| Pattern Detection | <1s for 1000 lines | Time to analyze and group patterns |
| Query Filtering | 50-70% additional | Compare before/after filtering |
| Memory Usage | <150MB | Monitor during processing |
| Inference Accuracy | >80% | Manual validation of service selection |

### How to Measure

```bash
# 1. Enable performance logging
export LOG_LEVEL=DEBUG

# 2. Monitor metrics in logs
tail -f logs/app.log | grep PERF

# 3. Check memory usage
ps aux | grep uvicorn

# 4. Time operations
# Look for log entries like:
# [PERF] ✅ Request completed in 2.34s | Tokens: 12,450 | Cost: $0.0234
```

---

## 🐛 KNOWN ISSUES TO CHECK

### Potential Edge Cases

1. **Empty Log Files**
   - Test with zero-byte files
   - Verify graceful handling

2. **Malformed Timestamps**
   - Test with invalid date formats
   - Verify fallback behavior

3. **Very Large Logs** (>10MB)
   - Test memory usage
   - Verify chunking works

4. **Unicode in Logs**
   - Test with non-ASCII characters
   - Verify encoding handling

5. **Concurrent Requests**
   - Test multiple simultaneous queries
   - Verify no race conditions

6. **API Key Missing**
   - Test without ANTHROPIC_API_KEY
   - Verify clear error message

7. **Database Locked**
   - Test concurrent writes
   - Verify retry logic

8. **Haiku Timeout**
   - Simulate slow API response
   - Verify fallback triggers

---

## ✅ VALIDATION CHECKLIST

### Functional Tests
- [ ] Inference selects correct services
- [ ] Pattern detection groups errors
- [ ] Query filtering removes irrelevant lines
- [ ] Metadata headers appear correctly
- [ ] Manual selection works
- [ ] Authorization popup shows details
- [ ] Context expansion works
- [ ] Cross-service correlation works
- [ ] Log rotation handling works
- [ ] Cost estimates are accurate

### Performance Tests
- [ ] Inference latency <500ms
- [ ] Preprocessing <2s for 100KB
- [ ] Token reduction 85-95%
- [ ] Memory usage <150MB
- [ ] Pattern detection <1s
- [ ] Query filtering 50-70% reduction

### UI Tests
- [ ] Service selector displays correctly
- [ ] Authorization popup formatted well
- [ ] Cost updates dynamically
- [ ] All buttons functional
- [ ] Error messages clear
- [ ] Loading states appropriate

### Edge Case Tests
- [ ] Empty logs handled
- [ ] Invalid timestamps handled
- [ ] Large logs processed
- [ ] Unicode characters work
- [ ] Concurrent requests work
- [ ] Missing API key detected
- [ ] Database errors caught

---

## 🎉 SUCCESS CRITERIA

**Loggy v1.0 is READY FOR PRODUCTION when:**

1. ✅ All 10 test scenarios pass
2. ✅ Performance benchmarks met
3. ✅ No critical bugs found
4. ✅ Edge cases handled gracefully
5. ✅ UI renders correctly
6. ✅ Documentation complete
7. ✅ Costs validated accurate
8. ✅ Token reduction verified

**Estimated Testing Time:** 2-3 hours for complete validation

**Next Steps After Testing:**
1. Fix any bugs found
2. Document any limitations
3. Update user guide
4. Tag v1.0 release
5. Deploy to production!

---

**Last Updated:** November 6, 2025
**Status:** Ready for Integration Testing
**Good Luck! 🚀**
