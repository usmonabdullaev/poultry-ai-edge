import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import settings
from app.database import init_db
from app.hardware.modbus_client import hardware_controller
from app.services.mqtt_handler import mqtt_listener_loop, telemetry_simulator_loop
from app.services.scheduler import init_scheduler, shutdown_scheduler, sync_schedules_with_db
from app.services.telegram_bot import telegram_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.INCIDENTS_DIR, exist_ok=True)
    await init_db()
    await hardware_controller.initialize_states()

    init_scheduler()
    await sync_schedules_with_db()

    mqtt_task = asyncio.create_task(mqtt_listener_loop())
    telemetry_task = asyncio.create_task(telemetry_simulator_loop())
    telegram_service.start_polling()

    logger.info("Poultry AI Edge Backend started successfully")
    try:
        yield
    finally:
        mqtt_task.cancel()
        telemetry_task.cancel()
        await telegram_service.stop()
        shutdown_scheduler()
        logger.info("Poultry AI Edge Backend shut down")


app = FastAPI(
    title="Poultry AI Edge API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
