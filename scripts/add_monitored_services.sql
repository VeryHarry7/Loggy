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

-- Pre-populate common Unraid services (all disabled by default)
INSERT OR IGNORE INTO monitored_services (name, display_name, log_source, enabled) VALUES 
    ('jellyfin', 'Jellyfin Media Server', 'docker:jellyfin', 0),
    ('plex', 'Plex Media Server', 'docker:plex', 0),
    ('emby', 'Emby Media Server', 'docker:emby', 0),
    ('sabnzbd', 'SABnzbd', 'docker:sabnzbd', 0),
    ('nzbget', 'NZBGet', 'docker:nzbget', 0),
    ('qbittorrent', 'qBittorrent', 'docker:qbittorrent', 0),
    ('radarr', 'Radarr', 'docker:radarr', 0),
    ('sonarr', 'Sonarr', 'docker:sonarr', 0),
    ('sonarr-anime', 'Sonarr (Anime)', 'docker:sonarr-anime', 0),
    ('lidarr', 'Lidarr', 'docker:lidarr', 0),
    ('readarr', 'Readarr', 'docker:readarr', 0),
    ('prowlarr', 'Prowlarr', 'docker:prowlarr', 0),
    ('overseerr', 'Overseerr', 'docker:overseerr', 0),
    ('jellyseerr', 'Jellyseerr', 'docker:jellyseerr', 0),
    ('tautulli', 'Tautulli', 'docker:tautulli', 0),
    ('llama-cpp', 'Llama.cpp Server', 'docker:llama-cpp', 0),
    ('syslog', 'System Logs', 'file:/var/log/syslog', 0);

-- Verify migration
SELECT 'Migration complete. Services added:' AS status;
SELECT COUNT(*) AS total_services FROM monitored_services;
