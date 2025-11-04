# Loggy - Unraid Log Chat

Quick reference for your installation.

## Directory Structure
```
/mnt/disks/UnCache/loggy/
├── app/data/           ← Database
├── logs/aggregated/    ← Processed logs for AI
├── exports/            ← Conversation exports
├── scripts/            ← Maintenance scripts
├── config/             ← Configuration (.env)
└── docker-compose.yml  ← Container definition
```

## Common Commands

### Start/Stop Container
```bash
cd /mnt/disks/UnCache/loggy
docker-compose up -d        # Start
docker-compose down         # Stop
docker-compose restart      # Restart
docker-compose logs -f      # View logs
```

### Manual Log Aggregation
```bash
/mnt/disks/UnCache/loggy/scripts/aggregate-logs.sh
```

### Access Web Interface
http://your-unraid-ip:5000

### View Database Size
```bash
du -h /mnt/disks/UnCache/loggy/app/data/conversations.db
```

### Backup Everything
```bash
tar -czf loggy-backup-$(date +%Y%m%d).tar.gz /mnt/disks/UnCache/loggy/
```

### Restore
```bash
tar -xzf loggy-backup-YYYYMMDD.tar.gz -C /
```

## Configuration File
Edit: `/mnt/disks/UnCache/loggy/config/.env`

After editing, restart container:
```bash
cd /mnt/disks/UnCache/loggy
docker-compose restart
```

## Troubleshooting

**Container won't start:**
```bash
docker-compose logs
```

**No logs appearing:**
1. Check aggregation script ran: `ls -lh /mnt/disks/UnCache/loggy/logs/aggregated/`
2. Run manually: `/mnt/disks/UnCache/loggy/scripts/aggregate-logs.sh`

**API errors:**
- Verify API key in `/mnt/disks/UnCache/loggy/config/.env`
- Check: https://console.anthropic.com/

## Support
GitHub: https://github.com/loggy/unraid-log-chat