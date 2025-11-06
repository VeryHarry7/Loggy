# Phase 1.1: Settings Database Schema

**Date Completed:** November 5, 2025
**Status:** ✅ Complete
**Time Taken:** ~1 hour
**Impact:** HIGH - Foundation for all settings functionality

---

## Overview

Created the database infrastructure for application settings, including the Settings table, migration script, and a comprehensive settings service. This is the foundation for the Settings UI and user customization features.

---

## What Was Built

### 1. Settings Model (`app/models/schema.py`)

Added `Settings` table to the database schema with the following structure:

```python
class Settings(Base):
    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    category = Column(String(50), nullable=False)  # 'service', 'context', 'app', 'ai'
    data_type = Column(String(20), nullable=False)  # 'string', 'boolean', 'json', 'integer', 'float'
    updated_at = Column(String, nullable=False)
    description = Column(Text, nullable=True)
```

**Features:**
- Primary key on `key` for fast lookups
- Category-based organization
- Type information for automatic conversion
- Timestamp tracking for auditing
- Descriptions for user-friendly UI
- Check constraints for data validation
- Index on category for fast filtering

---

### 2. Migration Script (`app/migrations/add_settings_table.py`)

**Features:**
- ✅ Idempotent (safe to run multiple times)
- ✅ Creates table if it doesn't exist
- ✅ Adds 10 default settings automatically
- ✅ Creates index on category
- ✅ Clear console output
- ✅ Proper error handling

**Usage:**
```bash
python app/migrations/add_settings_table.py /app/data/conversations.db
```

**Output:**
```
Running settings migration on database: /app/data/conversations.db
  Creating settings table...
  Settings table created successfully
  Adding default settings...
  Added 10 default settings
✓ Settings migration completed successfully
```

---

### 3. Settings Service (`app/services/settings.py`)

Comprehensive service layer for settings management with automatic type conversion.

**Methods:**

**Basic CRUD:**
- `get(db, key)` - Get Settings object
- `get_value(db, key, default)` - Get typed value with default
- `get_by_category(db, category)` - Get all settings in category
- `get_all(db)` - Get all settings
- `set(db, key, value)` - Update setting
- `create(db, key, value, category, data_type, description)` - Create setting
- `delete(db, key)` - Delete setting

**Convenience Methods:**
- `update_user_context(db, context)` - Update user context
- `get_user_context(db)` - Get user context
- `is_inference_enabled(db)` - Check if inference is enabled
- `is_preprocessing_enabled(db)` - Check if preprocessing is enabled
- `get_ai_provider(db)` - Get active AI provider

**Helper Methods:**
- `get_all_as_dict(db)` - Get all settings as dictionary with typed values

**Type Conversion:**
- Automatic conversion between string storage and Python types
- Supports: `string`, `boolean`, `integer`, `float`, `json`
- JSON validation on storage
- Safe defaults on conversion errors

**Example Usage:**
```python
from app.services.settings import SettingsService

# Get typed values
enable_inference = SettingsService.get_value(db, 'enable_inference', False)  # -> bool
max_tokens = SettingsService.get_value(db, 'max_tokens_per_request', 4096)  # -> int

# Update settings
SettingsService.set(db, 'user_context', "Hardware: Intel i7, 64GB RAM")
SettingsService.set(db, 'enable_inference', True)

# Convenience methods
context = SettingsService.get_user_context(db)
if SettingsService.is_inference_enabled(db):
    # Use inference system
    pass
```

---

## Default Settings

### Context Settings (2)

| Key | Value | Type | Description |
|-----|-------|------|-------------|
| `user_context` | "" | string | User environment context for Claude |
| `context_suggestions` | [array] | json | Suggested information to include in context |

### App Settings (5)

| Key | Default | Type | Description |
|-----|---------|------|-------------|
| `log_retention_days` | 30 | integer | Days to keep log files |
| `max_log_size_kb` | 500 | integer | Max log size to load per request (KB) |
| `enable_log_preprocessing` | true | boolean | Enable intelligent log preprocessing |
| `max_tokens_per_request` | 4096 | integer | Max tokens per Claude API request |
| `enable_inference` | true | boolean | Use AI inference for log selection |

### AI Settings (3)

| Key | Default | Type | Description |
|-----|---------|------|-------------|
| `ai_provider` | "claude" | string | Active AI provider |
| `claude_model` | "claude-sonnet-4-20250514" | string | Claude model for main chat |
| `inference_model` | "claude-haiku-4-20250514" | string | Model for intent inference |

---

## Database Schema

### Settings Table

```sql
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    category TEXT NOT NULL,
    data_type TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    description TEXT,
    CHECK (category IN ('service', 'context', 'app', 'ai')),
    CHECK (data_type IN ('string', 'boolean', 'json', 'integer', 'float'))
);

CREATE INDEX idx_settings_category ON settings(category);
```

**Constraints:**
- Primary key on `key` (unique, indexed)
- `category` must be one of: `service`, `context`, `app`, `ai`
- `data_type` must be one of: `string`, `boolean`, `json`, `integer`, `float`
- Index on `category` for fast category filtering

---

## Testing & Verification

**Migration Test:**
```bash
✓ Table created successfully
✓ 10 default settings added
✓ Schema matches design
✓ Indexes created
```

