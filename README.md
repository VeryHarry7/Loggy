# Loggy - Conversational Log Analysis

Quick reference for your installation.

## Directory Structure
```
/path/to/loggy/           # Your installation directory
├── data/                 ← Database
├── logs/aggregated/      ← Processed logs for AI
├── exports/              ← Conversation exports
├── scripts/              ← Maintenance scripts
└── docker-compose.yml    ← Container definition
```

## Common Commands

### Start/Stop Container
```bash
cd /path/to/loggy
docker-compose up -d        # Start
docker-compose down         # Stop
docker-compose restart      # Restart
docker-compose logs -f      # View logs
```

### Manual Log Aggregation
```bash
# Set paths to match your installation
export LOGGY_DB=/path/to/loggy/data/conversations.db
export LOG_DIR=/path/to/loggy/logs/aggregated
./scripts/aggregate-logs-enhanced.sh
```

### Access Web Interface
```
http://your-server-ip:8181
```

### View Database Size
```bash
du -h /path/to/loggy/data/conversations.db
```

### Backup Everything
```bash
tar -czf loggy-backup-$(date +%Y%m%d).tar.gz /path/to/loggy/
```

### Restore
```bash
tar -xzf loggy-backup-YYYYMMDD.tar.gz -C /path/to/restore/
```

## Configuration File
Edit: `.env` file in your installation directory

After editing, restart container:
```bash
cd /path/to/loggy
docker-compose restart
```

## Troubleshooting

**Container won't start:**
```bash
docker-compose logs
```

**No logs appearing:**
1. Check aggregation script ran: `ls -lh /path/to/loggy/logs/aggregated/`
2. Run manually with correct paths (see Manual Log Aggregation above)

**API errors:**
- Verify API key in your `.env` file
- Check: https://console.anthropic.com/

## Support
GitHub: https://github.com/VeryHarry7/Loggy