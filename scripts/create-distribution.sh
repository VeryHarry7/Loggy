#!/bin/bash
# Automated distribution package creation for Loggy
# This script builds a clean Docker image and creates a distribution package for TrueNAS users

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
IMAGE_NAME="loggy"
IMAGE_TAG="latest"
DIST_DIR="loggy-distribution"
ARCHIVE_NAME="loggy-latest.tar.gz"

echo -e "${BLUE}╔═══════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║       Loggy Distribution Package Creator v1.0            ║${NC}"
echo -e "${BLUE}╚═══════════════════════════════════════════════════════════╝${NC}"
echo ""

# Step 1: Security check
echo -e "${YELLOW}[1/7] Security Check: Scanning for sensitive data...${NC}"

if [ -f ".env" ]; then
    if grep -q "ANTHROPIC_API_KEY=sk-ant" .env; then
        echo -e "${RED}⚠ WARNING: Found API key in .env file${NC}"
        echo -e "${YELLOW}This is OK as long as .dockerignore excludes .env${NC}"
    fi
fi

if [ -f ".dockerignore" ]; then
    if grep -q "^\.env$" .dockerignore; then
        echo -e "${GREEN}✓ .dockerignore properly excludes .env${NC}"
    else
        echo -e "${RED}✗ ERROR: .env not in .dockerignore!${NC}"
        echo -e "${RED}Add '.env' to .dockerignore before continuing${NC}"
        exit 1
    fi
else
    echo -e "${RED}✗ ERROR: No .dockerignore found!${NC}"
    exit 1
fi

# Step 2: Clean build
echo ""
echo -e "${YELLOW}[2/7] Building clean Docker image (no cache)...${NC}"
echo -e "${BLUE}This may take a few minutes...${NC}"

if docker build --no-cache -t ${IMAGE_NAME}:${IMAGE_TAG} . > /tmp/loggy-build.log 2>&1; then
    echo -e "${GREEN}✓ Image built successfully${NC}"
else
    echo -e "${RED}✗ Build failed! Check /tmp/loggy-build.log${NC}"
    tail -20 /tmp/loggy-build.log
    exit 1
fi

# Step 3: Security scan of image
echo ""
echo -e "${YELLOW}[3/7] Scanning image for sensitive data...${NC}"

SECURITY_ISSUES=0

# Check for API keys in environment
if docker inspect ${IMAGE_NAME}:${IMAGE_TAG} | grep -i "sk-ant" > /dev/null 2>&1; then
    echo -e "${RED}✗ CRITICAL: API key found in image environment!${NC}"
    SECURITY_ISSUES=$((SECURITY_ISSUES + 1))
fi

# Check for .env file in image
if docker run --rm ${IMAGE_NAME}:${IMAGE_TAG} test -f /app/.env 2>/dev/null; then
    echo -e "${RED}✗ CRITICAL: .env file found in image!${NC}"
    SECURITY_ISSUES=$((SECURITY_ISSUES + 1))
fi

# Check for secrets in history
if docker history --no-trunc ${IMAGE_NAME}:${IMAGE_TAG} | grep -i "sk-ant" > /dev/null 2>&1; then
    echo -e "${RED}✗ CRITICAL: API key found in image history!${NC}"
    SECURITY_ISSUES=$((SECURITY_ISSUES + 1))
fi

if [ $SECURITY_ISSUES -gt 0 ]; then
    echo -e "${RED}✗ Security scan FAILED! Found $SECURITY_ISSUES issues${NC}"
    echo -e "${RED}DO NOT DISTRIBUTE THIS IMAGE${NC}"
    exit 1
else
    echo -e "${GREEN}✓ Security scan passed${NC}"
fi

# Step 4: Export image
echo ""
echo -e "${YELLOW}[4/7] Exporting Docker image...${NC}"
echo -e "${BLUE}This may take a few minutes...${NC}"

if docker save ${IMAGE_NAME}:${IMAGE_TAG} | gzip > ${ARCHIVE_NAME}; then
    IMAGE_SIZE=$(du -h ${ARCHIVE_NAME} | cut -f1)
    echo -e "${GREEN}✓ Image exported: ${ARCHIVE_NAME} (${IMAGE_SIZE})${NC}"
else
    echo -e "${RED}✗ Export failed${NC}"
    exit 1
fi

# Generate checksum
sha256sum ${ARCHIVE_NAME} > ${ARCHIVE_NAME}.sha256
echo -e "${GREEN}✓ Checksum created: ${ARCHIVE_NAME}.sha256${NC}"

# Step 5: Create distribution directory
echo ""
echo -e "${YELLOW}[5/7] Creating distribution package...${NC}"

rm -rf ${DIST_DIR}
mkdir -p ${DIST_DIR}

# Copy image and checksum
cp ${ARCHIVE_NAME} ${DIST_DIR}/
cp ${ARCHIVE_NAME}.sha256 ${DIST_DIR}/

# Copy documentation
cp TRUENAS_DEPLOYMENT.md ${DIST_DIR}/README.md
echo -e "${GREEN}✓ Copied README.md${NC}"

