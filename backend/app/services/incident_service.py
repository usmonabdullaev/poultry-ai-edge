import logging
from datetime import datetime, timezone
from sqlalchemy import select

from app.database import async_session_factory
from app.hardware.modbus_client import hardware_controller
from app.models import Incident
from app.services.ws_manager import ws_manager

logger = logging.getLogger("incident_service")


def serialize_incident(inc: Incident) -> dict:
    return {
        "id": inc.id,
        "camera_id": inc.camera_id,
        "anomaly_type": inc.anomaly_type,
        "confidence": inc.confidence,
        "image_path": inc.image_path,
        "status": inc.status,
        "approved_by": inc.approved_by,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
    }


async def approve_incident(incident_id: int, approved_by: str = "web_operator") -> Incident | None:
    async with async_session_factory() as session:
        result = await session.execute(select(Incident).where(Incident.id == incident_id))
        inc = result.scalar_one_or_none()
        if inc is None:
            return None

        if inc.status == "PENDING":
            inc.status = "APPROVED"
            inc.approved_by = approved_by
            inc.resolved_at = datetime.now(timezone.utc)
            await session.commit()
            await session.refresh(inc)

            # Activate Coil 2 (medicine) for 5 seconds (enforced <= 10s by hardware controller)
            await hardware_controller.set_device(
                device="medicine",
                turn_on=True,
                duration_sec=5,
                source=f"incident_approve:{approved_by}",
            )

            await ws_manager.broadcast(
                {
                    "type": "incident_updated",
                    "data": serialize_incident(inc),
                }
            )
            logger.info("Incident #%d APPROVED by %s -> Coil 2 triggered for 5s", inc.id, approved_by)
        return inc


async def reject_incident(incident_id: int, rejected_by: str = "web_operator") -> Incident | None:
    async with async_session_factory() as session:
        result = await session.execute(select(Incident).where(Incident.id == incident_id))
        inc = result.scalar_one_or_none()
        if inc is None:
            return None

        if inc.status == "PENDING":
            inc.status = "REJECTED"
            inc.approved_by = rejected_by
            inc.resolved_at = datetime.now(timezone.utc)
            await session.commit()
            await session.refresh(inc)

            await ws_manager.broadcast(
                {
                    "type": "incident_updated",
                    "data": serialize_incident(inc),
                }
            )
            logger.info("Incident #%d REJECTED by %s", inc.id, rejected_by)
        return inc
