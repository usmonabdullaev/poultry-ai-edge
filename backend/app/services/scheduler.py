import logging
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from app.config import settings
from app.database import async_session_factory
from app.hardware.modbus_client import hardware_controller
from app.models import Schedule

logger = logging.getLogger("scheduler")

scheduler: AsyncIOScheduler | None = None


async def execute_scheduled_device(device: str, duration_sec: int, schedule_name: str = "") -> None:
    """Top-level job function persisted in APScheduler PostgreSQL jobstore."""
    logger.info(
        "Executing scheduled task '%s': device=%s, duration=%ds",
        schedule_name,
        device,
        duration_sec,
    )
    await hardware_controller.set_device(
        device=device,
        turn_on=True,
        duration_sec=duration_sec,
        source=f"schedule:{schedule_name or device}",
    )


def init_scheduler() -> AsyncIOScheduler:
    global scheduler
    jobstores = {
        "default": SQLAlchemyJobStore(url=settings.SYNC_DATABASE_URL)
    }
    scheduler = AsyncIOScheduler(jobstores=jobstores, timezone="UTC")
    scheduler.start()
    logger.info("APScheduler started with PostgreSQL SQLAlchemyJobStore")
    return scheduler


def shutdown_scheduler() -> None:
    global scheduler
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler stopped")


async def sync_schedules_with_db() -> None:
    """Ensure enabled Schedule rows in DB have active jobs in APScheduler."""
    if scheduler is None:
        return
    async with async_session_factory() as session:
        result = await session.execute(select(Schedule))
        schedules = result.scalars().all()

    for sched in schedules:
        existing = scheduler.get_job(sched.job_id)
        if sched.enabled and existing is None:
            add_or_update_job(sched)
        elif not sched.enabled and existing is not None:
            remove_job(sched.job_id)


def add_or_update_job(sched: Schedule) -> None:
    if scheduler is None:
        return
    hour, minute = map(int, sched.cron_time.split(":"))
    trigger = CronTrigger(hour=hour, minute=minute)
    scheduler.add_job(
        execute_scheduled_device,
        trigger=trigger,
        id=sched.job_id,
        replace_existing=True,
        args=[sched.device, sched.duration_sec, sched.name],
    )
    logger.info("Scheduled job '%s' (%s at %s for %ds)", sched.job_id, sched.device, sched.cron_time, sched.duration_sec)


def remove_job(job_id: str) -> None:
    if scheduler is None:
        return
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
        logger.info("Removed scheduled job '%s'", job_id)
