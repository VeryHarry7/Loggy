#!/bin/bash
# ============================================
# Loggy Smart Log Aggregation Script (Enhanced)
# Database-driven log collection with improved error handling
# ============================================

set -euo pipefail

# Colors for output (when running interactively)
if [ -t 1 ]; then
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    RED='\033[0;31m'
    BLUE='\033[0;34m'
    NC='\033[0m'
else
    GREEN=''
    YELLOW=''
    RED=''
    BLUE=''
    NC=''
fi

# Configuration
# Set these via environment variables or override when calling this script
LOGGY_DB="${LOGGY_DB:-/var/lib/loggy/data/conversations.db}"
LOG_DIR="${LOG_DIR:-/var/lib/loggy/logs/aggregated}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
COLLECTION_HOURS="${COLLECTION_HOURS:-24}"  # How many hours of logs to collect
DATE_SUFFIX=$(date -u +%Y%m%d)
ERROR_LOG="${LOG_DIR}/collection-errors-${DATE_SUFFIX}.log"
DRY_RUN="${DRY_RUN:-false}"

# Statistics
STATS_SUCCESS=0
STATS_FAILED=0
STATS_SKIPPED=0
STATS_TOTAL_LINES=0
STATS_TOTAL_SIZE=0

# Functions
log_msg() {
    local level="$1"
    shift
    local msg="$*"
    local timestamp=$(date -u '+%Y-%m-%d %H:%M:%S')

    echo "[${timestamp}] [${level}] ${msg}" >> "$ERROR_LOG"

    case "$level" in
        INFO)
            echo -e "${BLUE}[INFO]${NC} ${msg}"
            ;;
        SUCCESS)
            echo -e "${GREEN}[SUCCESS]${NC} ${msg}"
            ;;
        WARN)
            echo -e "${YELLOW}[WARN]${NC} ${msg}"
            ;;
        ERROR)
            echo -e "${RED}[ERROR]${NC} ${msg}"
            ;;
    esac
}

check_prerequisites() {
    local errors=0

    # Check database exists
    if [ ! -f "$LOGGY_DB" ]; then
        log_msg ERROR "Database not found at: $LOGGY_DB"
        errors=$((errors + 1))
    fi

    # Check if sqlite3 is available
    if ! command -v sqlite3 &> /dev/null; then
        log_msg ERROR "sqlite3 command not found - install sqlite3 package"
        errors=$((errors + 1))
    fi

    # Check if Docker is available (warn only, not fatal)
    if ! command -v docker &> /dev/null; then
        log_msg WARN "Docker command not found - Docker log collection will fail"
        log_msg WARN "Install Docker or ensure Docker socket is accessible"
    elif ! docker ps &> /dev/null 2>&1; then
        log_msg WARN "Docker daemon not accessible"
        log_msg WARN "Docker log collection may fail - check permissions"
    fi

    # Check if monitored_services table exists
    if ! sqlite3 "$LOGGY_DB" "SELECT name FROM sqlite_master WHERE type='table' AND name='monitored_services'" 2>/dev/null | grep -q monitored_services; then
        log_msg ERROR "monitored_services table not found in database"
        log_msg ERROR "Run database migration first"
        errors=$((errors + 1))
    fi

    return $errors
}

