from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


EventType = Literal[
    "ENTRY",
    "EXIT",
    "ZONE_ENTER",
    "ZONE_EXIT",
    "ZONE_DWELL",
    "BILLING_QUEUE_JOIN",
    "BILLING_QUEUE_ABANDON",
    "REENTRY",
]


class EventMetadata(BaseModel):
    queue_depth: int | None = None
    sku_zone: str | None = None
    session_seq: int = Field(default=1, ge=1)


class EventIn(BaseModel):
    event_id: UUID
    store_id: str = Field(min_length=3, max_length=64)
    camera_id: str = Field(min_length=3, max_length=64)
    visitor_id: str = Field(min_length=3, max_length=64)
    event_type: EventType
    timestamp: datetime
    zone_id: str | None = None
    dwell_ms: int = Field(default=0, ge=0)
    is_staff: bool = False
    confidence: float = Field(ge=0, le=1)
    metadata: EventMetadata

    @field_validator("zone_id")
    @classmethod
    def validate_zone_for_entry_exit(cls, value: str | None, info: Any) -> str | None:
        event_type = info.data.get("event_type")
        if event_type in {"ENTRY", "EXIT", "REENTRY"} and value is not None:
            raise ValueError("zone_id must be null for ENTRY/EXIT/REENTRY")
        return value


class IngestRequest(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=500)


class IngestError(BaseModel):
    index: int
    event_id: str | None = None
    error: str


class IngestResponse(BaseModel):
    accepted: int
    duplicates: int
    invalid: int
    errors: list[IngestError]

