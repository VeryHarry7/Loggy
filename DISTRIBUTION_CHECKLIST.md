# Distribution Checklist for TrueNAS Release

## Before You Share

### 1. Build Clean Image
```bash
# Ensure you're on latest code
cd /workspace

# Build the image (no cache to ensure clean build)
docker build --no-cache -t loggy:latest .

# Verify image works
docker run --rm -p 8181:5000 \
  -e ANTHROPIC_API_KEY=your-test-key \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/logs/aggregated:/app/logs:ro \
  -v $(pwd)/exports:/app/exports \
  loggy:latest

# Test in browser at http://localhost:8181
```

### 2. Export Image for Distribution
```bash
# Export to compressed archive
docker save loggy:latest | gzip > loggy-latest.tar.gz

# Check file size (should be ~500-800MB compressed)
ls -lh loggy-latest.tar.gz

# Optional: Calculate checksum for verification
sha256sum loggy-latest.tar.gz > loggy-latest.tar.gz.sha256
```

### 3. Prepare Distribution Package

Create a folder with everything your friends need:

```bash
# Create distribution folder
mkdir -p loggy-distribution

# Copy files
cp loggy-latest.tar.gz loggy-distribution/
cp loggy-latest.tar.gz.sha256 loggy-distribution/
cp TRUENAS_DEPLOYMENT.md loggy-distribution/README.md
cp docker-compose.yml loggy-distribution/docker-compose.example.yml

# Create a quick start script
cat > loggy-distribution/QUICKSTART.md << 'EOF'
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

# Verify: You should see "loggy:latest" in the output
docker images | grep loggy
```

### Step 3: Create docker-compose.yml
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

## Next Steps
- Read the full README.md for configuration options
- Add services to monitor in Settings
- Start asking questions about your logs!

## Getting Help
- Check README.md for detailed documentation
- Common issues and solutions included
- Report problems: https://github.com/VeryHarry7/Loggy/issues
EOF

# Create sanitized docker-compose.yml example
cat > loggy-distribution/docker-compose.example.yml << 'EOF'
version: '3.8'

services:
  loggy:
    image: loggy:latest
    container_name: loggy
    restart: unless-stopped

    ports:
      - "8181:5000"  # Access at http://your-ip:8181

    volumes:
      # Adjust these paths to match your TrueNAS setup
      - /mnt/user/appdata/loggy/data:/app/data:rw
      - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro
      - /mnt/user/appdata/loggy/exports:/app/exports:rw

    environment:
      # REQUIRED: Get your free API key at https://console.anthropic.com/
      - ANTHROPIC_API_KEY=sk-ant-your-api-key-here

      # OPTIONAL: Set your timezone
      - TZ=America/New_York

      # OPTIONAL: Adjust paths if needed (must match volumes above)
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

# Package it up
tar -czf loggy-distribution.tar.gz loggy-distribution/

echo "✓ Distribution package created: loggy-distribution.tar.gz"
ls -lh loggy-distribution.tar.gz
```

Your friends can extract this and follow QUICKSTART.md!

### 4. Pre-Distribution Testing

Before sending, verify everything works:

- [ ] Image loads successfully: `docker load < loggy-latest.tar.gz`
- [ ] Container starts: `docker-compose up -d`
- [ ] Web interface accessible: `http://localhost:8181`
- [ ] Health check passes: `docker ps` shows "healthy"
- [ ] Can add services in Settings
- [ ] Can ask questions and get responses
- [ ] Test connection works for API key
- [ ] No sensitive data in image (check with `docker history loggy:latest`)

### 5. Security Checks

**Critical: Remove any sensitive data from the image!**

```bash
# Check for API keys in environment
docker inspect loggy:latest | grep -i "api"

# Check for secrets in image history
docker history --no-trunc loggy:latest | grep -i "api\|key\|secret"

# Verify no .env file was copied
docker run --rm loggy:latest ls -la /app/ | grep .env
```

**Warning Signs:**
- If you see your API key anywhere: **REBUILD** without it!
- If you see `.env` file in container: **REBUILD** and update .dockerignore!
- If you see any personal data: **REBUILD** with clean slate!

### 6. Create Distribution Message

Example message to send your friends:

```
Hey! I've packaged up Loggy for you to try on TrueNAS.

What it is:
- AI-powered log analysis tool using Claude
- Ask questions about your server logs in plain English
- Works with Docker containers and log files
- Runs locally on your TrueNAS

What's included:
- Docker image (loggy-latest.tar.gz)
- Complete setup guide
- Example configuration
- Quick start guide (5 min setup)

What you need:
- TrueNAS SCALE or CORE
- Free Anthropic API key: https://console.anthropic.com/
- About 1-2GB free space

Setup is simple:
1. Extract the distribution package
2. Follow QUICKSTART.md (5 minutes)
3. Add your API key
4. Start chatting with your logs!

Cost:
- API usage based (typically $0.01-$0.20 per question)
- Anthropic gives free credits to start
- The app shows costs before running analysis

Let me know if you have any questions!
```

### 7. Distribution Checklist

Before sending, confirm:

- [ ] Clean build with no cache
- [ ] Image tested and working
- [ ] No sensitive data in image
- [ ] Documentation included
- [ ] Example configs sanitized
- [ ] Quick start guide created
- [ ] File sizes reasonable (<1GB compressed)
- [ ] Checksums generated
- [ ] Testing instructions included

## Alternative: Use Container Registry

Instead of sending files, you could push to Docker Hub:

```bash
# Tag for Docker Hub
docker tag loggy:latest yourusername/loggy:latest

# Login and push
docker login
docker push yourusername/loggy:latest

# Share pull command
echo "docker pull yourusername/loggy:latest"
```

Then your friends just need the docker-compose.yml and can pull directly!

## Files to Share

**Minimum distribution:**
- `loggy-latest.tar.gz` (the Docker image)
- `QUICKSTART.md` (simple setup guide)
- `docker-compose.example.yml` (config template)

**Complete distribution:**
- `loggy-distribution.tar.gz` (includes all of the above + full docs)

**Alternative (registry method):**
- `docker-compose.yml` (with your registry image)
- `README.md` (link to docs)
- Pull command

Choose based on how you want to distribute!
