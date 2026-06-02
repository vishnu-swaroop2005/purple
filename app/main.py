"""
app/main.py
───────────
FastAPI application — all HTTP endpoints + frontend dashboard.

Endpoints:
    GET  /                                → Dashboard UI (HTML)
    GET  /stream/{camera_id}              → MJPEG video stream with detection overlay
    GET  /health                          → service alive + feed lag per store
    POST /events/ingest                   → idempotent batch event ingest (up to 500)
    GET  /events/recent                   → last N events for a store (for dashboard event feed)
    GET  /stores/{store_id}/metrics       → conversion rate, dwell, queue, revenue
    GET  /stores/{store_id}/funnel        → 4-stage funnel with drop-off %
    GET  /stores/{store_id}/heatmap       → zone visit counts, dwell, attention vs sales
    GET  /stores/{store_id}/anomalies     → queue spike, conversion drop, dead zone alerts

All store endpoints accept an optional ?date=YYYY-MM-DD query parameter.
  - Default: today UTC
  - Use footage date for historical runs (e.g. ?date=2026-04-10)
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .db import get_repo
from .health import get_health
from .ingestion import ingest_events
from .models import IngestRequest, IngestResponse
from .metrics import compute_metrics
from .funnel import compute_funnel
from .heatmap import compute_heatmap
from .anomalies import compute_anomalies
from .pos import POS_CSV_PATH

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("store_intelligence")

app = FastAPI(
    title="Store Intelligence API",
    description="Real-time retail analytics from CCTV footage.",
    version="1.0.0",
)

POS_CSV = os.getenv("POS_CSV_PATH", POS_CSV_PATH)

# Serve static files (dashboard HTML/CSS/JS)
_static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(_static_dir):
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")


# ── Middleware: structured request logging ─────────────────────────────────────

@app.middleware("http")
async def log_requests(request: Request, call_next):
    trace_id = str(uuid.uuid4())[:8]
    start = time.perf_counter()
    response = await call_next(request)
    latency_ms = round((time.perf_counter() - start) * 1000, 1)
    logger.info(
        '{"trace_id":"%s","endpoint":"%s","method":"%s","latency_ms":%s,"status_code":%s}',
        trace_id, request.url.path, request.method, latency_ms, response.status_code,
    )
    return response


# ── Dashboard UI ───────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard():
    """Serve the analytics dashboard."""
    html_path = os.path.join(_static_dir, "index.html")
    with open(html_path, encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


# ── MJPEG video stream ─────────────────────────────────────────────────────────

@app.get("/stream/{camera_id}", include_in_schema=False)
async def video_stream(camera_id: str, skip: int = 2):
    """
    MJPEG stream for a camera.

    Runs YOLOv8n detection on each frame, draws bounding boxes + zone overlays,
    and streams annotated JPEG frames to the browser.

    Query params:
      skip: process every (skip+1)th frame. Default 2 = every 3rd frame (~10fps from 30fps).

    Use in HTML: <img src="/stream/CAM_01">
    """
    from .stream import generate_stream
    return StreamingResponse(
        generate_stream(camera_id, skip=skip),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


# ── Recent events (for dashboard event feed) ───────────────────────────────────

@app.get("/events/recent")
def recent_events(store_id: str, date: Optional[str] = None, limit: int = 40):
    """
    Return the most recent N events for a store on a given date.
    Used by the dashboard event-feed panel (polls every 5 seconds).
    """
    events = _day_events(store_id, date)
    # Return newest-first
    events_sorted = sorted(events, key=lambda e: e.get("ts", ""), reverse=True)
    return events_sorted[:limit]


# ── Helper: load events for a given date ──────────────────────────────────────

def _day_events(store_id: str, date: Optional[str] = None) -> list[dict]:
    repo = get_repo()
    if date:
        try:
            day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day.replace(hour=23, minute=59, second=59)
    return repo.events_for(store_id, start=day, end=day_end)


# ── API endpoints ──────────────────────────────────────────────────────────────

@app.get("/health", summary="Service health and feed lag per store")
def health():
    return get_health()


@app.post("/events/ingest", response_model=IngestResponse)
async def ingest(request: Request):
    """Idempotent batch event ingest. Returns 207 if any events rejected."""
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}")

    if isinstance(body, dict):
        raw_events = body.get("events", [])
    elif isinstance(body, list):
        raw_events = body
    else:
        raise HTTPException(status_code=400, detail="Body must be JSON object or array")

    if len(raw_events) > 500:
        raise HTTPException(status_code=400, detail="Batch exceeds 500 events")

    result = ingest_events(raw_events, repo=get_repo())
    return JSONResponse(content=result.model_dump(), status_code=207 if result.rejected else 200)


@app.get("/stores/{store_id}/metrics")
def metrics(store_id: str, date: Optional[str] = None):
    events = _day_events(store_id, date)
    result = compute_metrics(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get("/stores/{store_id}/funnel")
def funnel(store_id: str, date: Optional[str] = None):
    events = _day_events(store_id, date)
    result = compute_funnel(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get("/stores/{store_id}/heatmap")
def heatmap(store_id: str, date: Optional[str] = None):
    events = _day_events(store_id, date)
    result = compute_heatmap(events, POS_CSV)
    result["store_id"] = store_id
    result["date"] = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result["as_of"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get("/stores/{store_id}/anomalies")
def anomalies(store_id: str, date: Optional[str] = None):
    events = _day_events(store_id, date)
    items = compute_anomalies(events, POS_CSV)
    return {
        "store_id": store_id,
        "anomalies": items,
        "count": len(items),
        "date": date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "as_of": datetime.now(timezone.utc).isoformat(),
    }
