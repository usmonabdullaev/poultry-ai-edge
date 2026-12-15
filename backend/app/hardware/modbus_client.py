import asyncio
import json
import logging
from datetime import datetime, timezone

from pymodbus.client import AsyncModbusTcpClient
from sqlalchemy import select

from app.config import settings
from app.database import async_session_factory, redis_client
from app.models import HardwareState
from app.services.ws_manager import ws_manager

logger = logging.getLogger("modbus_client")

COIL_MAP: dict[str, dict] = {
    "feeder": {"coil": 0, "label": "Шнек подачи корма"},
    "water": {"coil": 1, "label": "Клапан подачи воды"},
    "medicine": {"coil": 2, "label": "Дозатор медикаментов"},
    "lighting": {"coil": 3, "label": "Освещение птичника"},
}

HARD_MEDICINE_MAX_SEC = 10


class ModbusHardwareController:
    def __init__(self) -> None:
        self._timers: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()
        self._plc_connected: bool = settings.MOCK_HARDWARE

    @property
    def plc_status(self) -> str:
        if settings.MOCK_HARDWARE:
            return "MOCK (Симуляция ПЛК)"
        return "ONLINE" if self._plc_connected else "OFFLINE"

    async def initialize_states(self) -> None:
        """Ensure all coils exist in PostgreSQL and Redis with default OFF state on startup."""
        async with async_session_factory() as session:
            for device in COIL_MAP:
                result = await session.execute(
                    select(HardwareState).where(HardwareState.device == device)
                )
                row = result.scalar_one_or_none()
                if row is None:
                    row = HardwareState(device=device, is_on=False, last_duration_sec=None)
                    session.add(row)
                else:
                    # Safety: reset all relays to OFF on edge server restart
                    row.is_on = False
                await self._save_redis_state(device, False, row.last_duration_sec)
            await session.commit()
        logger.info("Hardware states initialized (MOCK_HARDWARE=%s)", settings.MOCK_HARDWARE)

    async def _save_redis_state(
        self, device: str, is_on: bool, duration_sec: int | None
    ) -> None:
        payload = {
            "device": device,
            "coil": COIL_MAP[device]["coil"],
            "label": COIL_MAP[device]["label"],
            "is_on": is_on,
            "last_duration_sec": duration_sec,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            await redis_client.set(f"hardware:state:{device}", json.dumps(payload))
        except Exception as exc:
            logger.warning("Redis write failed for %s: %s", device, exc)

    async def _write_coil(self, device: str, state: bool) -> bool:
        coil_addr = COIL_MAP[device]["coil"]
        if settings.MOCK_HARDWARE:
            action_str = "ON (TRUE)" if state else "OFF (FALSE)"
            logger.info(
                "[MOCK PLC] Coil %d (%s / %s) -> %s",
                coil_addr,
                device,
                COIL_MAP[device]["label"],
                action_str,
            )
            self._plc_connected = True
            return True

        client = AsyncModbusTcpClient(host=settings.PLC_HOST, port=settings.PLC_PORT, timeout=3)
        try:
            connected = await client.connect()
            if not connected:
                self._plc_connected = False
                logger.error("Failed to connect to PLC at %s:%d", settings.PLC_HOST, settings.PLC_PORT)
                return False
            res = await client.write_coil(coil_addr, state, slave=settings.PLC_UNIT_ID)
            if res.isError():
                logger.error("Modbus error writing Coil %d: %s", coil_addr, res)
                self._plc_connected = False
                return False
            self._plc_connected = True
            logger.info("[PLC] Coil %d (%s) -> %s", coil_addr, device, state)
            return True
        except Exception as exc:
            self._plc_connected = False
            logger.exception("Modbus exception for Coil %d: %s", coil_addr, exc)
            return False
        finally:
            client.close()

    async def set_device(
        self, device: str, turn_on: bool, duration_sec: int | None = None, source: str = "manual"
    ) -> dict:
        if device not in COIL_MAP:
            raise ValueError(f"Unknown device: {device}")

        # Strict software safety guard for medicine dispenser (Coil 2): max 10 sec per cycle
        if device == "medicine" and turn_on:
            max_allowed = min(settings.MEDICINE_MAX_DURATION_SEC, HARD_MEDICINE_MAX_SEC)
            requested = duration_sec if duration_sec is not None else 5
            duration_sec = max(1, min(requested, max_allowed))
            logger.warning(
                "[SAFETY GUARD] Medicine dispenser (Coil 2) activated by '%s' for %d sec (max=%d sec)",
                source,
                duration_sec,
                max_allowed,
            )

        async with self._lock:
            existing_timer = self._timers.pop(device, None)
            if existing_timer and not existing_timer.done():
                existing_timer.cancel()

            ok = await self._write_coil(device, turn_on)
            now = datetime.now(timezone.utc)

            async with async_session_factory() as session:
                result = await session.execute(
                    select(HardwareState).where(HardwareState.device == device)
                )
                row = result.scalar_one_or_none()
                if row is None:
                    row = HardwareState(
                        device=device,
                        is_on=turn_on if ok else False,
                        last_duration_sec=duration_sec if turn_on else None,
                        updated_at=now,
                    )
                    session.add(row)
                else:
                    row.is_on = turn_on if ok else row.is_on
                    if turn_on and duration_sec is not None:
                        row.last_duration_sec = duration_sec
                    row.updated_at = now
                await session.commit()

            await self._save_redis_state(device, turn_on if ok else False, duration_sec)

            if ok and turn_on and duration_sec is not None:
                self._timers[device] = asyncio.create_task(
                    self._auto_off_after(device, duration_sec)
                )

        state_payload = await self.get_device_state(device)
        await ws_manager.broadcast(
            {
                "type": "hardware_state",
                "data": state_payload,
                "plc_status": self.plc_status,
            }
        )
        return state_payload

    async def _auto_off_after(self, device: str, delay_sec: int) -> None:
        try:
            await asyncio.sleep(delay_sec)
            logger.info("Auto-off timer expired for '%s' after %d sec", device, delay_sec)
            await self.set_device(device, turn_on=False, source="auto_off_timer")
        except asyncio.CancelledError:
            pass

    async def get_device_state(self, device: str) -> dict:
        try:
            cached = await redis_client.get(f"hardware:state:{device}")
            if cached:
                return json.loads(cached)
        except Exception:
            pass

        async with async_session_factory() as session:
            result = await session.execute(
                select(HardwareState).where(HardwareState.device == device)
            )
            row = result.scalar_one_or_none()
            return {
                "device": device,
                "coil": COIL_MAP[device]["coil"],
                "label": COIL_MAP[device]["label"],
                "is_on": row.is_on if row else False,
                "last_duration_sec": row.last_duration_sec if row else None,
                "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
            }

    async def get_all_states(self) -> list[dict]:
        return [await self.get_device_state(device) for device in COIL_MAP]


hardware_controller = ModbusHardwareController()
