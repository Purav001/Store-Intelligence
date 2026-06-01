from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db import EventRecord, POSTransaction


def _today_window() -> tuple[datetime, datetime]:
    now = datetime.now(UTC)
    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    return start, now


def _converted_visitors(db: Session, store_id: str, start: datetime, end: datetime) -> set[str]:
    billing_rows = db.execute(
        select(EventRecord.visitor_id, EventRecord.timestamp)
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type.in_(["BILLING_QUEUE_JOIN", "ZONE_ENTER"]),
                EventRecord.zone_id == "BILLING",
                EventRecord.timestamp >= start - timedelta(minutes=10),
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
    ).all()
    purchases = db.execute(
        select(POSTransaction.timestamp)
        .where(and_(POSTransaction.store_id == store_id, POSTransaction.timestamp >= start, POSTransaction.timestamp <= end))
    ).all()
    converted: set[str] = set()
    purchase_times = [p[0] for p in purchases]
    for visitor_id, billing_ts in billing_rows:
        if any(billing_ts <= p_ts and p_ts - billing_ts <= timedelta(minutes=5) for p_ts in purchase_times):
            converted.add(visitor_id)
    return converted


def get_store_metrics(db: Session, store_id: str) -> dict:
    start, end = _today_window()
    unique_visitors = db.scalar(
        select(func.count(func.distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type.in_(["ENTRY", "REENTRY"]),
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
    ) or 0

    converted = _converted_visitors(db, store_id, start, end)
    conversion_rate = (len(converted) / unique_visitors) if unique_visitors else 0.0

    zone_rows = db.execute(
        select(EventRecord.zone_id, func.avg(EventRecord.dwell_ms))
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.zone_id.is_not(None),
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
        .group_by(EventRecord.zone_id)
    ).all()
    avg_dwell_per_zone = {row[0]: round((row[1] or 0) / 1000.0, 2) for row in zone_rows}

    queue_rows = db.execute(
        select(EventRecord.metadata_json)
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
    ).all()
    queue_depth_values = []
    for row in queue_rows:
        payload = json.loads(row[0]) if row[0] else {}
        depth = payload.get("queue_depth")
        if isinstance(depth, int):
            queue_depth_values.append(depth)
    queue_depth = round(sum(queue_depth_values) / len(queue_depth_values), 2) if queue_depth_values else 0.0

    abandons = db.scalar(
        select(func.count(EventRecord.event_id)).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_ABANDON",
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
    ) or 0
    joins = db.scalar(
        select(func.count(EventRecord.event_id)).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
    ) or 0
    abandonment_rate = (abandons / joins) if joins else 0.0

    return {
        "store_id": store_id,
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "unique_visitors": unique_visitors,
        "conversion_rate": round(conversion_rate, 4),
        "avg_dwell_per_zone_seconds": avg_dwell_per_zone,
        "queue_depth": queue_depth,
        "abandonment_rate": round(abandonment_rate, 4),
    }


def get_funnel(db: Session, store_id: str) -> dict:
    start, end = _today_window()
    visitors = set(
        db.scalars(
            select(EventRecord.visitor_id).where(
                and_(
                    EventRecord.store_id == store_id,
                    EventRecord.event_type.in_(["ENTRY", "REENTRY"]),
                    EventRecord.timestamp >= start,
                    EventRecord.timestamp <= end,
                    EventRecord.is_staff.is_(False),
                )
            )
        ).all()
    )
    zone_visited = set(
        db.scalars(
            select(EventRecord.visitor_id).where(
                and_(
                    EventRecord.store_id == store_id,
                    EventRecord.event_type == "ZONE_ENTER",
                    EventRecord.timestamp >= start,
                    EventRecord.timestamp <= end,
                    EventRecord.is_staff.is_(False),
                )
            )
        ).all()
    )
    queue = set(
        db.scalars(
            select(EventRecord.visitor_id).where(
                and_(
                    EventRecord.store_id == store_id,
                    EventRecord.event_type == "BILLING_QUEUE_JOIN",
                    EventRecord.timestamp >= start,
                    EventRecord.timestamp <= end,
                    EventRecord.is_staff.is_(False),
                )
            )
        ).all()
    )
    purchased = _converted_visitors(db, store_id, start, end)

    stages = [("entry", visitors), ("zone_visit", zone_visited), ("billing_queue", queue), ("purchase", purchased)]
    result = []
    prev_count = None
    for name, items in stages:
        count = len(items)
        dropoff = 0.0 if prev_count in (None, 0) else round((prev_count - count) / prev_count * 100, 2)
        result.append({"stage": name, "count": count, "dropoff_pct": dropoff})
        prev_count = count
    return {"store_id": store_id, "stages": result}


def get_heatmap(db: Session, store_id: str) -> dict:
    start, end = _today_window()
    rows = db.execute(
        select(EventRecord.zone_id, func.count(EventRecord.event_id), func.avg(EventRecord.dwell_ms))
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.zone_id.is_not(None),
                EventRecord.timestamp >= start,
                EventRecord.timestamp <= end,
                EventRecord.is_staff.is_(False),
            )
        )
        .group_by(EventRecord.zone_id)
    ).all()

    max_visits = max([r[1] for r in rows], default=1)
    heatmap = []
    for zone_id, visits, avg_dwell in rows:
        normalized = int((visits / max_visits) * 100) if max_visits else 0
        heatmap.append(
            {
                "zone_id": zone_id,
                "visit_count": visits,
                "avg_dwell_seconds": round((avg_dwell or 0) / 1000.0, 2),
                "normalized_intensity": normalized,
            }
        )
    sessions = db.scalar(
        select(func.count(func.distinct(EventRecord.visitor_id))).where(
            and_(EventRecord.store_id == store_id, EventRecord.timestamp >= start, EventRecord.timestamp <= end, EventRecord.is_staff.is_(False))
        )
    ) or 0
    return {"store_id": store_id, "zones": heatmap, "data_confidence": "LOW" if sessions < 20 else "HIGH"}


def get_zone_activity_last_minutes(db: Session, store_id: str, minutes: int = 30) -> dict[str, int]:
    window_start = datetime.now(UTC) - timedelta(minutes=minutes)
    rows = db.execute(
        select(EventRecord.zone_id, func.count(EventRecord.event_id))
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "ZONE_ENTER",
                EventRecord.timestamp >= window_start,
                EventRecord.is_staff.is_(False),
                EventRecord.zone_id.is_not(None),
            )
        )
        .group_by(EventRecord.zone_id)
    ).all()
    return defaultdict(int, {zone: count for zone, count in rows})

