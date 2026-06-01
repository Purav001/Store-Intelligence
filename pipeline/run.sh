#!/usr/bin/env bash
set -euo pipefail

DATASET_PATH="${1:-./data}"
OUTPUT_PATH="${2:-./events/events.jsonl}"
API_URL="${3:-http://localhost:8000/events/ingest}"

python -m pipeline.detect --dataset "${DATASET_PATH}" --output "${OUTPUT_PATH}"
python -m pipeline.replay --events "${OUTPUT_PATH}" --api "${API_URL}" --realtime