**Data Verification:**
```bash
✓ All 10 settings present
✓ Correct categories assigned
✓ Correct data types assigned
✓ Type conversion working
✓ JSON parsing working
```

**Type Conversion Test:**
```python
✓ Boolean: 'true' -> True
✓ Integer: '4096' -> 4096
✓ JSON: '[...]' -> list with 6 items
✓ String: preserved as-is
```

---

## Files Created/Modified

| File | Status | Lines | Description |
|------|--------|-------|-------------|
| `app/models/schema.py` | Modified | +21 | Added Settings model |
| `app/migrations/add_settings_table.py` | Created | 154 | Migration script |
| `app/services/settings.py` | Created | 306 | Settings service |
| `verify_settings.py` | Created | 72 | Verification script (testing only) |

**Total Code:** ~481 lines

---

## Benefits

### For Development
- ✅ Clean separation: database ↔ service ↔ routes
- ✅ Type-safe settings access
- ✅ Easy to add new settings
- ✅ Automatic type conversion
- ✅ Validation at database level

### For Users (Future)
- ✅ Settings UI will read from this table
- ✅ Changes persist across restarts
- ✅ Categories organize settings logically
- ✅ Descriptions help understand each setting

### For Features
- ✅ User context ready for Claude integration
- ✅ Inference toggle ready for Phase 3
- ✅ Preprocessing toggle ready
- ✅ AI provider selection ready for Phase 6
- ✅ Foundation for all customization

---

## Integration Points

### Current Integration (Immediate)
None yet - this is pure infrastructure.

### Planned Integration (Phase 1.2-1.5)

**1. Settings UI (Phase 1.2-1.4):**
```python
# Routes will use SettingsService
@router.get("/settings")
def settings_page(db: Session = Depends(get_db)):
    settings = SettingsService.get_all(db)
    return render_template("settings.html", settings=settings)

@router.post("/settings/update")
def update_setting(key: str, value: str, db: Session = Depends(get_db)):
    SettingsService.set(db, key, value)
    return {"status": "success"}
```

**2. Claude Service (User Context):**
```python
# In ClaudeService.chat()
user_context = SettingsService.get_user_context(db)
if user_context:
    system_prompt = f"""You are Loggy...

    USER'S ENVIRONMENT:
    {user_context}
    """
```

**3. Inference System (Phase 3):**
```python
# In InferenceService
if SettingsService.is_inference_enabled(db):
    result = self.analyze_intent(message)
else:
    result = self.keyword_matching(message)
```

**4. Log Processing:**
```python
# In LogService
if SettingsService.is_preprocessing_enabled(db):
    logs = preprocess_logs(raw_logs)
else:
    logs = raw_logs
```

---

## Migration Path

### Fresh Installation
1. Run `add_settings_table.py`
2. Table created with all 10 defaults
3. Ready to use immediately

### Existing Installation
1. Run `add_settings_table.py`
2. Checks if table exists
3. Only creates if missing
4. Only adds settings that don't exist
5. Safe to run multiple times

### Docker Integration
Add to `docker-entrypoint.sh`:
```bash
# Run migrations
python /app/app/migrations/add_token_columns.py
python /app/app/migrations/add_settings_table.py  # NEW

# Start application
exec "$@"
```

---

## Next Steps (Phase 1.2)

With the database foundation complete, we can now build:

1. **Settings UI - Services Tab** (Phase 1.2)
   - List monitored services
   - Enable/disable services
   - Auto-detect containers
   - Add custom services

2. **Settings UI - Context Tab** (Phase 1.3)
   - Large text field for user context
   - Suggestions for what to include
   - Character count
   - Save functionality

3. **Settings UI - App Settings Tab** (Phase 1.4)
   - Display all app settings
   - Edit/save functionality
   - Validation
   - Restart notification if needed

4. **Navigation Integration** (Phase 1.5)
   - Add settings link to main UI
   - Settings icon
   - Settings page template

---

## Success Criteria

- [x] Settings table created in database
- [x] Migration script runs successfully
- [x] 10 default settings added
- [x] Settings service provides CRUD operations
- [x] Type conversion works correctly
- [x] JSON parsing works correctly
- [x] Convenience methods work
- [x] Idempotent migration
- [x] Proper error handling
- [x] Clear documentation

**Status:** ✅ ALL SUCCESS CRITERIA MET

---

## Known Issues

None. Phase 1.1 is complete and stable.

---

## Performance Notes

**Database:**
- Settings table is small (10-50 rows expected)
- Primary key on `key` ensures fast lookups
- Category index speeds up filtering
- No performance concerns

**Type Conversion:**
- Happens in Python (not database)
- Minimal overhead (< 1ms per setting)
- Safe error handling with defaults

**Memory:**
- All settings fit in memory easily
- Could cache if needed (overkill for now)

---

## Security Considerations

**Validated:**
- ✅ Check constraints prevent invalid categories
- ✅ Check constraints prevent invalid data types
- ✅ JSON parsing validates structure
- ✅ Type conversion has safe defaults

**Future Considerations:**
- Sensitive settings (API keys) should be masked in UI
- Consider encryption for sensitive values (future)
- Audit log for setting changes (future)

---

**END OF PHASE 1.1 DOCUMENTATION**

*Ready for Phase 1.2: Service Management UI*
