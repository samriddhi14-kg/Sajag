from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class DetectionCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    device_id: str = Field(min_length=1, max_length=128)
    object_class: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DetectionRecord(DetectionCreate):
    id: str
    created_at: datetime
    image_path: str | None = None


class DeviceRecord(BaseModel):
    id: str
    device_type: str
    name: str
    is_active: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class SpeakerControl(BaseModel):
    speaker_id: str = Field(default="default", min_length=1, max_length=128)
    command: Literal["ON", "OFF"]
    message: str | None = Field(default=None, max_length=500)

    @field_validator("command", mode="before")
    @classmethod
    def normalize_command(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value


class LightControl(BaseModel):
    light_id: str = Field(default="default", min_length=1, max_length=128)
    command: Literal["ON", "OFF"]

    @field_validator("command", mode="before")
    @classmethod
    def normalize_command(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value


class CitizenReport(BaseModel):
    report_id: str
    report_type: str
    occurred_at: datetime
    location: str
    description: str
    evidence: list[str] = Field(default_factory=list)
    created_at: datetime


class ReportSubmission(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    report_type: str = Field(validation_alias=AliasChoices("type", "report_type"), min_length=1, max_length=100)
    occurred_at: datetime = Field(validation_alias=AliasChoices("time", "occurred_at"))
    location: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=10000)
