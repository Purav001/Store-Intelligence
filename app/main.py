from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.anomalies import get_anomalies
from app.db import get_db, init_db, load_pos_transactions
from app.health import get_health
from app.ingestion import ingest_events
from app.logging_config import configure_logging, request_logging_middleware
from app.metrics import get_funnel, get_heatmap, get_store_metrics
from app.models import EventIn, IngestError, IngestResponse

app = FastAPI(title="Store Intelligence API", version="1.0.0")
configure_logging()
app.middleware("http")(request_logging_middleware)


@app.on_event("startup")
def startup() -> None:
    Path("./data").mkdir(parents=True, exist_ok=True)
    init_db()
    load_pos_transactions()


@app.exception_handler(SQLAlchemyError)
async def db_error_handler(request: Request, exc: SQLAlchemyError):
    return JSONResponse(
        status_code=503,
        content={
            "error": "DATABASE_UNAVAILABLE",
            "message": "Database temporarily unavailable. Retry shortly.",
            "trace_id": request.headers.get("x-trace-id"),
        },
    )


@app.get("/", response_class=HTMLResponse)
def root() -> str:
    return "<h2>Store Intelligence API</h2><p>Open <a href='/dashboard'>/dashboard</a> for live metrics.</p>"


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> str:
    return """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Store Intelligence Dashboard</title>
  <style>
    body { font-family: 'Trebuchet MS', sans-serif; margin: 24px; background: linear-gradient(120deg,#f6fbff,#eef8f0); }
    .card { padding: 16px; border: 1px solid #c8d8cf; border-radius: 10px; background: white; max-width: 620px; }
    .v { font-size: 24px; margin: 6px 0; }
  </style>
</head>
<body>
  <h1>Live Store Metrics</h1>
  <div class="card">
    <div id="store">Store: STORE_BLR_002</div>
    <div class="v" id="visitors">Visitors: --</div>
    <div class="v" id="conversion">Conversion: --</div>
    <div class="v" id="queue">Queue Depth: --</div>
    <div id="updated">Updated: --</div>
  </div>
  <script>
    async function tick() {
      const r = await fetch('/stores/STORE_BLR_002/metrics');
      const d = await r.json();
      document.getElementById('visitors').innerText = `Visitors: ${d.unique_visitors}`;
      document.getElementById('conversion').innerText = `Conversion: ${(d.conversion_rate*100).toFixed(2)}%`;
      document.getElementById('queue').innerText = `Queue Depth: ${d.queue_depth}`;
      document.getElementById('updated').innerText = `Updated: ${new Date().toLocaleTimeString()}`;
    }
    setInterval(tick, 2000);
    tick();
  </script>
</body>
</html>
"""


@app.post("/events/ingest", response_model=IngestResponse)
def ingest(payload: dict[str, Any], request: Request, db: Session = Depends(get_db)) -> IngestResponse:
    raw_events = payload.get("events")
    if not isinstance(raw_events, list):
        raise HTTPException(status_code=422, detail="Payload must include events list")
    if len(raw_events) == 0 or len(raw_events) > 500:
        raise HTTPException(status_code=422, detail="events length must be between 1 and 500")

    valid_events: list[EventIn] = []
    errors: list[IngestError] = []
    for idx, item in enumerate(raw_events):
        try:
            valid_events.append(EventIn.model_validate(item))
        except ValidationError as exc:
            event_id = item.get("event_id") if isinstance(item, dict) else None
            errors.append(IngestError(index=idx, event_id=event_id, error=exc.errors()[0]["msg"]))
    request.state.event_count = len(valid_events)
    stats = ingest_events(db, valid_events) if valid_events else None
    return IngestResponse(
        accepted=stats.accepted if stats else 0,
        duplicates=stats.duplicates if stats else 0,
        invalid=len(errors),
        errors=errors,
    )


@app.get("/stores/{id}/metrics")
def metrics(id: str, db: Session = Depends(get_db)):
    return get_store_metrics(db, id)


@app.get("/stores/{id}/funnel")
def funnel(id: str, db: Session = Depends(get_db)):
    return get_funnel(db, id)


@app.get("/stores/{id}/heatmap")
def heatmap(id: str, db: Session = Depends(get_db)):
    return get_heatmap(db, id)


@app.get("/stores/{id}/anomalies")
def anomalies(id: str, db: Session = Depends(get_db)):
    return get_anomalies(db, id)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    return get_health(db)

