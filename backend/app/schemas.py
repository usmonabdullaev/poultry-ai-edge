from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


DeviceName = Literal["feeder", "water", "medicine", "lighting"]
ScheduleDeviceName = Literal["feeder", "water", "lighting"]


class HardwareCommand(BaseModel):
    action: Literal["ON", "OFF"]
    duration_sec: int | None = Field(default=None, ge=1, le=3600)


class HardwareStateOut(BaseModel):
    device: str
    coil: int
    label: str
    is_on: bool
    last_duration_sec: int | None = None
    updated_at: datetime | None = None


class ScheduleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    device: ScheduleDeviceName
    cron_time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_sec: int = Field(..., ge=5, le=3600)


class ScheduleOut(BaseModel):
    id: int
    name: str
    device: str
    cron_time: str
    duration_sec: int
    enabled: bool
    job_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class IncidentOut(BaseModel):
    id: int
    camera_id: str
    anomaly_type: str
    confidence: float
    image_path: str
    status: str
    approved_by: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class TelemetryOut(BaseModel):
    id: int | None = None
    temp: float
    humidity: float
    water_flow: float
    recorded_at: datetime

    class Config:
        from_attributes = True
