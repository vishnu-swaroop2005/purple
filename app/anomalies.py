"""
app/anomalies.py
────────────────
Automatic anomaly detection — surfaces problems that need human attention.

Three anomaly types:

1. BILLING_QUEUE_SPIKE
   Trigger: 6+ people in billing queue in last 5 min of footage
   Severity: WARN (6-7 people) | CRITICAL (8+ people)
   Action:   "Open second counter"

2. CONVERSION_DROP
   Trigger: today's rate < 50% of 7-day average AND at least 20 visitors
   Severity: WARN
   Action:   "Investigate staffing and stock"
   Note:     7-day average is currently a hardcoded placeholder (20%).
             Replace SEVEN_DAY_AVG_PLACEHOLDER with a real DB query once
             enough historical data has been collected.

3. DEAD_ZONE
   Trigger: a configured zone had zero customer visits in the last 60 minutes
            of the footage stream
   Severity: INFO
   Action:   "Check camera coverage or consider re-merchandising"

All three check for zero events at the top → return [] immediately.
No anomaly function ever raises an exception.

Time anchoring:
  All "last N minutes" windows are anchored to the LATEST EVENT TIMESTAMP,
  not datetime.now(). This is critical for historical footage — anchoring to
  datetime.now() would make ALL zones appear "dead" for old recordings.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .sessions import build_sessions, _ts
from .metrics import compute_metrics
from .pos import load_and_process_pos, POS_CSV_PATH

# ── Thresholds ────────────────────────────────────────────────────────────────

# Queue depth at which we alert
QUEUE_WARN_THRESHOLD = 6
QUEUE_CRITICAL_THRESHOLD = 8

# Minimum visitors before we fire a CONVERSION_DROP (avoid noise on low-traffic days)
CONVERSION_DROP_MIN_VISITORS = 20

# Placeholder 7-day average conversion rate (20%)
# TODO: replace with a real historical query once the system has 7+ days of data
SEVEN_DAY_AVG_PLACEHOLDER = 0.20

# How far back to look for zone activity (in minutes of footage time)
DEAD_ZONE_WINDOW_MIN = 60


def compute_anomalies(events: list[dict], pos_csv: str = POS_CSV_PATH) -> list[dict]:
    """
    Run all anomaly checks and return a list of anomaly dicts.

    Args:
        events:  All events for one store, one day.
        pos_csv: Path to POS CSV for conversion rate calculation.

    Returns:
        List of anomaly dicts:
        [
            {
                "type":             str,    # "BILLING_QUEUE_SPIKE" | "CONVERSION_DROP" | "DEAD_ZONE"
                "severity":         str,    # "CRITICAL" | "WARN" | "INFO"
                "value":            any,    # the triggering value (depth, rate, zone_id)
                "suggested_action": str,    # plain-English recommendation
            },
            ...
        ]
        Returns [] (empty list) if no anomalies or no events.
    """
    # No events → no anomalies possible, and no risk of crashes
    if not events:
        return []

    anomalies: list[dict] = []

    # ── Check 1: Billing Queue Spike ──────────────────────────────────────
    current_depth = _current_queue_depth(events)
    if current_depth >= QUEUE_WARN_THRESHOLD:
        severity = "CRITICAL" if current_depth >= QUEUE_CRITICAL_THRESHOLD else "WARN"
        anomalies.append({
            "type": "BILLING_QUEUE_SPIKE",
            "severity": severity,
            "value": current_depth,
            "suggested_action": (
                f"Open second counter - {current_depth} in queue, abandonment risk high"
            ),
        })

    # ── Check 2: Conversion Drop ──────────────────────────────────────────
    metrics = compute_metrics(events, pos_csv)
    unique_visitors = metrics.get("unique_visitors", 0)

    # Only fire if we have enough visitors to trust the rate
    if unique_visitors >= CONVERSION_DROP_MIN_VISITORS:
        today_rate = metrics.get("conversion_rate", 0.0)
        # Fire if today's rate is less than HALF the 7-day average
        if today_rate < 0.5 * SEVEN_DAY_AVG_PLACEHOLDER:
            today_pct = round(today_rate * 100, 1)
            avg_pct = round(SEVEN_DAY_AVG_PLACEHOLDER * 100, 1)
            anomalies.append({
                "type": "CONVERSION_DROP",
                "severity": "WARN",
                "value": today_rate,
                "suggested_action": (
                    f"Investigate: conversion {today_pct}% vs 7d avg {avg_pct}% "
                    f"- check staffing and stock"
                ),
            })

    # ── Check 3: Dead Zones ───────────────────────────────────────────────
    dead_zones = _dead_zones(events)
    for zone in dead_zones:
        anomalies.append({
            "type": "DEAD_ZONE",
            "severity": "INFO",
            "value": zone,
            "suggested_action": (
                f"Zone {zone} has zero visits - check camera coverage "
                f"or consider re-merchandising"
            ),
        })

    return anomalies


def _current_queue_depth(events: list[dict]) -> int:
    """
    Count how many non-staff visitors are currently at the billing counter.

    Uses the last 5 minutes of the event stream (anchored to latest event ts).
    Logic: track who joined the queue, remove those who exited or abandoned.
    """
    if not events:
        return 0

    # Anchor to latest event — correct for both live and historical data
    latest_ts = max(_ts(e) for e in events)
    cutoff = latest_ts - timedelta(minutes=5)

    in_queue: set[str] = set()
    for e in sorted(events, key=lambda e: _ts(e)):
        if e.get("is_staff"):
            continue
        t = _ts(e)
        if t < cutoff:
            continue  # outside the 5-minute window
        etype = e["event_type"]
        vid = e["visitor_id"]
        if etype == "BILLING_QUEUE_JOIN":
            in_queue.add(vid)
        elif etype in ("EXIT", "BILLING_QUEUE_ABANDON"):
            in_queue.discard(vid)

    return len(in_queue)


def _dead_zones(events: list[dict]) -> list[str]:
    """
    Return zone_ids that had zero customer visits in the last DEAD_ZONE_WINDOW_MIN
    minutes of the event stream.

    Only zones listed in config/store_ST1008.yaml are checked.
    Returns [] if config file is missing or unreadable.

    Important: only flags dead zones if the store was actually open (i.e. there
    are events — if there are zero events, the store might just be closed).
    """
    if not events:
        return []

    # Anchor to latest event in stream (not datetime.now)
    latest_ts = max(_ts(e) for e in events)
    cutoff = latest_ts - timedelta(minutes=DEAD_ZONE_WINDOW_MIN)

    # Load all configured zone names from the store config
    try:
        import yaml, os
        cfg_path = os.path.join(os.getenv("CONFIG_DIR", "config"), "store_ST1008.yaml")
        with open(cfg_path) as f:
            cfg = yaml.safe_load(f)
        all_zones = set(cfg.get("zones", {}).keys())
    except Exception:
        # Config file missing or malformed — can't determine dead zones
        return []

    if not all_zones:
        return []

    # Collect zones that had at least one non-staff visit in the window
    recently_visited: set[str] = set()
    for e in events:
        if e.get("is_staff"):
            continue
        t = _ts(e)
        if t >= cutoff and e.get("zone_id"):
            recently_visited.add(e["zone_id"])

    # Return zones with ZERO visits — sorted for deterministic output
    return sorted(all_zones - recently_visited)
