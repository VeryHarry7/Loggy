# Loggy Container Rebuild Workflow

## ✅ CORRECT WORKFLOW (Use docker-compose)

Loggy uses `docker-compose.yml` for deployment. Always use docker-compose commands:

### Making Code Changes - RECOMMENDED SEQUENCE

```bash
# Run these 3 commands in sequence (can combine with &&)
docker-compose down
docker-compose build --no-cache
docker-compose up -d

# Verify it's running
sleep 5 && docker ps | grep loggy
```

**Why this sequence:**
1. `down` - Stops and removes containers & networks cleanly
2. `build --no-cache` - Rebuilds image from scratch with latest code
3. `up -d` - Creates and starts fresh container from new image

**Alternative (if you just changed code, not dependencies):**
```bash
docker-compose down
docker-compose build  # Without --no-cache (faster)
docker-compose up -d
```

### Quick Rebuild (uses cache)

```bash
# Faster rebuild when dependencies haven't changed
docker-compose build
docker-compose up -d
```

### Checking Logs

```bash
# View container logs
docker-compose logs -f

# Check specific lines
docker logs loggy --tail 50
```

### Stopping/Restarting

```bash
# Stop the container
docker-compose down

# Start it again
docker-compose up -d

# Restart (doesn't rebuild - won't pick up code changes!)
docker-compose restart  # ❌ DON'T USE FOR CODE CHANGES
```

---

## ❌ COMMON MISTAKES

### Mistake 1: Using `docker restart`
```bash
docker restart loggy  # ❌ WRONG - restarts old container instance
```
**Problem:** Restarts the existing container, doesn't recreate it from new image.

**Fix:** Use `docker-compose up -d` to recreate the container.

---

### Mistake 2: Manual `docker run` commands
```bash
docker run -d --name loggy ...  # ❌ WRONG - bypasses docker-compose
```
**Problem:** Uses wrong volume paths, creates duplicate images, loses configuration.

**Fix:** Always use `docker-compose up -d`.

---

### Mistake 3: Not rebuilding after code changes
```bash
# Edit code
docker-compose up -d  # ❌ INCOMPLETE - uses old image
```
**Problem:** Starts container from cached image without your code changes.

**Fix:** Always run `docker-compose build` first.

---

## 🧹 KEEPING THINGS CLEAN

### Check for duplicate images
```bash
docker images | grep loggy
```

**Expected output (clean):**
```
workspace_loggy   latest   abc123   5 minutes ago   527MB
```

**Bad output (messy):**
```
workspace_loggy   latest   abc123   5 minutes ago   527MB
loggy             latest   def456   2 hours ago     527MB
loggy-loggy       latest   ghi789   1 day ago       527MB
```

### Clean up old images
```bash
# Remove dangling images
docker image prune

# Remove specific old images
docker rmi loggy:latest loggy-loggy:latest
```

---

## 🔍 TROUBLESHOOTING

### Container in "Restarting" state or won't start
```bash
# Check logs for errors
docker logs loggy

# Common issues:
# - Import errors (missing dependencies or typos in code)
# - Database permissions (check /mnt/disks/UnCache/loggy/data ownership)
# - Port 8181 already in use (check with: lsof -i :8181)
# - Missing .env file (needs ANTHROPIC_API_KEY)
```

### KeyError: 'ContainerConfig' during rebuild
This happens when there are orphaned/corrupted containers from previous runs.

**Fix:**
```bash
# 1. Check for orphaned containers
docker ps -a | grep loggy

# 2. Remove any with weird names (e.g., "abc123_loggy")
docker rm <container_id>

# 3. Clean up old images
docker images | grep loggy
docker rmi loggy:latest  # Remove old duplicate images

# 4. Then run the normal sequence
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

**Prevention:** Always use `docker-compose down` before rebuilding (not `docker stop/restart`)

### Code changes not appearing
```bash
# Verify you rebuilt the image
docker images | grep workspace_loggy

# Check the timestamp - should be recent
# If old, you forgot to rebuild:
docker-compose build --no-cache
docker-compose up -d
```

### Wrong volumes mounted
```bash
# Check container volumes
docker inspect loggy | grep -A 10 Mounts

# Should show:
# /mnt/disks/UnCache/loggy/data → /app/data
# /mnt/disks/UnCache/loggy/logs/aggregated → /app/logs
# /mnt/disks/UnCache/loggy/exports → /app/exports
```

---

## 📋 QUICK REFERENCE

| Task | Command |
|------|---------|
| Apply code changes | `docker-compose build && docker-compose up -d` |
| Clean rebuild | `docker-compose build --no-cache && docker-compose up -d` |
| View logs | `docker-compose logs -f` |
| Stop container | `docker-compose down` |
| Start container | `docker-compose up -d` |
| Check status | `docker ps \| grep loggy` |
| Execute in container | `docker exec loggy <command>` |
| Shell access | `docker exec -it loggy /bin/bash` |

---

## 🎯 BEST PRACTICES

1. **Always use docker-compose** - Don't use manual `docker run` commands
2. **Rebuild before restart** - Code changes require `docker-compose build`
3. **Use `--no-cache` for major changes** - Ensures clean build
4. **Keep single image** - Remove duplicate `loggy:latest` or `loggy-loggy:latest` images
5. **Check health** - Wait 10-15 seconds after `up -d` for health check to pass

---

## 🔄 AUTOMATED REBUILD WORKFLOW

From now on, after making code changes, automatically run:

```bash
docker-compose build --no-cache && docker-compose up -d && sleep 5 && docker ps | grep loggy
```

This ensures:
- ✅ Clean rebuild from scratch
- ✅ Container recreated with new code
- ✅ 5 second wait for startup
- ✅ Verification that container is running

---

**Last Updated:** November 6, 2025
