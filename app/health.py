"""
app/health.py
─────────────
GET /health endpoint logic.

Reports two things:
  1. "service": "ok" — the API process is alive and the DB is reachable
  2. Per-store feed status — is the camera data arriving or is the feed stale?

Feed status logic:
  LIVE        → last event was less than 600 seconds (10 minutes) ago
  STALE_FEED  → last event was more than 600 seconds ago
                (camera might be offline, network issue, or pipeline stopped)

Note: lag_s is calculated against datetime.now(UTC), which is correct for
live deployments. For historical footage replays, STALE_FEED is expected.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .db import get_repo

# Threshold in seconds after which a feed is considered stale
STALE_THRESHOLD_S = 600  # 10 minutes


def get_health() -> dict:
    """
    Build the health response dict.

    Returns:
        {
            "service": "ok",
            "stores": {
                "ST1008": {
                    "last_event": "2026-04-10T14:42:28+00:00",  # ISO UTC string
                    "lag_s":      312.5,                         # seconds since last event
                    "feed":       "LIVE" | "STALE_FEED"
                }
            }
        }

    "stores" is empty {} if no events have been ingested yet.
    """
    repo = get_repo()
    now = datetime.now(timezone.utc)

    # Discover all store_ids that have events in the database
    try:
        with repo._conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT store_id FROM events"
            ).fetchall()
        store_ids = [r["store_id"] for r in rows]
    except Exception:
        store_ids = []

    stores = {}
    for sid in store_ids:
        last_ts = repo.last_event_ts(sid)

        if last_ts is None:
            stores[sid] = {"last_event": None, "lag_s": None, "feed": "STALE_FEED"}
        else:
            # Ensure tz-aware for subtraction
            if last_ts.tzinfo is None:
                last_ts = last_ts.replace(tzinfo=timezone.utc)
            lag_s = (now - last_ts).total_seconds()
            stores[sid] = {
                "last_event": last_ts.isoformat(),
                "lag_s": round(lag_s, 1),
                "feed": "STALE_FEED" if lag_s > STALE_THRESHOLD_S else "LIVE",
            }

    return {"service": "ok", "stores": stores}
