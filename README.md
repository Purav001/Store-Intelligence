# Store Intelligence

End-to-end retail analytics pipeline: raw CCTV clips in, structured events out, live metrics via REST API and dashboard.

## Tech Stack
- Detection: Python 3.11, Ultralytics YOLOv8 + ByteTrack, OpenCV
- API: FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite
- Logging: structlog (JSON logs with trace_id)
- Tests: pytest + pytest-cov
- Dashboard: FastAPI-served HTML + vanilla JS polling

## Quick Start (<= 5 Commands)
1. `git clone <your-repo-url> && cd store-intelligence`
2. `mkdir -p data events`
3. `docker compose up --build`
4. Open API docs: [http://localhost:8000/docs](http://localhost:8000/docs)
5. Open dashboard: [http://localhost:8000/dashboard](http://localhost:8000/dashboard)

## Dataset Placement
Put challenge files under `./data`:
- `store_layout.json`
- `pos_transactions.csv`
- CCTV video clips (as referenced in `store_layout.json`)
- optional: `sample_events.jsonl`, `assertions.py`

## Run Detection Pipeline
Install locally (if running outside Docker):

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Generate events:

```bash
python -m pipeline.detect --dataset ./data --output ./events/events.jsonl
```

Replay events into API:

```bash
python -m pipeline.replay --events ./events/events.jsonl --api http://localhost:8000/events/ingest
```

Simulated real-time replay (for live dashboard):

```bash
python -m pipeline.replay --events ./events/events.jsonl --api http://localhost:8000/events/ingest --realtime
```

Or one command:

```bash
bash pipeline/run.sh ./data ./events/events.jsonl http://localhost:8000/events/ingest
```

## Endpoints
- `POST /events/ingest`
  - Up to 500 events per request
  - Per-event validation (partial success)
  - Idempotent by `event_id`
- `GET /stores/{id}/metrics`
  - Unique visitors, conversion rate, zone dwell, queue depth, abandonment rate
- `GET /stores/{id}/funnel`
  - Entry -> Zone Visit -> Billing Queue -> Purchase with drop-off %
- `GET /stores/{id}/heatmap`
  - Zone visits + average dwell normalized 0-100, includes `data_confidence`
- `GET /stores/{id}/anomalies`
  - Queue spike, conversion drop, dead zone anomalies
- `GET /health`
  - Last event timestamp per store and `STALE_FEED` warning on >10m lag

## Notes on Edge Cases
The pipeline and API explicitly account for:
- Group entries (per-track events)
- Staff exclusion (`is_staff=true`)
- Re-entry handling (`REENTRY`)
- Partial occlusion (retain low confidence)
- Billing queue depth and queue-related events
- Empty traffic windows (zero-safe metrics)
- Camera overlap (session/funnel dedup by `visitor_id`)

## Testing
```bash
pytest
```

Coverage is configured in `pytest.ini` and targets both `app/` and `pipeline/`.

## Submission Artifacts
- Architecture narrative: `docs/DESIGN.md`
- Decision rationale: `docs/CHOICES.md`
- Prompt + change blocks in each test file header

