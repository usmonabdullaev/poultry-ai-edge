import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone

import aiomqtt
import cv2
import numpy as np
from ultralytics import YOLO

from analyzer import Detection, FlockAnomalyAnalyzer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] vision: %(message)s",
)
logger = logging.getLogger("vision")

MQTT_BROKER = os.getenv("MQTT_BROKER", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
RTSP_URL = os.getenv("RTSP_URL", "").strip()
TARGET_CLASS = os.getenv("TARGET_CLASS", "bird").strip().lower()
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.45"))
CROWDING_THRESHOLD = float(os.getenv("CROWDING_THRESHOLD", "0.70"))
INACTIVITY_SECONDS = int(os.getenv("INACTIVITY_SECONDS", "30"))
ALERT_COOLDOWN_SECONDS = int(os.getenv("ALERT_COOLDOWN_SECONDS", "60"))
INCIDENTS_DIR = os.getenv("INCIDENTS_DIR", "/data/incidents")

TOPIC_VISION_ALERT = "poultry/vision/alert"


def generate_synthetic_frame(tick: int) -> np.ndarray:
    """Fallback synthetic camera frame when no physical RTSP camera is connected."""
    frame = np.full((360, 640, 3), (38, 46, 56), dtype=np.uint8)
    cv2.rectangle(frame, (16, 16), (624, 344), (90, 105, 120), 2)
    cv2.putText(
        frame,
        f"CAM_1 [SYNTHETIC FEED] | CLASS={TARGET_CLASS} | TICK={tick}",
        (28, 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (200, 215, 230),
        1,
    )
    # Draw moving simulated shapes so frame is visibly alive
    offset_x = int(40 * np.sin(tick * 0.25))
    for i, (bx, by) in enumerate([(160, 150), (240, 190), (350, 210), (470, 160)]):
        cx = bx + offset_x if i % 2 == 0 else bx - offset_x
        cv2.ellipse(frame, (cx, by), (22, 14), 0, 0, 360, (80, 180, 240), -1)
    return frame


def open_capture() -> cv2.VideoCapture | None:
    if not RTSP_URL:
        logger.info("RTSP_URL is not set; using synthetic frame generator fallback.")
        return None
    cap = cv2.VideoCapture(RTSP_URL)
    if not cap.isOpened():
        logger.warning("Failed to open RTSP stream '%s'; falling back to synthetic frames.", RTSP_URL)
        cap.release()
        return None
    logger.info("Connected to RTSP stream: %s", RTSP_URL)
    return cap


async def publish_alert(
    anomaly_type: str, confidence: float, annotated_frame: np.ndarray
) -> None:
    os.makedirs(INCIDENTS_DIR, exist_ok=True)
    ts_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"alert_{ts_str}.jpg"
    full_path = os.path.join(INCIDENTS_DIR, filename)
    cv2.imwrite(full_path, annotated_frame)

    payload = {
        "camera_id": "cam_1",
        "anomaly_type": anomaly_type,
        "confidence": confidence,
        "image_path": f"/incidents/{filename}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    try:
        async with aiomqtt.Client(hostname=MQTT_BROKER, port=MQTT_PORT) as client:
            await client.publish(TOPIC_VISION_ALERT, json.dumps(payload))
        logger.warning("Published AI Vision alert to %s: %s", TOPIC_VISION_ALERT, payload)
    except Exception as exc:
        logger.error("Failed to publish MQTT alert: %s", exc)


async def run_vision_loop() -> None:
    logger.info("Loading YOLOv8n model (target class: '%s')...", TARGET_CLASS)
    model = YOLO("yolov8n.pt")
    analyzer = FlockAnomalyAnalyzer(
        crowding_threshold=CROWDING_THRESHOLD,
        inactivity_seconds=INACTIVITY_SECONDS,
    )

    cap = open_capture()
    last_alert_time = 0.0
    tick = 0

    while True:
        tick += 1
        frame = None
        if cap is not None:
            ret, frame = cap.read()
            if not ret or frame is None:
                logger.warning("RTSP frame read failed; switching to synthetic fallback.")
                cap.release()
                cap = None

        if frame is None:
            frame = generate_synthetic_frame(tick)

        frame_h, frame_w = frame.shape[:2]
        results = model.predict(frame, conf=CONFIDENCE_THRESHOLD, verbose=False)

        detections: list[Detection] = []
        annotated = frame.copy()

        for r in results:
            names = r.names
            for box in r.boxes:
                cls_id = int(box.cls[0])
                cls_name = str(names.get(cls_id, "")).lower()
                if cls_name != TARGET_CLASS:
                    continue
                x1, y1, x2, y2 = map(float, box.xyxy[0].tolist())
                conf = float(box.conf[0])
                detections.append(
                    Detection(x1=x1, y1=y1, x2=x2, y2=y2, confidence=conf, label=cls_name)
                )
                cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (0, 200, 255), 2)
                cv2.putText(
                    annotated,
                    f"{cls_name} {conf:.2f}",
                    (int(x1), max(15, int(y1) - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 200, 255),
                    1,
                )

        anomaly = analyzer.analyze(detections, frame_w, frame_h)
        now = time.monotonic()
        if anomaly.detected and (now - last_alert_time) >= ALERT_COOLDOWN_SECONDS:
            last_alert_time = now
            cv2.putText(
                annotated,
                f"ANOMALY: {anomaly.anomaly_type.upper()} ({anomaly.details})",
                (20, frame_h - 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 0, 255),
                2,
            )
            await publish_alert(anomaly.anomaly_type, anomaly.confidence, annotated)

        # ~2 FPS inference loop to keep CPU usage light on edge hardware
        await asyncio.sleep(0.5)


if __name__ == "__main__":
    asyncio.run(run_vision_loop())
