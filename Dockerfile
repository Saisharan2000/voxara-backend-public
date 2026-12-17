# =============================================================================
# Voxara Backend — Production Dockerfile
# Python 3.12-slim, uvicorn with 2 workers
# validate_env() runs at runtime via main.py — NOT called here
# =============================================================================

FROM python:3.12-slim

# System deps for psycopg2, numpy, ffmpeg, etc.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements first — maximises Docker layer cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of backend_v2/ into /app
COPY . .

EXPOSE 8000

CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
