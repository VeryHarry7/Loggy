#!/bin/bash
# ============================================
# Loggy Docker Entrypoint Script
# Handles initialization, migrations, and startup
# ============================================

set -e

echo "=========================================="
echo "Loggy v${APP_VERSION:-unknown} - Starting"
echo "=========================================="

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Function to log messages
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check environment variables
log_info "Checking environment configuration..."

if [ -z "$ANTHROPIC_API_KEY" ]; then
    log_error "ANTHROPIC_API_KEY is not set!"
    log_error "Please set this environment variable to use Loggy."
    log_error "You can set it in your .env file or docker-compose.yml"
    exit 1
fi

log_info "✓ ANTHROPIC_API_KEY is configured"

# Set default paths if not provided
export DATABASE_PATH="${DATABASE_PATH:-/app/data/conversations.db}"
export LOGS_AGGREGATED_PATH="${LOGS_AGGREGATED_PATH:-/app/logs}"
export EXPORTS_PATH="${EXPORTS_PATH:-/app/exports}"

log_info "Configuration:"
log_info "  Database: $DATABASE_PATH"
log_info "  Logs: $LOGS_AGGREGATED_PATH"
log_info "  Exports: $EXPORTS_PATH"

# Create necessary directories
log_info "Creating directories..."
mkdir -p /app/data /app/logs /app/exports

# Check if database exists
DB_DIR=$(dirname "$DATABASE_PATH")
if [ ! -f "$DATABASE_PATH" ]; then
    log_info "Database not found. This appears to be a fresh installation."
    log_info "Database will be initialized on first API call."
else
    log_info "✓ Existing database found: $DATABASE_PATH"

    # Get database size
    DB_SIZE=$(du -h "$DATABASE_PATH" | cut -f1)
    log_info "  Database size: $DB_SIZE"

    # Check if Alembic migrations exist and should be run
    if [ -d "/app/alembic" ] && [ -f "/app/alembic.ini" ]; then
        log_info "Checking for pending database migrations..."

        # Check if alembic_version table exists
        if sqlite3 "$DATABASE_PATH" "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version';" | grep -q "alembic_version"; then
            CURRENT_VERSION=$(sqlite3 "$DATABASE_PATH" "SELECT version_num FROM alembic_version LIMIT 1;" 2>/dev/null || echo "none")

            if [ "$CURRENT_VERSION" != "none" ]; then
                log_info "  Current schema version: $CURRENT_VERSION"
            else
                log_warn "  No migration version found. Skipping auto-migration."
                log_warn "  Run migrations manually if needed: alembic upgrade head"
            fi
        else
            log_info "  This database was created without Alembic migrations."
            log_info "  Skipping auto-migration. Database will use current schema."
        fi
    fi
fi

# Check volume mounts
log_info "Checking volume mounts..."

if [ ! -d "$LOGS_AGGREGATED_PATH" ]; then
    log_warn "Logs directory not found: $LOGS_AGGREGATED_PATH"
    log_warn "Log analysis features will not work until logs are available."
    mkdir -p "$LOGS_AGGREGATED_PATH"
fi

if [ ! -d "$EXPORTS_PATH" ]; then
    log_info "Creating exports directory: $EXPORTS_PATH"
    mkdir -p "$EXPORTS_PATH"
fi

# Check Docker socket access (optional feature)
if [ -e "/var/run/docker.sock" ]; then
    if docker ps >/dev/null 2>&1; then
        log_info "✓ Docker socket access: Available"
        log_info "  Container management features enabled"
    else
        log_warn "Docker socket mounted but not accessible"
        log_warn "Container management features will be limited"
    fi
else
    log_info "Docker socket not mounted (optional feature)"
fi

# Display startup banner
echo ""
echo "=========================================="
echo "  Starting Loggy Application Server"
echo "=========================================="
echo ""
log_info "Health check endpoint: http://localhost:5000/api/health"
log_info "Web interface will be available on configured port"
echo ""

# Execute the main command (passed as arguments)
exec "$@"
