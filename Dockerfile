FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib \
    PORT=7860 \
    HOST=0.0.0.0 \
    ENVIRONMENT=production \
    DEBUG=false \
    SIMULATION_MODE=true \
    AUTO_SEED_DEMO=true \
    ADMIN_ACCESS_TOKEN=crashcare-demo-token \
    CORS_ALLOW_ORIGIN_REGEX="^https://.*\\.(github\\.io|vercel\\.app|hf\\.space)$"

WORKDIR /app

# System libraries required by OpenCV & video decoding
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch first to keep image lightweight for free-tier cloud containers
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    torch torchvision

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY ai /app/ai
COPY backend /app/backend
COPY data /app/data
COPY demo /app/demo
COPY simulation /app/simulation
COPY .env.example /app/.env.example

RUN mkdir -p /app/uploads /app/reports /tmp/ultralytics /tmp/matplotlib && \
    chmod -R 777 /app /tmp/ultralytics /tmp/matplotlib

EXPOSE 7860

CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
