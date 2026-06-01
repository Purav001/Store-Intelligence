from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


def _center(box: tuple[float, float, float, float]) -> tuple[float, float]:
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


@dataclass
class TrackState:
    track_id: int
    visitor_id: str
    first_seen: datetime
    last_seen: datetime
    last_box: tuple[float, float, float, float]
    last_zone: str | None = None
    is_staff: bool = False
    session_seq: int = 0
    dwell_start: datetime | None = None
    exited_at: datetime | None = None


@dataclass
class SessionManager:
    store_id: str
    reentry_window_seconds: int = 180
    states: dict[int, TrackState] = field(default_factory=dict)
    exited_recently: list[TrackState] = field(default_factory=list)
    visitor_counter: int = 0

    def _new_visitor_id(self) -> str:
        self.visitor_counter += 1
        return f"VIS_{self.store_id[-3:]}_{self.visitor_counter:06d}"

    def classify_staff(self, zone_id: str | None, box: tuple[float, float, float, float], frame_h: int) -> bool:
        # Baseline heuristic: persistent presence in billing + lower-third movement pattern.
        _, y1, _, y2 = box
        center_y = (y1 + y2) / 2.0
        return zone_id == "BILLING" and center_y > frame_h * 0.6 and (y2 - y1) > frame_h * 0.22

    def match_reentry(
        self, now: datetime, box: tuple[float, float, float, float], threshold: float = 85.0
    ) -> TrackState | None:
        c = _center(box)
        for previous in list(self.exited_recently):
            if not previous.exited_at:
                continue
            if (now - previous.exited_at).total_seconds() > self.reentry_window_seconds:
                continue
            if _dist(c, _center(previous.last_box)) <= threshold:
                self.exited_recently.remove(previous)
                previous.exited_at = None
                return previous
        return None

    def upsert_track(
        self,
        track_id: int,
        now: datetime,
        box: tuple[float, float, float, float],
        zone_id: str | None,
        frame_h: int,
    ) -> tuple[TrackState, bool]:
        state = self.states.get(track_id)
        is_new = False
        if not state:
            reentry = self.match_reentry(now, box)
            if reentry:
                state = TrackState(
                    track_id=track_id,
                    visitor_id=reentry.visitor_id,
                    first_seen=now,
                    last_seen=now,
                    last_box=box,
                    last_zone=zone_id,
                    is_staff=reentry.is_staff,
                    session_seq=reentry.session_seq + 1,
                    dwell_start=now,
                )
            else:
                state = TrackState(
                    track_id=track_id,
                    visitor_id=self._new_visitor_id(),
                    first_seen=now,
                    last_seen=now,
                    last_box=box,
                    last_zone=zone_id,
                    is_staff=self.classify_staff(zone_id, box, frame_h),
                    session_seq=1,
                    dwell_start=now,
                )
            self.states[track_id] = state
            is_new = True
        else:
            state.last_seen = now
            state.last_box = box
            state.is_staff = state.is_staff or self.classify_staff(zone_id, box, frame_h)
        return state, is_new

    def mark_exit(self, track_id: int, now: datetime) -> TrackState | None:
        state = self.states.pop(track_id, None)
        if not state:
            return None
        state.exited_at = now
        self.exited_recently.append(state)
        self.exited_recently = [s for s in self.exited_recently if s.exited_at and (now - s.exited_at) < timedelta(minutes=10)]
        return state

