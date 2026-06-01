from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


EVENT_TYPES = {
    "ENTRY",
    "EXIT",
    "ZONE_ENTER",
    "ZONE_EXIT",
    "ZONE_DWELL",
    "BILLING_QUEUE_JOIN",
    "BILLING_QUEUE_ABANDON",
    "REENTRY",
}


@dataclass
class EventEmitter:
    output_path: Path
    clip_start_utc: datetime

    def __post_init__(self) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

    def emit(
        self,
        *,
        store_id: str,
        camera_id: str,
        visitor_id: str,
        event_type: str,
        frame_index: int,
        fps: float,
        zone_id: str | None,
        dwell_ms: int,
        is_staff: bool,
        confidence: float,
        queue_depth: int | None = None,
        sku_zone: str | None = None,
        session_seq: int = 1,
    ) -> dict[str, Any]:
        if event_type not in EVENT_TYPES:
            raise ValueError(f"Unknown event_type: {event_type}")
        ts = self.clip_start_utc + timedelta(seconds=(frame_index / fps))
        payload = {
            "event_id": str(uuid.uuid4()),
            "store_id": store_id,
            "camera_id": camera_id,
            "visitor_id": visitor_id,
            "event_type": event_type,
            "timestamp": ts.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "zone_id": zone_id,
            "dwell_ms": max(0, int(dwell_ms)),
            "is_staff": bool(is_staff),
            "confidence": float(max(0.0, min(confidence, 1.0))),
            "metadata": {"queue_depth": queue_depth, "sku_zone": sku_zone, "session_seq": max(1, int(session_seq))},
        }
        with self.output_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
        return payload

