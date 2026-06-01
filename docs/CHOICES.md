# Store Intelligence — CHOICES.md

## Decision 1: Detection Model Choice
### Options Considered
1. YOLOv8 (Ultralytics) + ByteTrack
2. RT-DETR + DeepSORT
3. MediaPipe-person + custom tracker

### What AI Suggested
AI suggested RT-DETR for stronger detection on crowded scenes and partial occlusions, with DeepSORT for identity persistence. It also suggested trying a heavier model first and distilling later.

### What I Chose and Why
I chose **YOLOv8 + ByteTrack** as the primary baseline. Main reasons:
- Best operational fit for a 48-hour build with high confidence in setup success on a clean machine.
- Mature APIs in Ultralytics for detection and tracking in one flow (`model.track`), reducing integration risk.
- Strong enough person detection quality for challenge footage while preserving enough speed for simulated real-time replay.

Trade-off: RT-DETR may improve difficult occlusion frames, but reproducibility and system-completeness (pipeline + API + docs + tests) matters more for this challenge’s acceptance gate and scoring balance. I documented this as an explicit trade-off rather than pretending a perfect detector.

## Decision 2: Event Schema Design Rationale
### Options Considered
1. Minimal schema (event type + timestamp + visitor only) and derive everything downstream
2. Rich schema with confidence, zone, dwell, metadata, and staff flag
3. Denormalized session summary events only

### What AI Suggested
AI initially suggested a smaller schema to reduce ingestion complexity and DB storage, then compute zone/billing behavior in API post-processing.

### What I Chose and Why
I chose the **rich schema** exactly aligned with the challenge specification. Reasons:
- Scoring harness likely validates field-level semantics (confidence, queue depth, dwell, zone).
- Retaining uncertainty (`confidence`) and operational context (`is_staff`, `metadata.queue_depth`, `session_seq`) is essential for explainability and anomaly logic.
- Rich event storage makes reprocessing and backfills easier without rerunning CV models.

I rejected summary-only events because they hide transitions (`ZONE_ENTER/EXIT`) required for funnel and heatmap quality. I also rejected overloading metadata for required top-level fields since explicit columns improve validation and query clarity.

## Decision 3: API Architecture Choice
### Options Considered
1. FastAPI + SQLAlchemy + SQLite (single service)
2. FastAPI + Postgres + Redis + worker queue (multi-service)
3. Node.js + Express + Prisma

### What AI Suggested
AI recommended a multi-service architecture with Redis caching and asynchronous workers for future scalability.

### What I Chose and Why
I selected **FastAPI + SQLAlchemy + SQLite** for this submission. Reasons:
- Acceptance gate prioritizes deterministic startup via `docker compose up` and no manual steps.
- SQLite file DB keeps local setup friction extremely low and is sufficient for challenge-sized workloads.
- SQLAlchemy 2.0 keeps persistence layer portable; migration to Postgres is mostly config + migrations.
- FastAPI + Pydantic v2 gives strong schema validation, clean OpenAPI, and easy testing.

I still implemented production-aware behavior within this lean setup: idempotent ingest, structured logging with trace IDs, partial success semantics, and graceful 503 for DB failures. This keeps the submission practical today while showing a credible evolution path for 40-store real-time deployment.

## Notes on Staff Detection and VLM Upgrade Path
The baseline uses a deterministic heuristic for staff classification (trajectory + billing-area persistence). AI suggested adding a VLM prompt-based classifier from cropped tracks. I intentionally left that as a stubbed upgrade path because challenge footage anonymization and time budget make robust VLM calibration uncertain. If false staff flags become a major issue, that is the first subsystem I would replace with a trained classifier.

