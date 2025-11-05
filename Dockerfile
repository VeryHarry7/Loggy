FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    sqlite3 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user (UID 99 = 'nobody' on Unraid)
RUN groupadd -g 99 loggy && \
    useradd -u 99 -g 99 -m -s /bin/bash loggy

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ /app/app/
COPY templates/ /app/templates/
COPY static/ /app/static/

# Create necessary directories and set permissions
RUN mkdir -p /app/data /app/logs /app/exports && \
    chown -R loggy:loggy /app

# Switch to non-root user
USER loggy

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:5000/api/health || exit 1

# Expose port
EXPOSE 5000

# Run application
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5000"]
