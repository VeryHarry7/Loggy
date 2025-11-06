#!/bin/bash
# ============================================
# Loggy One-Command Installation Script
# Installs and configures Loggy in one command
# ============================================

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BOLD='\033[1m'
NC='\033[0m'

# Configuration
DEFAULT_INSTALL_DIR="/opt/loggy"
DEFAULT_DATA_DIR="/opt/loggy/data"
DEFAULT_LOGS_DIR="/opt/loggy/logs/aggregated"
DEFAULT_EXPORTS_DIR="/opt/loggy/exports"
DEFAULT_PORT="8181"

# Functions
print_banner() {
    echo ""
    echo -e "${BOLD}=========================================="
    echo "  Loggy Installer"
    echo "  AI-Powered Log Analysis for Unraid"
    echo "==========================================${NC}"
    echo ""
}

print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_prerequisites() {
    print_info "Checking prerequisites..."

    local errors=0

    # Check Docker
    if ! command -v docker &> /dev/null; then
        print_error "Docker is not installed"
        print_info "Install Docker: https://docs.docker.com/engine/install/"
        errors=$((errors + 1))
    else
        print_success "Docker found: $(docker --version | head -n 1)"
    fi

    # Check Docker Compose
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        print_error "Docker Compose is not installed"
        print_info "Install Docker Compose: https://docs.docker.com/compose/install/"
        errors=$((errors + 1))
    else
        if command -v docker-compose &> /dev/null; then
            print_success "Docker Compose found: $(docker-compose --version | head -n 1)"
        else
            print_success "Docker Compose plugin found: $(docker compose version | head -n 1)"
        fi
    fi

    # Check git (optional)
    if ! command -v git &> /dev/null; then
        print_warn "Git not found - will download release archive instead"
    else
        print_success "Git found: $(git --version | head -n 1)"
    fi

    if [ $errors -gt 0 ]; then
        print_error "Prerequisites check failed with $errors error(s)"
        return 1
    fi

    print_success "All prerequisites met"
    return 0
}

get_user_input() {
    print_info "Configuration wizard"
    echo ""

    # Installation directory
    read -p "Installation directory [$DEFAULT_INSTALL_DIR]: " INSTALL_DIR
    INSTALL_DIR="${INSTALL_DIR:-$DEFAULT_INSTALL_DIR}"

    # Data directories
    read -p "Data directory [$DEFAULT_DATA_DIR]: " DATA_DIR
    DATA_DIR="${DATA_DIR:-$DEFAULT_DATA_DIR}"

    read -p "Logs directory [$DEFAULT_LOGS_DIR]: " LOGS_DIR
    LOGS_DIR="${LOGS_DIR:-$DEFAULT_LOGS_DIR}"

    read -p "Exports directory [$DEFAULT_EXPORTS_DIR]: " EXPORTS_DIR
    EXPORTS_DIR="${EXPORTS_DIR:-$DEFAULT_EXPORTS_DIR}"

    # Port
    read -p "Web UI port [$DEFAULT_PORT]: " PORT
    PORT="${PORT:-$DEFAULT_PORT}"

    # API Key
    echo ""
    print_info "You need an Anthropic API key to use Loggy"
    print_info "Get one free at: https://console.anthropic.com/"
    echo ""
    read -p "Anthropic API key (or press Enter to configure later): " API_KEY

    # Timezone
    read -p "Timezone [UTC]: " TIMEZONE
    TIMEZONE="${TIMEZONE:-UTC}"

    echo ""
    print_info "Configuration summary:"
    echo "  Install dir:    $INSTALL_DIR"
    echo "  Data dir:       $DATA_DIR"
    echo "  Logs dir:       $LOGS_DIR"
    echo "  Exports dir:    $EXPORTS_DIR"
    echo "  Port:           $PORT"
    echo "  API key:        $([ -n "$API_KEY" ] && echo "Configured" || echo "Not set (will configure later)")"
    echo "  Timezone:       $TIMEZONE"
    echo ""

    read -p "Continue with installation? (y/n): " -n 1 -r
    echo ""
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_info "Installation cancelled"
        exit 0
    fi
}

create_directories() {
    print_info "Creating directories..."

    mkdir -p "$INSTALL_DIR"
    mkdir -p "$DATA_DIR"
    mkdir -p "$LOGS_DIR"
    mkdir -p "$EXPORTS_DIR"

    print_success "Directories created"
}

