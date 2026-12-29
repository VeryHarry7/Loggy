# Loggy

Ask questions about your home server's logs in plain English.

> **You:** Is anything wrong right now?
> **Loggy:** Postgres stopped at 11:04 PM because the cache drive is full...

Loggy collects logs from your Docker containers and syslog into a small database on your own server. When you ask something, Claude searches that database step by step, and Loggy shows the answer with the log lines behind it.

## Set it up

- **Unraid:** follow [docs/UNRAID.md](docs/UNRAID.md).
- **Anything else with Docker:** put [docker-compose.yml](docker-compose.yml) in a folder, run `docker compose up -d`, and open `http://your-server:8181`.

Then add an Anthropic API key under **Settings** (get one at [console.anthropic.com](https://console.anthropic.com/)). The Logs page works without a key.

## What it does

- Finds every container by itself, including ones that have crashed. No scripts or scheduled jobs.
- Reads syslog, and log files you mount at `/logs`.
- Searches collected logs by text, source, level and time, with or without AI.
- Groups repeated errors, and marks the ones that are new.
- Stops looking when a question nears the spending limit you set ($0.25 by default).

## What leaves your server

When you ask a question, Loggy sends Anthropic the question, the conversation so far, your notes about the server, and the log lines Claude looks up from the sources you have switched on. Nothing else is sent, and nothing is sent until you ask.

Loggy masks things that look like passwords, tokens and API keys before it stores a line. That works by pattern, so it can miss some. Switch a source off if its logs should never be sent.

## Security

- **Set `LOGGY_PASSWORD`.** Without it, anyone on your network can read your logs through Loggy. Don't expose Loggy to the internet.
- **Docker socket:** Loggy only reads from it, but access to the socket is powerful, and mounting it read-only doesn't limit what a program could ask Docker to do. For a stricter setup, run a socket proxy that allows only `GET` requests for containers and set `DOCKER_HOST=tcp://your-proxy:2375`.
- **The API key** is stored unencrypted in the data folder, readable only by Loggy's user and root.

## Options

Most settings are in the web interface. [.env.example](.env.example) lists the environment variables, all optional.

## Development

```bash
python -m venv venv && . venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
DATABASE_PATH=./data/conversations.db python -m app   # http://localhost:5000
```

| File | What it does |
| --- | --- |
| `app/collector.py` | Finds sources and reads new lines from Docker and files |
| `app/logstore.py` | Stores and searches collected lines (`logs.db`) |
| `app/parsing.py` | Times, levels, grouping and masking |
| `app/tools.py`, `app/agent.py` | The searches Claude can run, and the loop that runs them |
| `app/db.py` | Conversations and settings (`conversations.db`) |
| `app/main.py`, `static/` | Web server and interface |

[docs/REVIEW.md](docs/REVIEW.md) explains why version 2 is a rebuild. [docs/MULTI_PROVIDER_AI_PLAN.md](docs/MULTI_PROVIDER_AI_PLAN.md) is the earlier plan for local AI, which isn't built yet.
