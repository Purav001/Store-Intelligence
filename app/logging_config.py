from __future__ import annotations

import logging
import sys
import uuid
from time import perf_counter

import structlog
from fastapi import Request, Response


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stdout,
        format="%(message)s",
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.PrintLoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )


async def request_logging_middleware(request: Request, call_next):
    trace_id = request.headers.get("x-trace-id", str(uuid.uuid4()))
    start = perf_counter()
    response: Response = await call_next(request)
    latency_ms = int((perf_counter() - start) * 1000)
    path = request.url.path
    store_id = request.path_params.get("id", request.query_params.get("store_id", "N/A"))
    event_count = request.state.__dict__.get("event_count", 0)
    structlog.get_logger("api").info(
        "request_complete",
        trace_id=trace_id,
        store_id=store_id,
        endpoint=path,
        latency_ms=latency_ms,
        event_count=event_count,
        status_code=response.status_code,
        method=request.method,
    )
    response.headers["x-trace-id"] = trace_id
    return response