# Create Quick Start guide
cat > ${DIST_DIR}/QUICKSTART.md << 'EOF'
# Loggy - Quick Start for TrueNAS

## What You Need
1. TrueNAS SCALE or CORE with Docker
2. Anthropic API key (free at https://console.anthropic.com/)
3. About 1-2GB free space

## Installation (5 minutes)

### Step 1: Create Directories
```bash
mkdir -p /mnt/user/appdata/loggy/{data,logs/aggregated,exports}
```

### Step 2: Load Docker Image
```bash
# Upload loggy-latest.tar.gz to your TrueNAS, then:
gunzip -c loggy-latest.tar.gz | docker load

# Verify: You should see "loggy:latest"
docker images | grep loggy
```

### Step 3: Create Configuration
```bash
# Copy the example
cp docker-compose.example.yml /mnt/user/appdata/loggy/docker-compose.yml

# Edit and add your API key
nano /mnt/user/appdata/loggy/docker-compose.yml
# Change: ANTHROPIC_API_KEY=your-key-here
```

### Step 4: Start Loggy
```bash
cd /mnt/user/appdata/loggy
docker-compose up -d
```

### Step 5: Open Browser
Go to: `http://[your-truenas-ip]:8181`

## What's Next?
1. Enter your API key in Settings → AI Provider (if not set in docker-compose)
2. Add services to monitor in Settings → Services
3. Start asking questions about your logs!

## Need Help?
Check README.md for:
- Detailed configuration options
- Log aggregation setup
- Troubleshooting guide
- Common issues and solutions

Report issues: https://github.com/VeryHarry7/Loggy/issues
EOF
echo -e "${GREEN}✓ Created QUICKSTART.md${NC}"

# Create sanitized docker-compose example
cat > ${DIST_DIR}/docker-compose.example.yml << 'EOF'
version: '3.8'

services:
  loggy:
    image: loggy:latest
    container_name: loggy
    restart: unless-stopped

    ports:
      - "8181:5000"  # Access at http://your-ip:8181

    volumes:
      # Adjust these paths to match your TrueNAS dataset
      - /mnt/user/appdata/loggy/data:/app/data:rw
      - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro
      - /mnt/user/appdata/loggy/exports:/app/exports:rw

    environment:
      # REQUIRED: Get your free API key at https://console.anthropic.com/
      - ANTHROPIC_API_KEY=sk-ant-your-api-key-here

      # OPTIONAL: Set your timezone
      - TZ=America/New_York

      # OPTIONAL: Application paths (must match volumes above)
      - DATABASE_PATH=/app/data/conversations.db
      - LOGS_AGGREGATED_PATH=/app/logs
      - EXPORTS_PATH=/app/exports

    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:5000/api/health"]
      interval: 30s
      timeout: 3s
      retries: 3
      start_period: 10s
EOF
echo -e "${GREEN}✓ Created docker-compose.example.yml${NC}"

# Step 6: Package everything
echo ""
echo -e "${YELLOW}[6/7] Creating final distribution archive...${NC}"

tar -czf loggy-distribution.tar.gz ${DIST_DIR}/
DIST_SIZE=$(du -h loggy-distribution.tar.gz | cut -f1)
echo -e "${GREEN}✓ Distribution package created: loggy-distribution.tar.gz (${DIST_SIZE})${NC}"

# Step 7: Summary and next steps
echo ""
echo -e "${GREEN}╔═══════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║                 Build Complete! ✓                         ║${NC}"
echo -e "${GREEN}╚═══════════════════════════════════════════════════════════╝${NC}"
echo ""
echo -e "${BLUE}Distribution Files Created:${NC}"
echo -e "  📦 ${ARCHIVE_NAME} (${IMAGE_SIZE}) - Docker image"
echo -e "  📦 loggy-distribution.tar.gz (${DIST_SIZE}) - Complete package"
echo ""
echo -e "${BLUE}What to Share with Friends:${NC}"
echo -e "  Option 1: Send loggy-distribution.tar.gz (includes everything)"
echo -e "  Option 2: Send individual files from ${DIST_DIR}/"
echo ""
echo -e "${YELLOW}Testing Before Distribution:${NC}"
echo -e "  1. Test image loads: ${GREEN}gunzip -c ${ARCHIVE_NAME} | docker load${NC}"
echo -e "  2. Test startup:     ${GREEN}cd ${DIST_DIR} && docker-compose -f docker-compose.example.yml up${NC}"
echo -e "  3. Test web UI:      ${GREEN}http://localhost:8181${NC}"
echo ""
echo -e "${YELLOW}Example Message for Friends:${NC}"
cat << 'MESSAGE'
---
Hey! I've packaged Loggy for you to try on TrueNAS.

**What it is:**
AI-powered log analysis using Claude - ask questions about your server logs in plain English.

**What's included:**
Complete Docker image with setup guides and examples.

**What you need:**
- TrueNAS SCALE/CORE
- Free Anthropic API key: https://console.anthropic.com/
- ~1-2GB space

**Setup:** Extract and follow QUICKSTART.md (5 minutes)

Let me know if you have questions!
---
MESSAGE

echo ""
echo -e "${GREEN}✓ All done! Ready to distribute.${NC}"
