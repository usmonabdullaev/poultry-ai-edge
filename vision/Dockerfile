FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download yolov8n.pt at build time for 100% offline edge operation
RUN python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

COPY app ./app

RUN mkdir -p /data/incidents

CMD ["python", "-u", "app/main.py"]
