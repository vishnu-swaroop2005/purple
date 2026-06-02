"""
app/main.py
───────────
FastAPI application — all HTTP endpoints live here.

Endpoints:
    GET  /health                          → service alive + feed lag per store
    POST /events/ingest                   → idempotent batch event ingest (up to 500)
    GET  /stores/{store_id}/metrics       → conversion rate, dwell, queue, revenue
    GET  /stores/{store_id}/funnel        → 4-stage funnel with drop-off %
    GET  /stores/{store_id}/heatmap       → zone visit counts, dwell, attention vs sales
    GET  /stores/{store_id}/anomalies     → queue spike, conversion drop, dead zone alerts

All store endpoints accept an optional `?date=YYYY-MM-DD` query parameter.
  - Default: today UTC
  - Use the footage date for historical runs (e.g. ?date=2026-04-10)

HTTP status conventions:
  200  → success
  207  → partial success (some events in batch were rejected)
  400  → malformed request body (not for bad event data — that gets 207)
  422  → never returned for event data (handled as 207)
  5xx  → only for genuine server errors (DB down, OOM, etc.)

All requests are logged as structured JSON:
    {"trace_id":"abc12345","endpoint":"/stores/ST1008/metrics","method":"GET",
     "latency_ms":12.3,"status_code":200}
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .db import get_repo
from .health import get_health
from .ingestion import ingest_events
from .models import IngestRequest, IngestResponse
from .metrics import compute_metrics
from .funnel import compute_funnel
from .heatmap import compute_heatmap
from .anomalies import compute_anomalies
from .pos import POS_CSV_PATH

# ── Logging setup ──────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("store_intelligence")

# ── App init ───────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Store Intelligence API",
    description=(
        "Real-time retail analytics from CCTV footage. "
        "North-star metric: conversion_rate = buyers / unique_non_staff_visitors"
    ),
    version="1.0.0",
)

# POS CSV path — read from environment, fall back to local path
POS_CSV = os.getenv("POS_CSV_PATH", POS_CSV_PATH)


# ── Request logging middleware ─────────────────────────────────────────────────

@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log every request as a structured JSON line."""
    trace_id = str(uuid.uuid4())[:8]
    start = time.perf_counter()
    response = await call_next(request)
    latency_ms = round((time.perf_counter() - start) * 1000, 1)
    logger.info(
        '{"trace_id":"%s","endpoint":"%s","method":"%s","latency_ms":%s,"status_code":%s}',
        trace_id, request.url.path, request.method, latency_ms, response.status_code,
    )
    return response


# ── Helper: load events for a given date ──────────────────────────────────────

def _day_events(store_id: str, date: Optional[str] = None) -> list[dict]:
    """
    Load all events for a store on a specific UTC date.

    Args:
        store_id: e.g. "ST1008"
        date:     "YYYY-MM-DD" string (UTC). Defaults to today UTC.

    Returns:
        List of event dicts from 00:00:00 to 23:59:59 UTC on that day.
    """
    repo = get_repo()
    if date:
        try:
            day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            # Bad date format → fall back to today
            day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    day_end = day.replace(hour=23, minute=59, second=59)
    return repo.events_for(store_id, start=day, end=day_end)


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.get("/health", summary="Service health and feed lag per store")
def health():
    """
    Check if the API is alive and whether camera feeds are current.

    Returns feed="LIVE" if last event was < 10 minutes ago, else "STALE_FEED".
    """
    return get_health()


@app.post(
    "/events/ingest",
    response_model=IngestResponse,
    summary="Ingest a batch of camera events (idempotent)",
)
async def ingest(request: Request):
    """
    Accept up to 500 events in one request. Idempotent by event_id.

    Body format: {"events": [...]} OR a bare JSON array [...].

    Returns:
      - HTTP 200 + {ingested, duplicates, rejected:[]} if all events accepted
      - HTTP 207 + {ingested, duplicates, rejected:[...]} if some were rejected
      - HTTP 400 if the entire body is not valid JSON

    Never returns 5xx for bad event data — bad events go into the rejected list.
    """
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {exc}")

    # Accept both {"events": [...]} envelope and bare array [...]
    if isinstance(body, dict):
        raw_events = body.get("events", [])
    elif isinstance(body, list):
        raw_events = body
    else:
        raise HTTPException(status_code=400, detail="Body must be a JSON object or array")

    if len(raw_events) > 500:
        raise HTTPException(status_code=400, detail="Batch size exceeds 500 events")

    result = ingest_events(raw_events, repo=get_repo())

    # 207 Multi-Status if any events were rejected
    status_code = 207 if result.rejected else 200
    return JSONResponse(content=result.model_dump(), status_code=status_code)


@app.get(
    "/stores/{store_id}/metrics",
    summary="Main store dashboard metrics",
)
def metrics(store_id: str, date: Optional[str] = None):
    """
    Core conversion metrics for a store on a given day.

    Query params:
      - date: YYYY-MM-DD (UTC). Defaults to today. Use footage date for historical runs.

    Key fields in response:
      - unique_visitors:    non-staff sessions
      - conversion_rate:    buyers / unique_visitors
      - status:             "OK" | "NO_TRAFFIC"
      - data_confidence:    "OK" (20+ visitors) | "LOW" (fewer than 20)
    """
    events = _day_events(store_id, date)
    result = compute_metrics(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get(
    "/stores/{store_id}/funnel",
    summary="4-stage conversion funnel",
)
def funnel(store_id: str, date: Optional[str] = None):
    """
    Entry → Zone Visit → Billing → Purchase funnel with drop-off percentages.

    REENTRY events are deduplicated — same visitor_id counts as 1 entry.
    """
    events = _day_events(store_id, date)
    result = compute_funnel(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get(
    "/stores/{store_id}/heatmap",
    summary="Zone visit and dwell heatmap",
)
def heatmap(store_id: str, date: Optional[str] = None):
    """
    Per-zone breakdown: visit count, average dwell, normalised popularity score.

    Also includes attention_vs_sales gap analysis (dwell share vs revenue share).
    """
    events = _day_events(store_id, date)
    result = compute_heatmap(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get(
    "/stores/{store_id}/anomalies",
    summary="Automatic anomaly alerts",
)
def anomalies(store_id: str, date: Optional[str] = None):
    """
    Surface actionable alerts:
      - BILLING_QUEUE_SPIKE  (WARN ≥6, CRITICAL ≥8)
      - CONVERSION_DROP      (WARN if rate < 50% of 7d avg and 20+ visitors)
      - DEAD_ZONE            (INFO if zone had zero visits in last 60 min of footage)
    """
    events = _day_events(store_id, date)
    items = compute_anomalies(events, POS_CSV)
    return {
        "store_id": store_id,
        "anomalies": items,
        "count": len(items),
        "date": date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "as_of": datetime.now(timezone.utc).isoformat(),
    }