download_loggy() {
    print_info "Downloading Loggy..."

    cd "$INSTALL_DIR"

    if command -v git &> /dev/null; then
        # Clone repository
        if [ -d ".git" ]; then
            print_info "Repository already exists, pulling latest changes..."
            git pull
        else
            git clone https://github.com/yourusername/loggy.git .
        fi
    else
        # Download release archive
        print_info "Downloading release archive..."
        curl -L https://github.com/yourusername/loggy/archive/refs/heads/master.zip -o loggy.zip
        unzip -o loggy.zip
        mv loggy-master/* .
        rm -rf loggy-master loggy.zip
    fi

    print_success "Loggy downloaded"
}

create_env_file() {
    print_info "Creating .env file..."

    cd "$INSTALL_DIR"

    cat > .env <<EOF
# ============================================
# Loggy Environment Configuration
# Generated by install.sh on $(date)
# ============================================

# Required: Anthropic API Key
ANTHROPIC_API_KEY=${API_KEY}

# Docker Configuration
APP_VERSION=1.0.0
DOCKER_IMAGE=loggy/loggy
CONTAINER_NAME=loggy
NETWORK_NAME=loggy-network

# Port Configuration
HOST_PORT=${PORT}

# Volume Paths
DATA_PATH=${DATA_DIR}
LOGS_PATH=${LOGS_DIR}
EXPORTS_PATH=${EXPORTS_DIR}

# Server Configuration
SERVER_IP=
TZ=${TIMEZONE}

# Database Configuration
DATABASE_MAX_SIZE_GB=1.0
MIN_RETENTION_DAYS=90

# Claude Configuration
CLAUDE_MODEL=claude-sonnet-4-20250514
MAX_TOKENS=4096

# Logging Configuration
LOG_LEVEL=INFO
LOG_FORMAT=json
EOF

    if [ -z "$API_KEY" ]; then
        print_warn ".env file created without API key"
        print_warn "Edit $INSTALL_DIR/.env and add your Anthropic API key before starting Loggy"
    else
        print_success ".env file created"
    fi
}

build_image() {
    print_info "Building Docker image..."

    cd "$INSTALL_DIR"

    if [ -f "build.sh" ]; then
        chmod +x build.sh
        ./build.sh loggy/loggy 1.0.0
    else
        docker build -f Dockerfile.optimized -t loggy/loggy:latest .
    fi

    print_success "Docker image built"
}

start_container() {
    print_info "Starting Loggy container..."

    cd "$INSTALL_DIR"

    # Determine docker-compose command
    if command -v docker-compose &> /dev/null; then
        COMPOSE_CMD="docker-compose"
    else
        COMPOSE_CMD="docker compose"
    fi

    # Use simple compose file if it exists, otherwise production
    if [ -f "docker-compose.simple.yml" ]; then
        $COMPOSE_CMD -f docker-compose.simple.yml up -d
    elif [ -f "docker-compose.production.yml" ]; then
        $COMPOSE_CMD -f docker-compose.production.yml up -d
    else
        $COMPOSE_CMD up -d
    fi

    print_success "Loggy container started"
}

print_completion() {
    local server_ip=$(hostname -I | awk '{print $1}')

    echo ""
    echo -e "${GREEN}=========================================="
    echo "  Loggy Installation Complete!"
    echo "==========================================${NC}"
    echo ""
    echo "Access Loggy at:"
    echo -e "  ${BOLD}http://${server_ip}:${PORT}${NC}"
    echo ""
    echo "Installation directory:"
    echo "  $INSTALL_DIR"
    echo ""
    echo "Useful commands:"
    echo "  View logs:      docker logs loggy"
    echo "  Stop Loggy:     docker stop loggy"
    echo "  Start Loggy:    docker start loggy"
    echo "  Restart Loggy:  docker restart loggy"
    echo "  Update Loggy:   cd $INSTALL_DIR && git pull && docker-compose up -d --build"
    echo ""

    if [ -z "$API_KEY" ]; then
        echo -e "${YELLOW}IMPORTANT:${NC} You need to configure your Anthropic API key!"
        echo "  1. Edit: $INSTALL_DIR/.env"
        echo "  2. Set ANTHROPIC_API_KEY=your-api-key-here"
        echo "  3. Restart: docker restart loggy"
        echo ""
    fi

    echo "Next steps:"
    echo "  1. Access the web interface"
    echo "  2. Go to Settings to configure monitored services"
    echo "  3. (Optional) Set up log aggregation script"
    echo "     See: $INSTALL_DIR/scripts/aggregate-logs-enhanced.sh"
    echo ""
    echo "Documentation:"
    echo "  README:   $INSTALL_DIR/README.md"
    echo "  Docs:     $INSTALL_DIR/docs/"
    echo ""
    echo "Support:"
    echo "  GitHub Issues: https://github.com/yourusername/loggy/issues"
    echo ""
}

# Main installation flow
main() {
    print_banner

    # Check prerequisites
    if ! check_prerequisites; then
        exit 1
    fi

    echo ""

    # Get user input
    get_user_input

    # Create directories
    create_directories

    # Download Loggy
    download_loggy

    # Create .env file
    create_env_file

    # Build image
    build_image

    # Start container
    start_container

    # Print completion message
    print_completion
}

# Run main function
main "$@"
