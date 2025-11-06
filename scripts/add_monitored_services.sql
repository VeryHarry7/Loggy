-- Migration: Add monitored_services table for Phase 4.5
-- This table enables database-driven log collection

CREATE TABLE IF NOT EXISTS monitored_services (
    name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    log_source TEXT NOT NULL,
    enabled BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_services_enabled ON monitored_services(enabled);

-- NOTE: No services are pre-populated.
-- Users should add services manually through the Settings UI or via the ServicesService API.
-- The table starts empty by design.

-- Example of how to add a service manually:
-- INSERT INTO monitored_services (name, display_name, log_source, enabled) VALUES
--     ('jellyfin', 'Jellyfin Media Server', 'docker:jellyfin', 0);

-- Verify migration
SELECT 'Migration complete. Table created.' AS status;
SELECT COUNT(*) AS total_services FROM monitored_services;
