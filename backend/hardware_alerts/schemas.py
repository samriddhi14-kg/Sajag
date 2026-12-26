from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

Authority = Literal["ambulance", "rescue_force", "road_authority", "fire_brigade"]


@dataclass(frozen=True)
class PhotoAttachment:
    filename: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class AlertEvent:
    source: Literal["camera", "citizen"]
    incident_type: str
    location: str
    occurred_at: datetime
    confidence: float | None = None
    description: str = ""
    device_id: str = ""
    metadata: dict[str, Any] | None = None
    photos: tuple[PhotoAttachment, ...] = ()
    routed_to: tuple[str, ...] = ()
    ambulances_needed: tuple[int, int] | None = None

    @property
    def normalized_time(self) -> datetime:
        value = self.occurred_at
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class DetectionAlertInput(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    object_class: str = Field(
        validation_alias=AliasChoices("object_class", "incident_type", "type"),
        min_length=1,
        max_length=100,
    )
    location: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        validation_alias=AliasChoices("created_at", "occurred_at", "time"),
    )
    confidence: float | None = Field(default=None, ge=0, le=1)
    description: str = Field(default="", max_length=5000)
    device_id: str = Field(default="", max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)
    photo_base64: str | None = Field(
        default=None,
        validation_alias=AliasChoices("photo_base64", "image_base64"),
    )
    photo_filename: str = Field(
        default="incident.jpg",
        max_length=180,
        validation_alias=AliasChoices("photo_filename", "image_filename"),
    )
    photo_content_type: str = Field(
        default="image/jpeg",
        max_length=100,
        validation_alias=AliasChoices("photo_content_type", "image_content_type"),
    )


class CitizenReportInput(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    report_type: str = Field(
        validation_alias=AliasChoices("report_type", "type"),
        min_length=1,
        max_length=100,
    )
    occurred_at: datetime = Field(validation_alias=AliasChoices("occurred_at", "time"))
    location: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=10000)


class RecipientInput(BaseModel):
    authority: Authority
    email: str = Field(min_length=3, max_length=254)


class LoraBroadcastInput(BaseModel):
    message: str = Field(min_length=1, max_length=240)

    @field_validator("message")
    @classmethod
    def require_single_line(cls, value: str) -> str:
        if "\n" in value or "\r" in value:
            raise ValueError("LoRa messages must fit on one line.")
        normalized = value.strip()
        if not normalized:
            raise ValueError("LoRa messages cannot be empty.")
        return normalized


class LoraPortSettingsInput(BaseModel):
    port: str | None = Field(default=None, max_length=128)
    baud_rate: Literal[9600] = 9600

    @field_validator("port")
    @classmethod
    def normalize_port(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if any(ord(character) < 32 for character in normalized):
            raise ValueError("Serial port must not contain control characters.")
        return normalized


class HardwareCommand(BaseModel):
    command: Literal["ON", "OFF"]

    @field_validator("command", mode="before")
    @classmethod
    def normalize_command(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value
