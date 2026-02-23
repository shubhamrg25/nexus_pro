FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY start.py .

# Create data directory for persistent DB
RUN mkdir -p /data
ENV DB_PATH=/data/nexus.db

# Expose port
EXPOSE 5000

# Production: use gunicorn
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "4", "--timeout", "120", "backend.app:app"]
