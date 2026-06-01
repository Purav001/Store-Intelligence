from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from ultralytics import YOLO

from pipeline.emit import EventEmitter
from pipeline.tracker import SessionManager


def load_layout(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def point_in_polygon(point: tuple[float, float], polygon: list[list[float]]) -> bool:
    contour = np.array(polygon, dtype=np.int32)
    return cv2.pointPolygonTest(contour, point, False) >= 0


def zone_for_bbox(box: tuple[float, float, float, float], zones: list[dict[str, Any]]) -> str | None:
    x1, y1, x2, y2 = box
    center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
    for zone in zones:
        poly = zone.get("polygon")
        if poly and point_in_polygon(center, poly):
            return zone["zone_id"]
    return None


def crossed_entry_line(prev_center: tuple[float, float] | None, center: tuple[float, float], line_x: float) -> str | None:
    if prev_center is None:
        return None
    if prev_center[0] < line_x <= center[0]:
        return "ENTRY"
    if prev_center[0] > line_x >= center[0]:
        return "EXIT"
    return None


def process_clip(
    model: YOLO,
    video_path: Path,
    store_id: str,
    camera_id: str,
    camera_cfg: dict[str, Any],
    output_path: Path,
    clip_start_utc: datetime,
) -> int:
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    manager = SessionManager(store_id=store_id)
    emitter = EventEmitter(output_path=output_path, clip_start_utc=clip_start_utc)
    zones = camera_cfg.get("zones", [])
    entry_line_x = float(camera_cfg.get("entry_line_x", 200))
    frames = 0
    events = 0
    prev_centers: dict[int, tuple[float, float]] = {}
    last_seen_frame: dict[int, int] = {}
    queue_depth = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames += 1
        if frames % max(1, int(fps // 2)) != 0:
            continue

        results = model.track(frame, persist=True, classes=[0], conf=0.2, tracker="bytetrack.yaml", verbose=False)
        boxes = results[0].boxes if results and results[0].boxes is not None else []

        active_ids: set[int] = set()
        now = clip_start_utc + timedelta(seconds=frames / fps)
        for b in boxes:
            if b.id is None:
                continue
            track_id = int(b.id.item())
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            conf = float(b.conf.item())
            box = (x1, y1, x2, y2)
            zone_id = zone_for_bbox(box, zones)
            state, is_new = manager.upsert_track(track_id, now, box, zone_id, frame_h)
            active_ids.add(track_id)
            last_seen_frame[track_id] = frames

            center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
            crossing = crossed_entry_line(prev_centers.get(track_id), center, entry_line_x)
            prev_centers[track_id] = center

            if crossing == "ENTRY":
                event_type = "REENTRY" if state.session_seq > 1 else "ENTRY"
                emitter.emit(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=state.visitor_id,
                    event_type=event_type,
                    frame_index=frames,
                    fps=fps,
                    zone_id=None,
                    dwell_ms=0,
                    is_staff=state.is_staff,
                    confidence=conf,
                    session_seq=state.session_seq,
                )
                events += 1
            elif crossing == "EXIT":
                emitter.emit(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=state.visitor_id,
                    event_type="EXIT",
                    frame_index=frames,
                    fps=fps,
                    zone_id=None,
                    dwell_ms=0,
                    is_staff=state.is_staff,
                    confidence=conf,
                    session_seq=state.session_seq,
                )
                events += 1

            if zone_id and zone_id != state.last_zone:
                if state.last_zone:
                    emitter.emit(
                        store_id=store_id,
                        camera_id=camera_id,
                        visitor_id=state.visitor_id,
                        event_type="ZONE_EXIT",
                        frame_index=frames,
                        fps=fps,
                        zone_id=state.last_zone,
                        dwell_ms=0,
                        is_staff=state.is_staff,
                        confidence=conf,
                        session_seq=state.session_seq,
                    )
                    events += 1
                emitter.emit(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=state.visitor_id,
                    event_type="ZONE_ENTER",
                    frame_index=frames,
                    fps=fps,
                    zone_id=zone_id,
                    dwell_ms=0,
                    is_staff=state.is_staff,
                    confidence=conf,
                    sku_zone=zone_id,
                    session_seq=state.session_seq,
                )
                events += 1
                state.last_zone = zone_id
                state.dwell_start = now

            if zone_id and state.dwell_start:
                dwell_ms = int((now - state.dwell_start).total_seconds() * 1000)
                if dwell_ms > 0 and dwell_ms % 30000 < 1000:
                    emitter.emit(
                        store_id=store_id,
                        camera_id=camera_id,
                        visitor_id=state.visitor_id,
                        event_type="ZONE_DWELL",
                        frame_index=frames,
                        fps=fps,
                        zone_id=zone_id,
                        dwell_ms=dwell_ms,
                        is_staff=state.is_staff,
                        confidence=conf,
                        sku_zone=zone_id,
                        session_seq=state.session_seq,
                    )
                    events += 1

            if zone_id == "BILLING":
                queue_depth = max(queue_depth, len([tid for tid in active_ids if manager.states.get(tid, None) and manager.states[tid].last_zone == "BILLING"]))
                if queue_depth > 0:
                    emitter.emit(
                        store_id=store_id,
                        camera_id=camera_id,
                        visitor_id=state.visitor_id,
                        event_type="BILLING_QUEUE_JOIN",
                        frame_index=frames,
                        fps=fps,
                        zone_id="BILLING",
                        dwell_ms=0,
                        is_staff=state.is_staff,
                        confidence=conf,
                        queue_depth=queue_depth,
                        session_seq=state.session_seq,
                    )
                    events += 1

        stale_track_ids = [tid for tid, last in last_seen_frame.items() if frames - last > int(fps * 2)]
        for tid in stale_track_ids:
            manager.mark_exit(tid, clip_start_utc)
            last_seen_frame.pop(tid, None)
            prev_centers.pop(tid, None)

    cap.release()
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CCTV detection and emit event JSONL.")
    parser.add_argument("--dataset", type=str, default="./data", help="Dataset root containing clips and metadata.")
    parser.add_argument("--output", type=str, default="./events/events.jsonl", help="Output JSONL path.")
    parser.add_argument("--model", type=str, default="yolov8n.pt", help="YOLO model weight.")
    parser.add_argument("--store", type=str, default=None, help="Optional single store to process.")
    args = parser.parse_args()

    dataset = Path(args.dataset)
    layout = load_layout(dataset / "store_layout.json")
    output_path = Path(args.output)
    if output_path.exists():
        output_path.unlink()

    model = YOLO(args.model)
    total_events = 0
    for store in layout.get("stores", []):
        store_id = store["store_id"]
        if args.store and args.store != store_id:
            continue
        for cam in store.get("cameras", []):
            video_file = dataset / cam["video_file"]
            if not video_file.exists():
                continue
            clip_start_utc = datetime.fromisoformat(cam["clip_start_utc"].replace("Z", "+00:00"))
            produced = process_clip(
                model=model,
                video_path=video_file,
                store_id=store_id,
                camera_id=cam["camera_id"],
                camera_cfg=cam,
                output_path=output_path,
                clip_start_utc=clip_start_utc,
            )
            total_events += produced
            print(f"Processed {video_file.name}: {produced} events")
    print(f"Done. Total events: {total_events}. Output: {output_path}")


if __name__ == "__main__":
    main()
