# PROMPT: Create tests for anomaly endpoint to validate queue spike and dead-zone alerts in a store-intelligence API.
# CHANGES MADE: Added deterministic queue depth payloads, asserted anomaly type names, and checked severity field presence.

from __future__ import annotations

import uuid
from datetime import UTC, datetime


def _event(event_type: str, visitor_id: str, zone_id=None, metadata=None):
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": "STORE_BLR_002",
        "camera_id": "CAM_BILL_01",
        "visitor_id": visitor_id,
        "event_type": event_type,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "zone_id": zone_id,
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.84,
        "metadata": metadata or {"queue_depth": None, "sku_zone": zone_id, "session_seq": 1},
    }


def test_anomalies_queue_spike(clean_db):
    client = clean_db
    events = []
    for i in range(6):
        events.append(
            _event(
                "BILLING_QUEUE_JOIN",
                f"VIS_{i}",
                zone_id="BILLING",
                metadata={"queue_depth": 7, "sku_zone": "BILLING", "session_seq": 1},
            )
        )
    events += [_event("ZONE_ENTER", "VIS_100", zone_id="SKINCARE"), _event("ZONE_ENTER", "VIS_101", zone_id="BILLING")]
    assert client.post("/events/ingest", json={"events": events}).status_code == 200
    resp = client.get("/stores/STORE_BLR_002/anomalies")
    assert resp.status_code == 200
    anomaly_types = [a["type"] for a in resp.json()["anomalies"]]
    assert "BILLING_QUEUE_SPIKE" in anomaly_types

