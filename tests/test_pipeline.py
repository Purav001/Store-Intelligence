# PROMPT: Write schema-focused tests for event emitter and session handling in a CV pipeline, including re-entry semantics.
# CHANGES MADE: Added explicit UUID/timestamp checks, ensured ENTRY then EXIT then REENTRY behavior, and validated metadata keys.

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from pipeline.emit import EventEmitter
from pipeline.tracker import SessionManager


def test_event_emitter_schema(tmp_path):
    out = tmp_path / "events.jsonl"
    emitter = EventEmitter(output_path=out, clip_start_utc=datetime(2026, 3, 3, 12, 0, tzinfo=UTC))
    event = emitter.emit(
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        visitor_id="VIS_001",
        event_type="ENTRY",
        frame_index=15,
        fps=15,
        zone_id=None,
        dwell_ms=0,
        is_staff=False,
        confidence=0.91,
        session_seq=1,
    )
    UUID(event["event_id"])
    assert event["timestamp"].endswith("Z")
    assert set(event["metadata"].keys()) == {"queue_depth", "sku_zone", "session_seq"}
    row = json.loads(out.read_text(encoding="utf-8").strip())
    assert row["event_id"] == event["event_id"]


def test_session_manager_reentry():
    mgr = SessionManager(store_id="STORE_BLR_002", reentry_window_seconds=180)
    now = datetime(2026, 3, 3, 12, 0, tzinfo=UTC)
    state1, is_new = mgr.upsert_track(1, now, (10, 10, 60, 120), None, 1080)
    assert is_new and state1.session_seq == 1
    exited = mgr.mark_exit(1, now)
    assert exited is not None
    state2, is_new2 = mgr.upsert_track(2, now, (12, 12, 62, 122), None, 1080)
    assert is_new2
    assert state2.visitor_id == state1.visitor_id
    assert state2.session_seq == 2