collect_docker_logs() {
    local name="$1"
    local container="$2"
    local output_file="$3"

    # Check if container exists
    if ! docker ps -a --format '{{.Names}}' | grep -q "^${container}$"; then
        log_msg WARN "  Container not found: ${container}"
        STATS_SKIPPED=$((STATS_SKIPPED + 1))
        return 1
    fi

    # Check if container is running
    if ! docker ps --format '{{.Names}}' | grep -q "^${container}$"; then
        log_msg WARN "  Container exists but is not running: ${container}"
        STATS_SKIPPED=$((STATS_SKIPPED + 1))
        return 1
    fi

    if [ "$DRY_RUN" = "true" ]; then
        log_msg INFO "  [DRY RUN] Would collect logs from: ${container}"
        return 0
    fi

    # Collect logs with timestamps
    if docker logs "$container" --since "${COLLECTION_HOURS}h" --timestamps 2>&1 > "$output_file"; then
        local line_count=$(wc -l < "$output_file")
        local file_size=$(du -h "$output_file" | cut -f1)

        log_msg SUCCESS "  Collected ${line_count} lines (${file_size})"

        STATS_SUCCESS=$((STATS_SUCCESS + 1))
        STATS_TOTAL_LINES=$((STATS_TOTAL_LINES + line_count))
        return 0
    else
        log_msg ERROR "  Failed to collect logs from ${container}"
        STATS_FAILED=$((STATS_FAILED + 1))
        return 1
    fi
}

collect_file_logs() {
    local name="$1"
    local filepath="$2"
    local output_file="$3"

    # Check if file exists
    if [ ! -f "$filepath" ]; then
        log_msg WARN "  File not found: ${filepath}"
        STATS_SKIPPED=$((STATS_SKIPPED + 1))
        return 1
    fi

    # Check if file is readable
    if [ ! -r "$filepath" ]; then
        log_msg ERROR "  File not readable: ${filepath} (check permissions)"
        STATS_FAILED=$((STATS_FAILED + 1))
        return 1
    fi

    if [ "$DRY_RUN" = "true" ]; then
        log_msg INFO "  [DRY RUN] Would collect logs from: ${filepath}"
        return 0
    fi

    # For syslog, extract today's entries
    if [[ "$filepath" == *"syslog"* ]]; then
        local date_pattern=$(date -u '+%b %_d')
        if grep "$date_pattern" "$filepath" 2>/dev/null > "$output_file"; then
            local line_count=$(wc -l < "$output_file")
            log_msg SUCCESS "  Extracted ${line_count} lines from syslog"
            STATS_SUCCESS=$((STATS_SUCCESS + 1))
            STATS_TOTAL_LINES=$((STATS_TOTAL_LINES + line_count))
            return 0
        else
            log_msg WARN "  No matching syslog entries found for today"
            STATS_SKIPPED=$((STATS_SKIPPED + 1))
            return 1
        fi
    else
        # For other files, copy them
        if cp "$filepath" "$output_file" 2>>"$ERROR_LOG"; then
            local line_count=$(wc -l < "$output_file" 2>/dev/null || echo 0)
            local file_size=$(du -h "$output_file" | cut -f1)
            log_msg SUCCESS "  Copied log file: ${line_count} lines (${file_size})"
            STATS_SUCCESS=$((STATS_SUCCESS + 1))
            STATS_TOTAL_LINES=$((STATS_TOTAL_LINES + line_count))
            return 0
        else
            log_msg ERROR "  Failed to copy log file"
            STATS_FAILED=$((STATS_FAILED + 1))
            return 1
        fi
    fi
}

cleanup_old_logs() {
    log_msg INFO "Cleaning up logs older than ${RETENTION_DAYS} days..."

    if [ "$DRY_RUN" = "true" ]; then
        local would_delete=$(find "$LOG_DIR" -name "*.log" -mtime +$RETENTION_DAYS -type f 2>/dev/null | wc -l)
        log_msg INFO "  [DRY RUN] Would delete ${would_delete} old log file(s)"
        return 0
    fi

    local deleted_count=$(find "$LOG_DIR" -name "*.log" -mtime +$RETENTION_DAYS -type f 2>/dev/null | wc -l)
    find "$LOG_DIR" -name "*.log" -mtime +$RETENTION_DAYS -type f -delete 2>/dev/null || true
    log_msg SUCCESS "Deleted ${deleted_count} old log file(s)"
}

