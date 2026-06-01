from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db import EventRecord
from app.models import EventIn


@dataclass
class IngestStats:
    accepted: int = 0
    duplicates: int = 0


def ingest_events(db: Session, events: list[EventIn]) -> IngestStats:
    stats = IngestStats()
    for event in events:
        event_id = str(event.event_id)
        exists = db.get(EventRecord, event_id)
        if exists:
            stats.duplicates += 1
            continue

        db.add(
            EventRecord(
                event_id=event_id,
                store_id=event.store_id,
                camera_id=event.camera_id,
                visitor_id=event.visitor_id,
                event_type=event.event_type,
                timestamp=event.timestamp,
                zone_id=event.zone_id,
                dwell_ms=event.dwell_ms,
                is_staff=event.is_staff,
                confidence=event.confidence,
                metadata_json=json.dumps(event.metadata.model_dump()),
            )
        )
        stats.accepted += 1
    db.commit()
    return stats

