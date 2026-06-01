from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import requests


def chunks(items: list[dict], size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay JSONL events into API ingest endpoint.")
    parser.add_argument("--events", type=str, required=True, help="Path to events JSONL file.")
    parser.add_argument("--api", type=str, default="http://localhost:8000/events/ingest")
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--realtime", action="store_true")
    args = parser.parse_args()

    path = Path(args.events)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda x: x["timestamp"])

    if args.realtime and rows:
        base_ts = datetime.fromisoformat(rows[0]["timestamp"].replace("Z", "+00:00"))
        wall_start = time.time()
        pushed = []
        for row in rows:
            ts = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            while (time.time() - wall_start) < (ts - base_ts).total_seconds():
                time.sleep(0.02)
            pushed.append(row)
            if len(pushed) >= args.batch_size:
                requests.post(args.api, json={"events": pushed}, timeout=30).raise_for_status()
                pushed = []
        if pushed:
            requests.post(args.api, json={"events": pushed}, timeout=30).raise_for_status()
        print(f"Replayed {len(rows)} events in simulated real time.")
        return

    total = 0
    for batch in chunks(rows, args.batch_size):
        requests.post(args.api, json={"events": batch}, timeout=30).raise_for_status()
        total += len(batch)
    print(f"Ingested {total} events.")


if __name__ == "__main__":
    main()

