import asyncio
import json
import logging
import random
from datetime import datetime, timezone

import aiomqtt

from app.config import settings
from app.database import async_session_factory
from app.hardware.modbus_client import hardware_controller
from app.models import Incident, Telemetry
from app.services.incident_service import serialize_incident
from app.services.telegram_bot import telegram_service
from app.services.ws_manager import ws_manager

logger = logging.getLogger("mqtt_handler")

TOPIC_VISION_ALERT = "poultry/vision/alert"
TOPIC_HARDWARE_CMD = "poultry/hardware/command"
TOPIC_TELEMETRY = "poultry/hardware/telemetry"


async def handle_vision_alert(payload: dict) -> None:
    camera_id = payload.get("camera_id", "cam_1")
    anomaly_type = payload.get("anomaly_type", "crowding")
    confidence = float(payload.get("confidence", 0.0))
    image_path = payload.get("image_path", "/incidents/placeholder.jpg")

    async with async_session_factory() as session:
        inc = Incident(
            camera_id=camera_id,
            anomaly_type=anomaly_type,
            confidence=confidence,
            image_path=image_path,
            status="PENDING",
        )
        session.add(inc)
        await session.commit()
        await session.refresh(inc)

    serialized = serialize_incident(inc)
    logger.warning(
        "New AI Vision incident #%d: %s (conf=%.2f, img=%s)",
        inc.id,
        inc.anomaly_type,
        inc.confidence,
        inc.image_path,
    )

    await ws_manager.broadcast({"type": "incident_alert", "data": serialized})
    asyncio.create_task(telegram_service.send_incident_alert(inc))


async def handle_hardware_command(payload: dict) -> None:
    device = payload.get("device")
    action = str(payload.get("action", "")).upper()
    duration_sec = payload.get("duration_sec")

    if not device or action not in ("ON", "OFF"):
        return

    # Safety: AI/MQTT bus cannot autonomously trigger medicine dispenser
    if device == "medicine":
        logger.warning("Blocked autonomous MQTT command for medicine dispenser")
        return

    await hardware_controller.set_device(
        device=device,
        turn_on=(action == "ON"),
        duration_sec=int(duration_sec) if duration_sec else None,
        source="mqtt",
    )


async def mqtt_listener_loop() -> None:
    while True:
        try:
            async with aiomqtt.Client(
                hostname=settings.MQTT_BROKER,
                port=settings.MQTT_PORT,
            ) as client:
                logger.info("Connected to MQTT broker %s:%d", settings.MQTT_BROKER, settings.MQTT_PORT)
                await client.subscribe(TOPIC_VISION_ALERT)
                await client.subscribe(TOPIC_HARDWARE_CMD)

                async for message in client.messages:
                    topic = str(message.topic)
                    try:
                        payload = json.loads(message.payload.decode("utf-8"))
                    except Exception:
                        logger.warning("Invalid JSON on topic %s", topic)
                        continue

                    if topic == TOPIC_VISION_ALERT:
                        await handle_vision_alert(payload)
                    elif topic == TOPIC_HARDWARE_CMD:
                        await handle_hardware_command(payload)

        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("MQTT connection error: %s. Reconnecting in 5s...", exc)
            await asyncio.sleep(5)


async def publish_mqtt(topic: str, payload: dict) -> None:
    try:
        async with aiomqtt.Client(
            hostname=settings.MQTT_BROKER,
            port=settings.MQTT_PORT,
        ) as client:
            await client.publish(topic, json.dumps(payload))
    except Exception as exc:
        logger.debug("MQTT publish failed (%s): %s", topic, exc)


async def telemetry_simulator_loop() -> None:
    """Generates poultry house telemetry every 5 seconds, saves to DB, publishes to MQTT and WS."""
    temp = 24.5
    humidity = 62.0
    while True:
        try:
            await asyncio.sleep(5)
            temp = round(max(18.0, min(32.0, temp + random.uniform(-0.3, 0.3))), 1)
            humidity = round(max(45.0, min(80.0, humidity + random.uniform(-0.8, 0.8))), 1)
            water_state = await hardware_controller.get_device_state("water")
            water_flow = round(random.uniform(1.8, 2.5), 2) if water_state.get("is_on") else round(random.uniform(0.0, 0.15), 2)
            now = datetime.now(timezone.utc)

            async with async_session_factory() as session:
                row = Telemetry(temp=temp, humidity=humidity, water_flow=water_flow, recorded_at=now)
                session.add(row)
                await session.commit()

            payload = {
                "temp": temp,
                "humidity": humidity,
                "water_flow": water_flow,
                "recorded_at": now.isoformat(),
            }
            await publish_mqtt(TOPIC_TELEMETRY, payload)
            await ws_manager.broadcast({"type": "telemetry", "data": payload})
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Telemetry loop error: %s", exc)
            await asyncio.sleep(5)
