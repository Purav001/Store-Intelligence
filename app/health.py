from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import EventRecord


def get_health(db: Session) -> dict:
    now = datetime.now(UTC)
    rows = db.execute(
        select(EventRecord.store_id, func.max(EventRecord.timestamp))
        .group_by(EventRecord.store_id)
        .order_by(EventRecord.store_id)
    ).all()
    stores = []
    for store_id, ts in rows:
        lag_seconds = int((now - ts).total_seconds()) if ts else None
        warning = "STALE_FEED" if ts and now - ts > timedelta(minutes=10) else None
        stores.append(
            {
                "store_id": store_id,
                "last_event_timestamp": ts.isoformat() if ts else None,
                "lag_seconds": lag_seconds,
                "warning": warning,
            }
        )
    overall = "ok" if all(s["warning"] is None for s in stores) else "degraded"
    return {"status": overall, "timestamp": now.isoformat(), "stores": stores}

