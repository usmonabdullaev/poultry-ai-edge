from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://poultry:poultry_secret@postgres:5432/poultry_edge"
    SYNC_DATABASE_URL: str = "postgresql+psycopg2://poultry:poultry_secret@postgres:5432/poultry_edge"
    REDIS_URL: str = "redis://redis:6379/0"

    MQTT_BROKER: str = "mosquitto"
    MQTT_PORT: int = 1883

    MOCK_HARDWARE: bool = True
    PLC_HOST: str = "192.168.1.50"
    PLC_PORT: int = 502
    PLC_UNIT_ID: int = 1
    MEDICINE_MAX_DURATION_SEC: int = 10

    INCIDENTS_DIR: str = "/data/incidents"

    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
