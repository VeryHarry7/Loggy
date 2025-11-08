#!/bin/bash
# Loggy Smart Log Aggregation Script
# Reads service configuration from database - never needs manual updates!
# Collects logs from Docker containers and system logs

set -euo pipefail

# Configuration
# Set these via environment variables or override when calling this script
LOGGY_DB="${LOGGY_DB:-/var/lib/loggy/data/conversations.db}"
LOG_DIR="${LOG_DIR:-/var/lib/loggy/logs/aggregated}"
RETENTION_DAYS=30
DATE_SUFFIX=$(date -u +%Y%m%d)
ERROR_LOG="${LOG_DIR}/collection-errors-${DATE_SUFFIX}.log"

# Create log directory
mkdir -p "$LOG_DIR"

# Initialize error log
echo "[$(date -u)] Starting log collection" > "$ERROR_LOG"
echo "Database: $LOGGY_DB" >> "$ERROR_LOG"
echo "Log directory: $LOG_DIR" >> "$ERROR_LOG"
echo "" >> "$ERROR_LOG"

# Check if database exists
if [ ! -f "$LOGGY_DB" ]; then
    echo "[$(date -u)] ERROR: Database not found at $LOGGY_DB" >> "$ERROR_LOG"
    exit 1
fi

# Check if monitored_services table exists
if ! sqlite3 "$LOGGY_DB" "SELECT name FROM sqlite_master WHERE type='table' AND name='monitored_services'" 2>/dev/null | grep -q monitored_services; then
    echo "[$(date -u)] ERROR: monitored_services table not found" >> "$ERROR_LOG"
    echo "Run database migration first" >> "$ERROR_LOG"
    exit 1
fi

# Get count of enabled services
ENABLED_COUNT=$(sqlite3 "$LOGGY_DB" "SELECT COUNT(*) FROM monitored_services WHERE enabled=1" 2>/dev/null)
echo "[$(date -u)] Found $ENABLED_COUNT enabled service(s)" >> "$ERROR_LOG"

if [ "$ENABLED_COUNT" -eq 0 ]; then
    echo "[$(date -u)] WARNING: No services enabled for log collection" >> "$ERROR_LOG"
    echo "Enable services with: /mnt/disks/UnCache/loggy/scripts/manage-services.sh enable <service>" >> "$ERROR_LOG"
    exit 0
fi

# Collect logs for each enabled service
sqlite3 "$LOGGY_DB" "SELECT name, log_source FROM monitored_services WHERE enabled=1" 2>>"$ERROR_LOG" | \
while IFS='|' read -r name source; do
    echo "[$(date -u)] Processing: $name (source: $source)" >> "$ERROR_LOG"
    
    if [[ "$source" == docker:* ]]; then
        # Docker container logs
        container="${source#docker:}"
        output_file="$LOG_DIR/${name}-${DATE_SUFFIX}.log"
        
        if docker ps -a --format '{{.Names}}' | grep -q "^${container}$"; then
            # Collect last 24 hours with timestamps
            if docker logs "$container" --since 24h --timestamps 2>&1 > "$output_file"; then
                line_count=$(wc -l < "$output_file")
                file_size=$(du -h "$output_file" | cut -f1)
                echo "  ✓ Collected $line_count lines ($file_size)" >> "$ERROR_LOG"
            else
                echo "  ✗ Failed to collect logs from $container" >> "$ERROR_LOG"
            fi
        else
            echo "  ✗ Container not found: $container" >> "$ERROR_LOG"
        fi
        
    elif [[ "$source" == file:* ]]; then
        # File-based logs
        filepath="${source#file:}"
        output_file="$LOG_DIR/${name}-${DATE_SUFFIX}.log"
        
        if [ -f "$filepath" ]; then
            # For syslog, extract today's entries
            if [[ "$filepath" == *"syslog"* ]]; then
                grep "$(date -u '+%b %_d')" "$filepath" 2>/dev/null > "$output_file" || true
                line_count=$(wc -l < "$output_file")
                echo "  ✓ Extracted $line_count lines from syslog" >> "$ERROR_LOG"
            else
                # For other files, just copy
                cp "$filepath" "$output_file" 2>>"$ERROR_LOG"
                echo "  ✓ Copied log file" >> "$ERROR_LOG"
            fi
        else
            echo "  ✗ File not found: $filepath" >> "$ERROR_LOG"
        fi
        
    else
        echo "  ✗ Unknown source type: $source" >> "$ERROR_LOG"
    fi
done

# Cleanup old logs (older than RETENTION_DAYS)
echo "" >> "$ERROR_LOG"
echo "[$(date -u)] Cleaning up logs older than $RETENTION_DAYS days..." >> "$ERROR_LOG"
deleted_count=$(find "$LOG_DIR" -name "*.log" -mtime +$RETENTION_DAYS -type f | wc -l)
find "$LOG_DIR" -name "*.log" -mtime +$RETENTION_DAYS -type f -delete
echo "  ✓ Deleted $deleted_count old log file(s)" >> "$ERROR_LOG"

# Summary
echo "" >> "$ERROR_LOG"
total_size=$(du -sh "$LOG_DIR" | cut -f1)
file_count=$(find "$LOG_DIR" -name "*-${DATE_SUFFIX}.log" -type f | wc -l)
echo "[$(date -u)] Collection complete" >> "$ERROR_LOG"
echo "Total storage: $total_size" >> "$ERROR_LOG"
echo "Files collected today: $file_count" >> "$ERROR_LOG"

# Exit successfully
exit 0
