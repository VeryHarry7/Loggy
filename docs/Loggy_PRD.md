# Loggy - Master Product Requirements Document

**Version:** 2.0  
**Last Updated:** November 4, 2025  
**Project Name:** Loggy (Unraid Log Chat)  
**Current Status:** Phase 3 Complete, Phase 4.5 In Progress

---

## Executive Summary

Loggy is a self-hosted web application that enables conversational troubleshooting of an Unraid server through natural language chat with Claude AI. The system automatically includes relevant logs, maintains conversation history with intelligent context management, and tracks API costs.

### Current Implementation Status

| Phase | Status | Description |
|-------|--------|-------------|
| Phase 2: Backend | ✅ COMPLETE | API, database, Claude integration |
| Phase 3: Frontend | ✅ COMPLETE | HTMX UI, chat interface |
| Phase 4: Performance | ❌ NOT IMPLEMENTED | Cost optimization (documented but not coded) |
| Phase 4.5: Docker | ⚠️ PARTIAL | Scripts done, security not applied |
| Phase 5: Service UI | 📋 PLANNED | Settings interface |

### Success Metrics Achieved
- ✅ Functional chat interface with Claude
- ✅ Automatic log context inclusion  
- ✅ Conversation history and management
- ✅ Export to markdown
- ✅ Database-driven service configuration
- ⚠️ Cost optimization (needs Phase 4)
- ⚠️ Docker deployment (in progress)

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Architecture](#2-architecture)
3. [Database Schema](#3-database-schema)
4. [API Specification](#4-api-specification)
5. [Log Management](#5-log-management)
6. [Claude Integration](#6-claude-integration)
7. [Frontend](#7-frontend)
8. [Service Management](#8-service-management)
9. [Docker Deployment](#9-docker-deployment)
10. [Phase Implementation Status](#10-phase-implementation-status)
11. [Configuration](#11-configuration)

---

## 1. System Overview

### 1.1 Goals

Build a production-ready log analysis chat application that:
- Provides conversational troubleshooting via Claude AI
- Intelligently selects and preprocesses relevant logs
- Maintains cost-effective operation (<$10/month)
- Runs securely in Docker on Unraid
- Requires minimal maintenance

### 1.2 Core Principles

- **"Good enough" beats perfect** - Ship working features, optimize later
- **Test with real data** - Use actual server logs, not mocks
- **Document the "why"** - Explain decisions and trade-offs
- **Single user design** - No multi-tenancy complexity
- **Clarify-first** - Ask when uncertain (70 tokens) vs wrong logs (20,000+ tokens)

### 1.3 Target User

- IT professional with Docker/Linux experience
- Single user (server owner)
- Running Unraid with media stack (*arr suite, Jellyfin, etc.)
- Values: Time efficiency, cost control, privacy (self-hosted)

### 1.4 Non-Goals (Explicitly Out of Scope)

- Multi-user support / authentication
- Real-time log tailing (future enhancement)
- Multiple AI models (Claude only for now)
- Advanced analytics dashboards
- Automated alerting
- Log parsing for structured data

---

## 2. Architecture

### 2.1 Current Production Architecture

```
┌─────────────────────────────────────────────────┐
│                Unraid Server                     │
│                                                  │
│  ┌────────────────────────────────────────┐     │
│  │     Running Application (Port 5000)     │     │
│  │  ┌──────────────────────────────────┐  │     │
│  │  │  Frontend (HTMX + Tailwind)      │  │     │
│  │  └──────────┬───────────────────────┘  │     │
│  │             │                           │     │
│  │  ┌──────────▼───────────────────────┐  │     │
│  │  │  Backend API (FastAPI)           │  │     │
│  │  │  - Message handling              │  │     │
│  │  │  - Log loading (basic)           │  │     │
│  │  │  - Context management            │  │     │
│  │  └──────┬────────────┬──────────────┘  │     │
│  │         │            │                  │     │
│  │         ▼            ▼                  │     │
│  │    SQLite DB    Claude API             │     │
│  └─────────────────────────────────────────┘     │
│                                                  │
│  ┌────────────────────────────────────────┐     │
│  │  Database-Driven Log Collection        │     │
│  │  (Smart Script + Cron)                 │     │
│  └────────────────────────────────────────┘     │
└─────────────────────────────────────────────────┘
```

### 2.2 Directory Structure

```
/mnt/disks/UnCache/loggy/           # Current (development)
/mnt/user/appdata/loggy/             # Target (production)
├── data/
│   └── conversations.db            # SQLite database
├── logs/
│   └── aggregated/                 # Daily aggregated logs
│       ├── jellyfin-YYYYMMDD.log
│       ├── sabnzbd-YYYYMMDD.log
│       └── syslog-YYYYMMDD.log
├── exports/                        # Markdown exports
├── scripts/
│   ├── aggregate-logs.sh           # Smart log collection
│   └── manage-services.sh          # CLI service management
└── app/                            # Application code
    ├── api/                        # Route handlers
    ├── services/                   # Business logic
    └── templates/                  # Frontend
```

### 2.3 Technology Stack

| Component | Technology | Version | Status |
|-----------|-----------|---------|---------|
| Backend | FastAPI | 0.104.1 | ✅ Production |
| ORM | SQLAlchemy | 2.0.23 | ✅ Production |
| Database | SQLite | 3.35+ | ✅ Production |
| AI Client | Anthropic SDK | 0.72.0 | ✅ Production |
| Frontend | HTMX | 1.9.10 | ✅ Production |
| CSS | Tailwind CSS | 3.3+ (CDN) | ✅ Production |
| Server | Uvicorn | 0.24.0 | ✅ Production |
| Container | Docker | 20.10+ | ⚠️ In Progress |
| Python | Python | 3.11 | ✅ Production |

---

## 3. Database Schema

### 3.1 Core Tables

```sql
-- Conversations table
CREATE TABLE conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_archived BOOLEAN DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    total_cost REAL DEFAULT 0.0,
    summary TEXT NULL
);

-- Messages table
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    tokens_used INTEGER DEFAULT 0,
    log_files_included TEXT NULL,  -- JSON array
    cost REAL DEFAULT 0.0,
    preprocessed_summary TEXT NULL, -- For Phase 4 (future)
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

-- Service management table (Phase 4.5)
CREATE TABLE monitored_services (
    name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    log_source TEXT NOT NULL,       -- 'docker:container' or 'file:/path'
    enabled BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Exports tracking
CREATE TABLE exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    export_path TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    file_size INTEGER,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
```

### 3.2 Indexes

```sql
CREATE INDEX idx_conversations_updated ON conversations(updated_at DESC);
CREATE INDEX idx_conversations_archived ON conversations(is_archived);
CREATE INDEX idx_messages_conversation ON messages(conversation_id, timestamp);
CREATE INDEX idx_services_enabled ON monitored_services(enabled);
```

---

## 4. API Specification

### 4.1 Implemented Endpoints

| Method | Endpoint | Description | Status |
|--------|----------|-------------|--------|
| GET | `/api/health` | Health check | ✅ |
| GET | `/api/conversations` | List conversations | ✅ |
| POST | `/api/conversations` | Create conversation | ✅ |
| GET | `/api/conversations/{id}` | Get conversation | ✅ |
| POST | `/api/conversations/{id}/messages` | Send message | ✅ |
| POST | `/api/conversations/{id}/archive` | Archive | ✅ |
| POST | `/api/conversations/{id}/unarchive` | Unarchive | ✅ |
| DELETE | `/api/conversations/{id}` | Delete | ✅ |
| GET | `/api/stats` | Usage statistics | ✅ |
| GET | `/api/logs/search` | Search logs | ✅ |

### 4.2 HTML Endpoints (HTMX)

| Method | Endpoint | Description | Status |
|--------|----------|-------------|--------|
| GET | `/` | Main interface | ✅ |
| POST | `/html/send-message/{id}` | Send message | ✅ |
| GET | `/html/conversations-list` | Sidebar HTML | ✅ |
| GET | `/html/conversation/{id}` | Load messages | ✅ |
| GET | `/html/new-conversation` | Create empty | ✅ |
| POST | `/html/archive/{id}` | Archive | ✅ |
| POST | `/html/unarchive/{id}` | Unarchive | ✅ |
| DELETE | `/html/conversation/{id}` | Delete | ✅ |
| GET | `/html/export/{id}` | Download markdown | ✅ |
| GET | `/html/stats` | Stats modal | ✅ |

---

## 5. Log Management

### 5.1 Current Implementation (Basic)

**Location:** `app/services/logs.py`

```python
# Current: Simple keyword matching
KEYWORD_MAP = {
    'jellyfin': ['jellyfin', 'transcode', 'playback', 'ffmpeg'],
    'sabnzbd': ['sabnzbd', 'download', 'usenet', 'nzb'],
    'radarr': ['radarr', 'movie', 'import'],
    # ...
}

# Loads full logs, filters errors/warnings if >100KB
# Result: 919KB → 25KB but no intelligent analysis
```

### 5.2 Smart Log Collection (Implemented)

**Database-driven script that never needs updating:**

```bash
#!/bin/bash
# aggregate-logs.sh - Reads from monitored_services table

sqlite3 "$DB" "SELECT name, log_source FROM monitored_services WHERE enabled=1" | \
while IFS='|' read -r name source; do
    if [[ "$source" == docker:* ]]; then
        container="${source#docker:}"
        docker logs "$container" --since 24h --timestamps 2>&1 > "$LOG_DIR/${name}-${DATE}.log"
    elif [[ "$source" == file:* ]]; then
        filepath="${source#file:}"
        cp "$filepath" "$LOG_DIR/${name}-${DATE}.log"
    fi
done
```

### 5.3 Planned Enhancement: Intent-Based Analysis (Phase 5)

**Problem:** Users want natural language ("media is buffering") not keywords

**Solution:** Intent recognition with clarification strategy

```python
# Future implementation
class IntentAnalyzer:
    def analyze(self, message: str, conversation_history: List[Message]) -> IntentResult:
        # Returns:
        # - confidence: 0.0 to 1.0
        # - likely_services: ["jellyfin", "sabnzbd"]  
        # - strategy: "load_logs" | "confirm_then_load" | "clarify_first"
        
        # Decision tree:
        # >0.8 confidence → Load logs immediately
        # 0.5-0.8 → Quick confirm: "Checking Jellyfin logs, correct?"
        # <0.5 → Clarify: "Which service: media, downloads, or system?"
```

**Cost impact:** Clarification = 70 tokens ($0.0002) vs wrong logs = 20,000+ tokens ($0.06+)

---

## 6. Claude Integration

### 6.1 Current Configuration

- **Model:** claude-sonnet-4-20250514
- **Pricing:** $3/M input tokens, $15/M output tokens
- **Max tokens:** 4096 per request
- **Context limit:** 30 recent messages (older summarized)
- **Current cost:** ~$0.03-0.20 per request (varies widely)

### 6.2 Context Management Strategy

```python
def build_context_for_claude(conversation_id, new_message):
    """Three-tier context approach"""
    
    # Tier 1: Last 30 messages (full detail)
    # Tier 2: Messages 31+ (summarized - cached)
    # Tier 3: Relevant logs (filtered)
    
    if len(all_messages) <= 30:
        context_messages = all_messages
    else:
        summary = get_or_create_summary(old_messages)
        context_messages = [summary_message] + recent_30_messages
    
    logs = load_logs_for_message(new_message)  # Currently basic
    
    return build_final_context(context_messages, logs)
```

### 6.3 Planned Optimization (Phase 4 - Not Implemented)

**Goal:** Reduce tokens by 85-95% through preprocessing

```python
# PLANNED BUT NOT CODED:
class LogPreprocessor:
    def process(self, raw_logs: Dict[str, str]) -> Dict[str, str]:
        # 1. Error pattern detection
        # 2. Cross-service correlation  
        # 3. Temporal analysis (bursts)
        # 4. Deduplication
        # 5. Severity classification
        # Result: 25KB → 2-3KB summaries
        
class QueryAnalyzer:
    def is_stats_query(self, message: str) -> bool:
        # Detect when user just wants numbers
        # Skip log loading entirely for stats
```

---

## 7. Frontend

### 7.1 Implementation

**Technology:** HTMX + Tailwind CSS (CDN)  
**Pattern:** HTML-over-the-wire (server renders fragments)  
**Location:** `templates/index.html`

### 7.2 Features

- ✅ Chat interface with auto-scroll
- ✅ Conversation sidebar (active/archived)
- ✅ Message display with markdown
- ✅ Token/cost tracking per message
- ✅ Archive/delete/export buttons
- ✅ Stats modal
- ✅ Loading states
- ✅ Keyboard shortcuts (Ctrl+Enter)

### 7.3 Known Issues

- No input sanitization (XSS vulnerable)
- Stats endpoint loads ALL conversations (slow at scale)
- No pagination for 100+ conversations
- Mobile UI not optimized

---

## 8. Service Management

### 8.1 Current Implementation

**Database-driven configuration:**

```sql
-- 23 common services pre-populated (all disabled by default)
INSERT INTO monitored_services (name, display_name, log_source, enabled) VALUES 
    ('jellyfin', 'Jellyfin Media Server', 'docker:jellyfin', 0),
    ('plex', 'Plex Media Server', 'docker:plex', 0),
    ('sabnzbd', 'SABnzbd', 'docker:sabnzbd', 0),
    -- ... etc
```

**CLI Management (until UI exists):**

```bash
# Enable/disable services
./manage-services.sh enable jellyfin radarr
./manage-services.sh disable plex
./manage-services.sh status
```

### 8.2 Planned UI (Phase 5)

```
┌──────────────────────────────────────┐
│  Monitored Services                   │
├──────────────────────────────────────┤
│  ☑ Jellyfin     (docker:jellyfin)     │
│  ☑ SABnzbd      (docker:sabnzbd)      │
│  ☐ Plex         (docker:plex)         │
│  [Save Changes]                       │
└──────────────────────────────────────┘
```

---

## 9. Docker Deployment

### 9.1 Security Requirements (Phase 4.5)

| Security Item | Current | Target | Priority |
|---------------|---------|--------|----------|
| CORS | allow_origins=["*"] | Restricted IPs | 🔴 HIGH |
| Input validation | Length only | HTML escaping | 🔴 HIGH |
| Path sanitization | None | Path traversal protection | 🔴 HIGH |
| Container user | Root | UID 99 (nobody) | 🟡 MEDIUM |
| API key storage | Plain .env | Encrypted | 🟡 MEDIUM |

### 9.2 Docker Configuration

**Port:** 8181 (external) → 5000 (internal)

**Volumes:**
```yaml
volumes:
  - /mnt/user/appdata/loggy/data:/app/data:rw           # Database
  - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro # Logs (read-only)
  - /mnt/user/appdata/loggy/exports:/app/exports:rw      # Exports
```

### 9.3 Installation Strategy

```bash
#!/bin/bash
# One-command installation (planned)

# 1. Check prerequisites (Docker, docker-compose)
# 2. Create directory structure
# 3. Deploy smart aggregation script
# 4. Initialize database with services
# 5. Setup User Scripts integration (if available)
# 6. Create .env with proper permissions
# 7. Start container
```

---

## 10. Phase Implementation Status

### Phase 2: Backend ✅ COMPLETE
- All services implemented and working
- Database schema complete
- API endpoints functional
- Claude integration working
- Cost tracking implemented

### Phase 3: Frontend ✅ COMPLETE
- Full chat interface
- Conversation management
- Export functionality
- Stats modal
- All UI features working

### Phase 4: Performance Optimization ❌ NOT IMPLEMENTED
**Documented but no code exists**

Planned features:
- Intelligent log preprocessing (25KB → 2-3KB)
- Smart query detection
- Cross-service pattern analysis
- 85-95% cost reduction

**Why skipped:** Decided to prioritize containerization for distribution

### Phase 4.5: Docker Containerization ⚠️ IN PROGRESS

| Component | Status | Notes |
|-----------|--------|-------|
| Smart scripts | ✅ Complete | Database-driven |
| Service management | ✅ Complete | CLI tools work |
| Security hardening | ❌ Not applied | CORS still open |
| Docker files | ⚠️ Created | Not tested |
| Container build | ❌ Not done | |
| Installation script | 📋 Planned | |

### Phase 5: Settings UI 📋 PLANNED
- Web interface for service management
- Auto-detection of containers
- Custom service addition
- Visual log testing

### Phase 6: Intent-Based Analysis 📋 FUTURE
- Natural language understanding
- Clarification-first strategy
- Context-aware responses

---

## 11. Configuration

### 11.1 Environment Variables

```bash
# Required
ANTHROPIC_API_KEY=sk-ant-api03-...

# Paths (defaults shown)
LOGGY_ROOT=/mnt/user/appdata/loggy
DATABASE_PATH=/mnt/user/appdata/loggy/data/conversations.db
LOGS_PATH=/mnt/user/appdata/loggy/logs/aggregated
EXPORTS_PATH=/mnt/user/appdata/loggy/exports

# Optional
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
TZ=America/Los_Angeles
```

### 11.2 System Requirements

- **Unraid:** 6.9+ with Docker support
- **CPU:** 2+ cores recommended
- **RAM:** 1GB minimum
- **Storage:** 500MB for app + logs
- **Network:** Internet access for Claude API

### 11.3 Cost Estimates

| Usage Level | Monthly Cost | Details |
|-------------|--------------|---------|
| Light (10 conv/month) | ~$1-3 | Without Phase 4 optimization |
| Medium (50 conv/month) | ~$5-15 | Current implementation |
| Heavy (200+ conv/month) | ~$20-60 | Needs Phase 4 optimization |

With Phase 4 optimization (future): 85-95% reduction

---

## Next Immediate Steps

1. **Apply security fixes** (Phase 4.5 Part 1)
   - Fix CORS configuration
   - Add input sanitization
   - Implement path traversal protection

2. **Test Docker build** (Phase 4.5 Part 3)
   - Build container
   - Test with current code
   - Verify log access

3. **Measure actual costs**
   - Query database for real metrics
   - Determine if Phase 4 needed urgently

4. **Decision point:**
   - Release v1.0 with basic implementation
   - OR implement Phase 4 optimization first

---

## Appendix: Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Frontend | HTMX over React | Simplicity, no build process |
| Database | SQLite over Postgres | Single user, good enough |
| Log collection | Smart script over Docker socket | Security, no root access needed |
| Service config | Database-driven | Never needs script updates |
| Optimization | Deferred Phase 4 | Get working first, optimize later |
| Keywords | Simple matching over AI | Good enough for now |
| Port | 8181 over 5000 | Avoid conflicts |

---

## Document History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | Oct 30, 2025 | Initial PRD |
| 1.1 | Oct 30, 2025 | Path variables update |
| 1.2 | Nov 1, 2025 | Intent analysis addendum |
| 1.3 | Nov 2, 2025 | Docker containerization plan |
| 2.0 | Nov 4, 2025 | Master consolidation, current state update |

---

## END OF MASTER PRD
