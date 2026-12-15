import asyncio
import logging
import os
from aiogram import Bot, Dispatcher, F
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup

from app.config import settings
from app.models import Incident
from app.services.incident_service import approve_incident, reject_incident

logger = logging.getLogger("telegram_bot")


class TelegramAlertService:
    def __init__(self) -> None:
        self.bot: Bot | None = None
        self.dp: Dispatcher | None = None
        self._polling_task: asyncio.Task | None = None

        if settings.TELEGRAM_BOT_TOKEN.strip():
            try:
                self.bot = Bot(token=settings.TELEGRAM_BOT_TOKEN.strip())
                self.dp = Dispatcher()
                self._register_handlers()
                logger.info("Telegram bot initialized")
            except Exception as exc:
                logger.warning("Failed to initialize Telegram bot: %s", exc)
                self.bot = None
                self.dp = None

    def _register_handlers(self) -> None:
        if not self.dp:
            return

        @self.dp.callback_query(F.data.startswith("approve:"))
        async def handle_approve(callback: CallbackQuery) -> None:
            try:
                incident_id = int(callback.data.split(":", 1)[1])
                inc = await approve_incident(incident_id, approved_by="telegram_vet")
                if inc:
                    await callback.answer("Подача лекарств (5 сек) запущена!")
                    await callback.message.edit_reply_markup(reply_markup=None)
                    await callback.message.reply(f"✅ Инцидент #{incident_id}: лекарство подано (5 сек).")
                else:
                    await callback.answer("Инцидент не найден", show_alert=True)
            except Exception as exc:
                logger.warning("Telegram approve callback error: %s", exc)

        @self.dp.callback_query(F.data.startswith("reject:"))
        async def handle_reject(callback: CallbackQuery) -> None:
            try:
                incident_id = int(callback.data.split(":", 1)[1])
                inc = await reject_incident(incident_id, rejected_by="telegram_vet")
                if inc:
                    await callback.answer("Инцидент отклонен")
                    await callback.message.edit_reply_markup(reply_markup=None)
                    await callback.message.reply(f"❌ Инцидент #{incident_id} проигнорирован.")
                else:
                    await callback.answer("Инцидент не найден", show_alert=True)
            except Exception as exc:
                logger.warning("Telegram reject callback error: %s", exc)

    def start_polling(self) -> None:
        if self.bot and self.dp:
            self._polling_task = asyncio.create_task(self._poll_loop())

    async def _poll_loop(self) -> None:
        while True:
            try:
                logger.info("Starting Telegram bot polling...")
                await self.dp.start_polling(self.bot, handle_signals=False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Telegram polling error (offline?): %s. Retrying in 30s...", exc)
                await asyncio.sleep(30)

    async def stop(self) -> None:
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
        if self.bot:
            try:
                await self.bot.session.close()
            except Exception:
                pass

    async def send_incident_alert(self, incident: Incident) -> None:
        if not self.bot or not settings.TELEGRAM_CHAT_ID.strip():
            return

        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Добавить лекарство (5 сек)",
                        callback_data=f"approve:{incident.id}",
                    ),
                    InlineKeyboardButton(
                        text="❌ Игнорировать",
                        callback_data=f"reject:{incident.id}",
                    ),
                ]
            ]
        )
        caption = (
            f"🚨 Тревога ИИ #{incident.id}\n"
            f"Камера: {incident.camera_id}\n"
            f"Аномалия: {incident.anomaly_type}\n"
            f"Уверенность: {incident.confidence:.0%}"
        )

        # Map /incidents/filename.jpg -> /data/incidents/filename.jpg
        filename = os.path.basename(incident.image_path)
        local_path = os.path.join(settings.INCIDENTS_DIR, filename)

        try:
            if os.path.exists(local_path):
                await self.bot.send_photo(
                    chat_id=settings.TELEGRAM_CHAT_ID.strip(),
                    photo=FSInputFile(local_path),
                    caption=caption,
                    reply_markup=keyboard,
                )
            else:
                await self.bot.send_message(
                    chat_id=settings.TELEGRAM_CHAT_ID.strip(),
                    text=caption,
                    reply_markup=keyboard,
                )
        except Exception as exc:
            logger.warning("Failed to send Telegram alert (offline mode): %s", exc)


telegram_service = TelegramAlertService()
