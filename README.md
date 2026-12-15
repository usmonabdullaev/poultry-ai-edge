# Poultry AI Edge — Автономный Edge-узел управления птицефабрикой

Автономная система управления оборудованием птичника, видеоаналитики (YOLOv8) и безопасного дозирования медикаментов по принципу **Human-in-the-loop**. Работает полностью локально без обязательного доступа к интернету.

## Архитектура
- **Mosquitto (MQTT):** внутренняя шина событий (`poultry/vision/alert`, `poultry/hardware/command`, `poultry/hardware/telemetry`).
- **PostgreSQL 16 + Redis 7:** хранение расписаний (`APScheduler SQLAlchemyJobStore`), инцидентов, телеметрии и состояний реле ПЛК в реальном времени.
- **Backend (FastAPI):** REST API, WebSocket, Modbus TCP клиент (`MOCK_HARDWARE=True` для запуска без физического ПЛК), программная защита дозатора медикаментов (`Coil 2` — максимум 10 сек за цикл), опциональный Telegram-бот.
- **AI Vision (YOLOv8n + OpenCV):** анализ RTSP-потока с автоматическим fallback на синтетические кадры при отсутствии камеры.
- **Frontend (Nginx + Bootstrap 5 + Chart.js):** локальный Web UI; все библиотеки размещены в `frontend/vendor/`.

## Карта регистров (Modbus Coils)
| Coil | Устройство | Описание |
| --- | --- | --- |
| `0` | `feeder` | Шнек подачи корма |
| `1` | `water` | Клапан подачи воды |
| `2` | `medicine` | Дозатор медикаментов (строгий авто-таймер ≤ 10 сек) |
| `3` | `lighting` | Освещение птичника |

## Быстрый запуск
1. При необходимости скопируйте `.env.example` в `.env` и настройте параметры (по умолчанию `MOCK_HARDWARE=True`, `RTSP_URL` пуст — используется симуляция).
   ```bash
   cp .env.example .env
   ```
2. Запустите все сервисы одной командой:
   ```bash
   docker-compose up --build -d
   ```
3. Откройте локальный интерфейс оператора в браузере:
   - Web UI: `http://localhost`
   - API Healthcheck: `http://localhost/api/health`

## Сценарий проверки (Human-in-the-loop)
1. Откройте `http://localhost` и перейдите на вкладку **«Тревоги ИИ»**.
2. Нажмите кнопку **«Симулировать тревогу ИИ»**.
3. Система сгенерирует кадр в `/data/incidents/`, опубликует событие в MQTT `poultry/vision/alert`, сохранит инцидент в PostgreSQL и откроет всплывающее модальное окно на экране.
4. Нажмите **«Одобрить подачу лекарств (5 сек)»**.
5. Убедитесь в логах `backend`, что сработал `Coil 2` на 5 секунд и автоматически отключился:
   ```bash
   docker-compose logs -f backend
   ```
   Ожидаемые записи:
   - `[SAFETY GUARD] Medicine dispenser (Coil 2) activated by 'incident_approve:web_operator' for 5 sec`
   - `[MOCK PLC] Coil 2 (medicine / Дозатор медикаментов) -> ON (TRUE)`
   - через 5 секунд: `Auto-off timer expired for 'medicine' after 5 sec` и `[MOCK PLC] Coil 2 ... -> OFF (FALSE)`
