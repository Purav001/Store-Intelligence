# PROMPT: Generate pytest cases for a FastAPI retail analytics API covering idempotent ingest, zero-purchase behavior, and staff exclusion from metrics.
# CHANGES MADE: Added stricter assertions for duplicate ingest counts, validated conversion math, and ensured is_staff events do not inflate visitors.

from __future__ import annotations

import uuid
from datetime import UTC, datetime


def _event(event_type: str, visitor_id: str, zone_id=None, is_staff=False, metadata=None):
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": "STORE_BLR_002",
        "camera_id": "CAM_ENTRY_01",
        "visitor_id": visitor_id,
        "event_type": event_type,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "zone_id": zone_id,
        "dwell_ms": 0,
        "is_staff": is_staff,
        "confidence": 0.91,
        "metadata": metadata or {"queue_depth": None, "sku_zone": zone_id, "session_seq": 1},
    }


def test_ingest_idempotent_and_partial_success(clean_db):
    client = clean_db
    good = _event("ENTRY", "VIS_1")
    bad = dict(good)
    bad["event_id"] = str(uuid.uuid4())
    bad["event_type"] = "UNKNOWN"
    resp = client.post("/events/ingest", json={"events": [good, bad]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 1
    assert body["invalid"] == 1

    dup = client.post("/events/ingest", json={"events": [good]})
    assert dup.status_code == 200
    assert dup.json()["duplicates"] == 1


def test_metrics_excludes_staff_and_handles_zero_purchases(clean_db):
    client = clean_db
    events = [
        _event("ENTRY", "VIS_101"),
        _event("ZONE_ENTER", "VIS_101", zone_id="BILLING"),
        _event("BILLING_QUEUE_JOIN", "VIS_101", zone_id="BILLING", metadata={"queue_depth": 2, "sku_zone": "BILLING", "session_seq": 1}),
        _event("ENTRY", "VIS_STAFF", is_staff=True),
        _event("ZONE_ENTER", "VIS_STAFF", zone_id="BILLING", is_staff=True),
    ]
    assert client.post("/events/ingest", json={"events": events}).status_code == 200
    resp = client.get("/stores/STORE_BLR_002/metrics")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["unique_visitors"] == 1
    assert payload["conversion_rate"] == 0.0
    assert payload["queue_depth"] >= 2