print_summary() {
    local total_services=$((STATS_SUCCESS + STATS_FAILED + STATS_SKIPPED))
    local total_size=$(du -sh "$LOG_DIR" 2>/dev/null | cut -f1 || echo "unknown")
    local file_count=$(find "$LOG_DIR" -name "*-${DATE_SUFFIX}.log" -type f 2>/dev/null | wc -l)

    echo ""
    echo "=========================================="
    echo "  Log Collection Summary"
    echo "=========================================="
    echo "Services processed:   ${total_services}"
    echo "  ✓ Successful:       ${STATS_SUCCESS}"
    echo "  ✗ Failed:           ${STATS_FAILED}"
    echo "  ⊘ Skipped:          ${STATS_SKIPPED}"
    echo ""
    echo "Total lines collected: ${STATS_TOTAL_LINES}"
    echo "Total storage used:    ${total_size}"
    echo "Files collected today: ${file_count}"
    echo "=========================================="
    echo ""

    # Log summary to error log as well
    log_msg INFO "Summary: ${STATS_SUCCESS} successful, ${STATS_FAILED} failed, ${STATS_SKIPPED} skipped"
    log_msg INFO "Total lines: ${STATS_TOTAL_LINES}, Storage: ${total_size}"
}

# Main execution
main() {
    echo "=========================================="
    echo "  Loggy Log Aggregation"
    echo "=========================================="
    echo "Database:    $LOGGY_DB"
    echo "Log dir:     $LOG_DIR"
    echo "Retention:   $RETENTION_DAYS days"
    echo "Collection:  Last $COLLECTION_HOURS hours"
    if [ "$DRY_RUN" = "true" ]; then
        echo "Mode:        DRY RUN (no files will be created/deleted)"
    fi
    echo "=========================================="
    echo ""

    # Create log directory
    mkdir -p "$LOG_DIR"

    # Initialize error log
    echo "=========================================" > "$ERROR_LOG"
    log_msg INFO "Starting log collection"
    log_msg INFO "Database: $LOGGY_DB"
    log_msg INFO "Log directory: $LOG_DIR"
    echo "" >> "$ERROR_LOG"

    # Check prerequisites
    if ! check_prerequisites; then
        log_msg ERROR "Prerequisites check failed - exiting"
        exit 1
    fi

    # Get enabled services
    local enabled_count=$(sqlite3 "$LOGGY_DB" "SELECT COUNT(*) FROM monitored_services WHERE enabled=1" 2>/dev/null)
    log_msg INFO "Found ${enabled_count} enabled service(s)"

    if [ "$enabled_count" -eq 0 ]; then
        log_msg WARN "No services enabled for log collection"
        log_msg INFO "Enable services in Loggy Settings or with manage-services.sh"
        exit 0
    fi

    echo ""

    # Collect logs for each enabled service
    # Use process substitution instead of pipe to preserve variable updates
    while IFS='|' read -r name source; do
        log_msg INFO "Processing: ${name} (source: ${source})"

        local output_file="$LOG_DIR/${name}-${DATE_SUFFIX}.log"

        if [[ "$source" == docker:* ]]; then
            # Docker container logs
            local container="${source#docker:}"
            collect_docker_logs "$name" "$container" "$output_file"

        elif [[ "$source" == file:* ]]; then
            # File-based logs
            local filepath="${source#file:}"
            collect_file_logs "$name" "$filepath" "$output_file"

        else
            log_msg ERROR "  Unknown source type: ${source}"
            STATS_FAILED=$((STATS_FAILED + 1))
        fi
    done < <(sqlite3 "$LOGGY_DB" "SELECT name, log_source FROM monitored_services WHERE enabled=1" 2>>"$ERROR_LOG")

    echo ""

    # Cleanup old logs
    cleanup_old_logs

    # Print summary
    print_summary

    # Exit with appropriate code
    if [ $STATS_FAILED -gt 0 ]; then
        log_msg WARN "Collection completed with ${STATS_FAILED} error(s)"
        log_msg INFO "Check error log: ${ERROR_LOG}"
        exit 1
    else
        log_msg SUCCESS "Collection completed successfully"
        exit 0
    fi
}

# Run main function
main "$@"
