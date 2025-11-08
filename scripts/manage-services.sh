#!/bin/bash
# Loggy Service Management Script
# Manage which services have their logs collected

set -euo pipefail

# Set via environment variable or override when calling this script
DB="${DB:-/var/lib/loggy/data/conversations.db}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

usage() {
    echo "Loggy Service Management"
    echo ""
    echo "Usage: $0 <command> [services...]"
    echo ""
    echo "Commands:"
    echo "  list              Show all available services"
    echo "  status            Show currently enabled services"
    echo "  enable <service>  Enable log collection for service(s)"
    echo "  disable <service> Disable log collection for service(s)"
    echo "  add <name> <display> <source>  Add custom service"
    echo ""
    echo "Examples:"
    echo "  $0 list"
    echo "  $0 enable jellyfin radarr sonarr"
    echo "  $0 disable plex"
    echo "  $0 add minecraft 'Minecraft Server' 'docker:minecraft'"
    exit 1
}

# Check if database exists
if [ ! -f "$DB" ]; then
    echo -e "${RED}Error: Database not found at $DB${NC}"
    exit 1
fi

# Check if monitored_services table exists
if ! sqlite3 "$DB" "SELECT name FROM sqlite_master WHERE type='table' AND name='monitored_services'" | grep -q monitored_services; then
    echo -e "${RED}Error: monitored_services table not found${NC}"
    echo "Run the database migration first: sqlite3 $DB < add_monitored_services.sql"
    exit 1
fi

case "${1:-}" in
    list)
        echo "Available Services:"
        echo "==================="
        sqlite3 -header -column "$DB" "
            SELECT 
                name,
                display_name as 'Display Name',
                CASE enabled WHEN 1 THEN '✓' ELSE ' ' END as 'Enabled',
                log_source as 'Source'
            FROM monitored_services 
            ORDER BY name
        "
        ;;
    
    status)
        echo "Enabled Services:"
        echo "================="
        ENABLED=$(sqlite3 "$DB" "SELECT name FROM monitored_services WHERE enabled=1")
        if [ -z "$ENABLED" ]; then
            echo -e "${YELLOW}No services enabled${NC}"
            echo ""
            echo "Enable services with: $0 enable <service>"
        else
            echo "$ENABLED" | while read -r service; do
                echo -e "${GREEN}✓${NC} $service"
            done
        fi
        ;;
    
    enable)
        if [ $# -lt 2 ]; then
            echo -e "${RED}Error: Specify at least one service to enable${NC}"
            echo "Usage: $0 enable <service> [service2...]"
            exit 1
        fi
        
        shift
        for service in "$@"; do
            # Check if service exists
            if sqlite3 "$DB" "SELECT name FROM monitored_services WHERE name='$service'" | grep -q "$service"; then
                sqlite3 "$DB" "UPDATE monitored_services SET enabled=1, updated_at=CURRENT_TIMESTAMP WHERE name='$service'"
                echo -e "${GREEN}✓${NC} Enabled: $service"
            else
                echo -e "${RED}✗${NC} Service not found: $service"
                echo "  Available services: $0 list"
            fi
        done
        ;;
    
    disable)
        if [ $# -lt 2 ]; then
            echo -e "${RED}Error: Specify at least one service to disable${NC}"
            echo "Usage: $0 disable <service> [service2...]"
            exit 1
        fi
        
        shift
        for service in "$@"; do
            sqlite3 "$DB" "UPDATE monitored_services SET enabled=0, updated_at=CURRENT_TIMESTAMP WHERE name='$service'"
            echo -e "${YELLOW}✗${NC} Disabled: $service"
        done
        ;;
    
    add)
        if [ $# -ne 4 ]; then
            echo -e "${RED}Error: Invalid syntax for add${NC}"
            echo "Usage: $0 add <name> <display_name> <log_source>"
            echo "Example: $0 add minecraft 'Minecraft Server' 'docker:minecraft'"
            exit 1
        fi
        
        NAME="$2"
        DISPLAY="$3"
        SOURCE="$4"
        
        # Check if already exists
        if sqlite3 "$DB" "SELECT name FROM monitored_services WHERE name='$NAME'" | grep -q "$NAME"; then
            echo -e "${YELLOW}Service '$NAME' already exists${NC}"
        else
            sqlite3 "$DB" "INSERT INTO monitored_services (name, display_name, log_source, enabled) VALUES ('$NAME', '$DISPLAY', '$SOURCE', 0)"
            echo -e "${GREEN}✓${NC} Added service: $NAME"
            echo "  Enable it with: $0 enable $NAME"
        fi
        ;;
    
    *)
        usage
        ;;
esac
