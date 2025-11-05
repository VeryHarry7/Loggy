#!/bin/bash
# Claude Code launcher for Loggy project with persistent container

CONTAINER_NAME="claude-code-persistent"

# Check if API key is set
if [ -z "$ANTHROPIC_API_KEY" ]; then
    # Try to load from profile
    source /root/.bash_profile 2>/dev/null

    if [ -z "$ANTHROPIC_API_KEY" ]; then
        echo "Error: ANTHROPIC_API_KEY not set"
        echo "Run: echo 'export ANTHROPIC_API_KEY=\"your-key\"' >> /root/.bash_profile"
        exit 1
    fi
fi

# Create config directory if it doesn't exist
mkdir -p /mnt/disks/UnCache/loggy/.claude-config

# Check if container exists
if docker ps -a --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
    # Container exists, check if it's running
    if docker ps --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
        echo "Attaching to existing Claude Code container..."
        docker exec -it ${CONTAINER_NAME} npx @anthropic-ai/claude-code
    else
        echo "Starting stopped Claude Code container..."
        docker start ${CONTAINER_NAME}
        docker exec -it ${CONTAINER_NAME} npx @anthropic-ai/claude-code
    fi
else
    # Container doesn't exist, create it
    echo "Creating persistent Claude Code container..."
    docker run -dit \
      --name ${CONTAINER_NAME} \
      -v /mnt/disks/UnCache/loggy:/workspace \
      -v /mnt/disks/UnCache/loggy/.claude-config:/root/.config \
      -e ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY} \
      -w /workspace \
      --network host \
      node:20-slim \
      tail -f /dev/null

    echo "Launching Claude Code..."
    docker exec -it ${CONTAINER_NAME} npx @anthropic-ai/claude-code
fi
