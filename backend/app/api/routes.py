import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from PIL import Image, ImageDraw
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.hardware.modbus_client import COIL_MAP, hardware_controller
from app.models import Incident, Schedule, Telemetry
from app.schemas import (
    HardwareCommand,
    HardwareStateOut,
    IncidentOut,
    ScheduleCreate,
    ScheduleOut,
    TelemetryOut,
)
from app.services.incident_service import approve_incident, reject_incident
from app.services.mqtt_handler import TOPIC_VISION_ALERT, handle_vision_alert, publish_mqtt
from app.services.scheduler import add_or_update_job, remove_job
from app.services.ws_manager import ws_manager

router = APIRouter()


@router.get("/api/health")
async def health_check() -> dict:
    return {
        "status": "ok",
        "plc_status": hardware_controller.plc_status,
        "mock_hardware": settings.MOCK_HARDWARE,
    }


@router.get("/api/hardware/state", response_model=list[HardwareStateOut])
async def get_hardware_states() -> list[dict]:
    return await hardware_controller.get_all_states()


@router.post("/api/hardware/{device}/control", response_model=HardwareStateOut)
async def control_hardware(device: str, cmd: HardwareCommand) -> dict:
    if device not in COIL_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown device: {device}")

    turn_on = cmd.action == "ON"
    duration_sec = cmd.duration_sec
    if device == "medicine" and turn_on and duration_sec is None:
        duration_sec = 5

    return await hardware_controller.set_device(
        device=device,
        turn_on=turn_on,
        duration_sec=duration_sec,
        source="web_manual",
    )


@router.get("/api/incidents", response_model=list[IncidentOut])
async def list_incidents(limit: int = 50, db: AsyncSession = Depends(get_db)) -> list[Incident]:
    result = await db.execute(select(Incident).order_by(desc(Incident.created_at)).limit(limit))
    return list(result.scalars().all())


@router.post("/api/incidents/{incident_id}/approve", response_model=IncidentOut)
async def approve_incident_endpoint(incident_id: int) -> Incident:
    inc = await approve_incident(incident_id, approved_by="web_operator")
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


@router.post("/api/incidents/{incident_id}/reject", response_model=IncidentOut)
async def reject_incident_endpoint(incident_id: int) -> Incident:
    inc = await reject_incident(incident_id, rejected_by="web_operator")
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


@router.post("/api/incidents/simulate")
async def simulate_incident() -> dict:
    """Generate a synthetic camera frame and trigger an AI Vision alert via MQTT."""
    os.makedirs(settings.INCIDENTS_DIR, exist_ok=True)
    filename = f"sim_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
    file_path = os.path.join(settings.INCIDENTS_DIR, filename)

    img = Image.new("RGB", (640, 360), color=(34, 42, 53))
    draw = ImageDraw.Draw(img)
    # Draw simulated poultry coop zone & crowding cluster
    draw.rectangle([20, 20, 620, 340], outline=(100, 116, 139), width=2)
    draw.rectangle([40, 60, 310, 290], outline=(239, 68, 68), width=3)
    for idx, (cx, cy) in enumerate(
        [(95, 130), (140, 155), (185, 140), (120, 200), (170, 220), (225, 190), (255, 145)],
        start=1,
    ):
        draw.ellipse([cx - 16, cy - 12, cx + 16, cy + 12], fill=(245, 158, 11), outline=(254, 240, 138))
        draw.text((cx - 10, cy - 6), f"B{idx}", fill=(15, 23, 42))

    draw.rectangle([40, 32, 330, 58], fill=(239, 68, 68))
    draw.text((48, 39), "ALERT: CROWDING (89%) - CAM_1 [SIM]", fill=(255, 255, 255))
    img.save(file_path, format="JPEG", quality=85)

    payload = {
        "camera_id": "cam_1",
        "anomaly_type": "crowding",
        "confidence": 0.89,
        "image_path": f"/incidents/{filename}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    try:
        await publish_mqtt(TOPIC_VISION_ALERT, payload)
    except Exception:
        await handle_vision_alert(payload)

    return {"status": "simulated", "payload": payload}


@router.get("/api/schedules", response_model=list[ScheduleOut])
async def list_schedules(db: AsyncSession = Depends(get_db)) -> list[Schedule]:
    result = await db.execute(select(Schedule).order_by(Schedule.cron_time))
    return list(result.scalars().all())


@router.post("/api/schedules", response_model=ScheduleOut)
async def create_schedule(data: ScheduleCreate, db: AsyncSession = Depends(get_db)) -> Schedule:
    job_id = f"sched_{data.device}_{uuid.uuid4().hex[:8]}"
    sched = Schedule(
        name=data.name,
        device=data.device,
        cron_time=data.cron_time,
        duration_sec=data.duration_sec,
        enabled=True,
        job_id=job_id,
    )
    db.add(sched)
    await db.commit()
    await db.refresh(sched)

    add_or_update_job(sched)
    return sched


@router.patch("/api/schedules/{schedule_id}/toggle", response_model=ScheduleOut)
async def toggle_schedule(schedule_id: int, db: AsyncSession = Depends(get_db)) -> Schedule:
    result = await db.execute(select(Schedule).where(Schedule.id == schedule_id))
    sched = result.scalar_one_or_none()
    if sched is None:
        raise HTTPException(status_code=404, detail="Schedule not found")

    sched.enabled = not sched.enabled
    await db.commit()
    await db.refresh(sched)

    if sched.enabled:
        add_or_update_job(sched)
    else:
        remove_job(sched.job_id)

    return sched


@router.delete("/api/schedules/{schedule_id}")
async def delete_schedule(schedule_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(select(Schedule).where(Schedule.id == schedule_id))
    sched = result.scalar_one_or_none()
    if sched is None:
        raise HTTPException(status_code=404, detail="Schedule not found")

    remove_job(sched.job_id)
    await db.delete(sched)
    await db.commit()
    return {"status": "deleted", "id": schedule_id}


@router.get("/api/telemetry/recent", response_model=list[TelemetryOut])
async def get_recent_telemetry(limit: int = 30, db: AsyncSession = Depends(get_db)) -> list[Telemetry]:
    result = await db.execute(select(Telemetry).order_by(desc(Telemetry.recorded_at)).limit(limit))
    rows = list(result.scalars().all())
    rows.reverse()
    return rows


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        await websocket.send_json(
            {
                "type": "init",
                "hardware": await hardware_controller.get_all_states(),
                "plc_status": hardware_controller.plc_status,
            }
        )
        while True:
            # Keep connection open; ignore client keepalive pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
