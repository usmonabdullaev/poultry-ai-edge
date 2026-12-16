FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# 1) Install CPU-only PyTorch strictly from PyTorch CPU index (never touches PyPI/CUDA)
# 2) Install ultralytics without re-resolving torch
# 3) Install remaining lightweight dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system --index-url https://download.pytorch.org/whl/cpu torch torchvision && \
    uv pip install --system --no-deps ultralytics ultralytics-thop && \
    uv pip install --system -r requirements.txt

# Pre-download yolov8n.pt at build time for 100% offline edge operation
RUN python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

COPY app ./app

RUN mkdir -p /data/incidents

CMD ["python", "-u", "app/main.py"]
