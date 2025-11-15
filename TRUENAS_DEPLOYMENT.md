# Loggy - TrueNAS Deployment Guide

## Overview
Loggy is a conversational log analysis tool powered by Claude AI. This guide will help you deploy Loggy on your TrueNAS system.

## Prerequisites
- TrueNAS SCALE or TrueNAS CORE with Docker support
- Anthropic API key (get one free at https://console.anthropic.com/)
- Basic familiarity with TrueNAS Apps/Docker

## Quick Start (3 Steps)

### 1. Prepare Directories
Create the following directories on your TrueNAS system:

```bash
mkdir -p /mnt/user/appdata/loggy/data
mkdir -p /mnt/user/appdata/loggy/logs/aggregated
mkdir -p /mnt/user/appdata/loggy/exports
chmod 755 /mnt/user/appdata/loggy
chmod 755 /mnt/user/appdata/loggy/data
chmod 755 /mnt/user/appdata/loggy/logs
chmod 755 /mnt/user/appdata/loggy/logs/aggregated
chmod 755 /mnt/user/appdata/loggy/exports
```

**Note:** Adjust `/mnt/user/appdata` to match your TrueNAS dataset path if different.

### 2. Deploy Container

#### Option A: Using TrueNAS Apps UI (Recommended)

1. Go to **Apps** → **Available Applications** → **Custom App**
2. Fill in the following:

**Application Name:** `loggy`

**Image Repository:** `[your-registry]/loggy` (you'll build and push this image)

**Container Configuration:**
- Port: Host `8181` → Container `5000`

**Storage:**
- Add three **Host Path** volumes:
  - Host: `/mnt/user/appdata/loggy/data` → Container: `/app/data` (Read/Write)
  - Host: `/mnt/user/appdata/loggy/logs/aggregated` → Container: `/app/logs` (Read Only)
  - Host: `/mnt/user/appdata/loggy/exports` → Container: `/app/exports` (Read/Write)

**Environment Variables:**
- `ANTHROPIC_API_KEY`: `[your-api-key-here]`
- `TZ`: `America/New_York` (or your timezone)

**Advanced (Optional):**
- Restart Policy: `unless-stopped`
- Enable Health Check: Yes

#### Option B: Using Docker Compose

Create `/mnt/user/appdata/loggy/docker-compose.yml`:

```yaml
version: '3.8'

services:
  loggy:
    image: [your-registry]/loggy:latest
    container_name: loggy
    restart: unless-stopped

    ports:
      - "8181:5000"

    volumes:
      - /mnt/user/appdata/loggy/data:/app/data:rw
      - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro
      - /mnt/user/appdata/loggy/exports:/app/exports:rw

    environment:
      - ANTHROPIC_API_KEY=sk-ant-your-api-key-here
      - DATABASE_PATH=/app/data/conversations.db
      - LOGS_AGGREGATED_PATH=/app/logs
      - EXPORTS_PATH=/app/exports
      - TZ=America/New_York

    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:5000/api/health"]
      interval: 30s
      timeout: 3s
      retries: 3
      start_period: 10s
```

Deploy with:
```bash
cd /mnt/user/appdata/loggy
docker-compose up -d
```

### 3. Access Loggy

Open your browser to: `http://[truenas-ip]:8181`

You should see the Loggy interface. The app is ready to use!

## Building the Image

Since you're distributing to friends, you'll need to either:

### Option 1: Export/Import Image (Easiest for sharing)

On your build machine:
```bash
# Build the image
cd /path/to/loggy
docker build -t loggy:latest .

# Save to file
docker save loggy:latest | gzip > loggy-latest.tar.gz
```

On TrueNAS:
```bash
# Load the image
gunzip -c loggy-latest.tar.gz | docker load

# Verify it loaded
docker images | grep loggy
```

Then use `loggy:latest` as the image in TrueNAS Apps or docker-compose.

### Option 2: Use a Registry (Better for updates)

Push to Docker Hub or GitHub Container Registry, then your friends can pull directly:
```yaml
image: yourusername/loggy:latest
```

## Initial Configuration

After deploying, configure Loggy through the web interface:

### 1. Add API Key (if not using environment variable)
- Navigate to **Settings → AI Provider**
- Enter your Anthropic API key
- Click **Test Connection**
- Click **Save API Key**

### 2. Add Services to Monitor
- Navigate to **Settings → Services**
- Click **Add Service**
- Enter:
  - **Service Name**: e.g., `jellyfin`
  - **Log Source**:
    - For Docker containers: `docker:container-name` (requires docker socket)
    - For log files: `file:/path/to/log.log`
- Enable the service
- Click **Test** to verify connection

### 3. Add System Context (Optional but Recommended)
- Navigate to **Settings → Context**
- Describe your system setup, e.g.:
  ```
  TrueNAS SCALE server running:
  - Jellyfin for media streaming
  - *arr apps (Sonarr, Radarr) for media management
  - Intel Arc A380 GPU for hardware transcoding
  ```
- This helps Claude provide more relevant analysis

## Log Aggregation

Loggy reads pre-aggregated log files from `/app/logs` (mounted from your host).

### Option 1: Manual Log Collection (Recommended for TrueNAS)

Create a script `/mnt/user/appdata/loggy/aggregate-logs.sh`:

```bash
#!/bin/bash
# Simple log aggregation for TrueNAS

LOG_DIR="/mnt/user/appdata/loggy/logs/aggregated"
DATE=$(date +%Y%m%d)

# Example: Collect Jellyfin logs
docker logs jellyfin --since 24h --timestamps > "$LOG_DIR/jellyfin-$DATE.log" 2>&1

# Example: Collect Sonarr logs
docker logs sonarr --since 24h --timestamps > "$LOG_DIR/sonarr-$DATE.log" 2>&1

# Example: Copy system logs
cp /var/log/syslog "$LOG_DIR/syslog-$DATE.log"

echo "Log aggregation complete: $(date)"
```

Make it executable:
```bash
chmod +x /mnt/user/appdata/loggy/aggregate-logs.sh
```

### Option 2: Schedule with Cron

Add to TrueNAS cron (System → Advanced → Cron Jobs):
```
0 * * * * /mnt/user/appdata/loggy/aggregate-logs.sh
```

This runs every hour to keep logs fresh.

### Option 3: Mount Docker Socket (Advanced)

If you want Loggy to access Docker logs directly, add this volume mount:
```yaml
volumes:
  - /var/run/docker.sock:/var/run/docker.sock:ro
```

Then configure services with `docker:container-name` sources.

**Security Note:** Mounting the Docker socket gives the container root-level access to your Docker daemon. Only do this if you trust the container.

## Environment Variables Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | *(required)* | Your Anthropic API key |
| `HOST_PORT` | `8181` | Port to access web interface |
| `DATABASE_PATH` | `/app/data/conversations.db` | SQLite database location |
| `LOGS_AGGREGATED_PATH` | `/app/logs` | Where aggregated logs are stored |
| `EXPORTS_PATH` | `/app/exports` | Conversation export directory |
| `TZ` | `UTC` | Timezone (e.g., `America/New_York`) |
| `DATABASE_MAX_SIZE_GB` | `1.0` | Max database size before cleanup |
| `MIN_RETENTION_DAYS` | `90` | Minimum days to keep old conversations |
| `CLAUDE_MODEL` | `claude-sonnet-4-20250514` | Claude model to use |
| `MAX_TOKENS` | `4096` | Max tokens per response |
| `LOG_LEVEL` | `INFO` | Logging level (DEBUG/INFO/WARNING/ERROR) |

## Troubleshooting

### Container Won't Start

Check logs:
```bash
docker logs loggy
```

Common issues:
- Missing API key: Add it via web UI or environment variable
- Permission issues: Ensure directories are readable/writable
- Port conflict: Change `HOST_PORT` if 8181 is in use

### No Logs Appearing

1. Check aggregated logs exist:
   ```bash
   ls -lh /mnt/user/appdata/loggy/logs/aggregated/
   ```

2. Verify log file format: `service-YYYYMMDD.log`

3. Run aggregation script manually to test:
   ```bash
   /mnt/user/appdata/loggy/aggregate-logs.sh
   ```

### API Errors

- Verify API key is valid at https://console.anthropic.com/
- Check API key in Settings → AI Provider
- Use "Test Connection" button
- Check container logs for rate limiting

### Service Test Failing

- For `docker:` sources: Ensure container exists and is running
- For `file:` sources: Ensure file path exists and is readable
- Check logs are being aggregated to the correct location

## Maintenance

### View Container Status
```bash
docker ps | grep loggy
```

### Restart Container
```bash
docker restart loggy
```

### View Real-time Logs
```bash
docker logs -f loggy
```

### Database Backup
```bash
# Stop container
docker stop loggy

# Backup database
cp /mnt/user/appdata/loggy/data/conversations.db \
   /mnt/user/appdata/loggy/data/conversations.db.backup

# Restart container
docker start loggy
```

### Update Loggy
```bash
# Pull new image (if using registry)
docker pull yourusername/loggy:latest

# Or load new image file
gunzip -c loggy-latest.tar.gz | docker load

# Recreate container
docker-compose down
docker-compose up -d
```

### Clean Old Logs
```bash
# Remove logs older than 7 days
find /mnt/user/appdata/loggy/logs/aggregated -name "*.log" -mtime +7 -delete
```

## Cost Estimation

Loggy uses Claude AI which has API costs:

**Claude Sonnet 4 (default model):**
- Input: $3.00 per million tokens
- Output: $15.00 per million tokens

**Typical usage:**
- Simple question: $0.001 - $0.01
- Complex log analysis: $0.05 - $0.20
- Full inspection (7 days, all services): $0.50 - $2.00

**Cost-saving tips:**
1. Use "Smart Summary" mode (default) - reduces logs by ~85%
2. Select specific services instead of "All Services"
3. Limit time ranges to what you need
4. The app shows cost estimates before analysis

**Free tier:** Anthropic offers free credits for new accounts.

## Security Considerations

1. **API Key Protection**: Store API key securely, don't share containers with it embedded
2. **Docker Socket**: Only mount if absolutely needed (gives container significant privileges)
3. **Log Privacy**: Logs may contain sensitive data - be mindful what you expose
4. **Network Access**: Consider restricting access to trusted IPs if needed
5. **Database Encryption**: Database is unencrypted by default - use encrypted storage if needed

## Support & Updates

- **Issues/Questions**: https://github.com/VeryHarry7/Loggy/issues
- **Documentation**: See `/workspace/README.md` in the container
- **API Docs**: https://docs.anthropic.com/

## Sharing with Friends

When sharing with friends:

1. **Build the image** on your machine
2. **Export to file**: `docker save loggy:latest | gzip > loggy-latest.tar.gz`
3. **Share the file** along with this guide
4. **Include**:
   - This deployment guide
   - A sample `docker-compose.yml` with YOUR_API_KEY placeholder
   - Instructions to get an Anthropic API key

**What they need to provide:**
- Their own Anthropic API key (free at https://console.anthropic.com/)
- TrueNAS system with Docker support
- Storage space (~1-2GB for app + logs)

## Example Complete Setup

Here's a minimal working example:

1. Create directories:
   ```bash
   mkdir -p /mnt/user/appdata/loggy/{data,logs/aggregated,exports}
   ```

2. Load image:
   ```bash
   docker load < loggy-latest.tar.gz
   ```

3. Create `/mnt/user/appdata/loggy/docker-compose.yml`:
   ```yaml
   version: '3.8'
   services:
     loggy:
       image: loggy:latest
       container_name: loggy
       restart: unless-stopped
       ports:
         - "8181:5000"
       volumes:
         - /mnt/user/appdata/loggy/data:/app/data:rw
         - /mnt/user/appdata/loggy/logs/aggregated:/app/logs:ro
         - /mnt/user/appdata/loggy/exports:/app/exports:rw
       environment:
         - ANTHROPIC_API_KEY=sk-ant-your-key-here
         - TZ=America/New_York
   ```

4. Start:
   ```bash
   cd /mnt/user/appdata/loggy
   docker-compose up -d
   ```

5. Access: `http://[your-truenas-ip]:8181`

That's it! You're ready to start analyzing logs with Claude.
