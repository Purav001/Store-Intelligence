from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db import EventRecord
from app.metrics import get_store_metrics, get_zone_activity_last_minutes


def get_anomalies(db: Session, store_id: str) -> dict:
    anomalies = []
    now = datetime.now(UTC)
    recent = now - timedelta(minutes=10)
    baseline = now - timedelta(hours=1)

    recent_rows = db.execute(
        select(EventRecord.metadata_json)
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.timestamp >= recent,
                EventRecord.is_staff.is_(False),
            )
        )
    ).all()
    baseline_rows = db.execute(
        select(EventRecord.metadata_json)
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.timestamp >= baseline,
                EventRecord.timestamp < recent,
                EventRecord.is_staff.is_(False),
            )
        )
    ).all()
    recent_depth = [json.loads(r[0]).get("queue_depth", 0) for r in recent_rows if r[0]]
    baseline_depth = [json.loads(r[0]).get("queue_depth", 0) for r in baseline_rows if r[0]]
    recent_avg = (sum(recent_depth) / len(recent_depth)) if recent_depth else 0
    baseline_avg = (sum(baseline_depth) / len(baseline_depth)) if baseline_depth else 1
    if recent_avg >= max(4, baseline_avg * 1.8):
        anomalies.append(
            {
                "type": "BILLING_QUEUE_SPIKE",
                "severity": "WARN" if recent_avg < 7 else "CRITICAL",
                "suggested_action": "Open an additional billing counter and route staff to queue management.",
                "details": {"recent_avg_queue_depth": round(recent_avg, 2), "baseline_avg_queue_depth": round(baseline_avg, 2)},
            }
        )

    metrics = get_store_metrics(db, store_id)
    conv_now = metrics["conversion_rate"]
    week_start = now - timedelta(days=7)
    daily_conv = []
    for day in range(7):
        day_start = week_start + timedelta(days=day)
        day_end = day_start + timedelta(days=1)
        visitors = db.scalar(
            select(func.count(func.distinct(EventRecord.visitor_id))).where(
                and_(
                    EventRecord.store_id == store_id,
                    EventRecord.event_type.in_(["ENTRY", "REENTRY"]),
                    EventRecord.timestamp >= day_start,
                    EventRecord.timestamp < day_end,
                    EventRecord.is_staff.is_(False),
                )
            )
        ) or 0
        purchases = db.scalar(
            select(func.count(EventRecord.event_id)).where(
                and_(
                    EventRecord.store_id == store_id,
                    EventRecord.event_type == "BILLING_QUEUE_JOIN",
                    EventRecord.timestamp >= day_start,
                    EventRecord.timestamp < day_end,
                    EventRecord.is_staff.is_(False),
                )
            )
        ) or 0
        if visitors:
            daily_conv.append(purchases / visitors)
    week_avg = (sum(daily_conv) / len(daily_conv)) if daily_conv else 0
    if week_avg > 0 and conv_now < week_avg * 0.7:
        anomalies.append(
            {
                "type": "CONVERSION_DROP",
                "severity": "WARN" if conv_now > week_avg * 0.5 else "CRITICAL",
                "suggested_action": "Check staffing and checkout friction; conversion is significantly below trailing weekly trend.",
                "details": {"today_conversion_rate": conv_now, "seven_day_avg": round(week_avg, 4)},
            }
        )

    zone_activity = get_zone_activity_last_minutes(db, store_id, minutes=30)
    all_zones = set(
        db.scalars(select(EventRecord.zone_id).where(and_(EventRecord.store_id == store_id, EventRecord.zone_id.is_not(None)))).all()
    )
    dead_zones = sorted([zone for zone in all_zones if zone_activity.get(zone, 0) == 0 and zone != "BILLING"])
    if dead_zones:
        anomalies.append(
            {
                "type": "DEAD_ZONE",
                "severity": "INFO" if len(dead_zones) == 1 else "WARN",
                "suggested_action": "Review merchandising and staff assistance in low-traffic zones.",
                "details": {"zones": dead_zones},
            }
        )

    return {"store_id": store_id, "as_of": now.isoformat(), "anomalies": anomalies}

