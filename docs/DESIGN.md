# Design Document — Store Intelligence System

## The North Star

Every architectural decision in this system is evaluated against a single metric:
**offline store conversion rate = buyers ÷ unique non-staff visitors**.

This means correctness of the denominator (unique visitors, staff excluded, REENTRY not double-counted)
is more important than any throughput or latency optimisation. A system that returns a fast answer
to the wrong question is worse than useless — it misleads the retailer.

## Architecture Overview

```
CCTV clips
    │
    ▼
pipeline/run.sh ── detect.py (YOLOv8n) ── tracker.py (ByteTrack)
    │                   │
    │               zones.py  staff.py
    │                   │
    ▼               emit.py
POST /events/ingest ──► SQLiteRepo (events table)
    │
    ├── GET /stores/{id}/metrics   ─► build_sessions → filter staff → correlate POS
    ├── GET /stores/{id}/funnel    ─► 4-stage funnel, REENTRY deduplicated
    ├── GET /stores/{id}/heatmap   ─► zone dwell share vs revenue share
    ├── GET /stores/{id}/anomalies ─► queue spike, conversion drop, dead zone
    └── GET /health                ─► lag per store, LIVE/STALE_FEED
```

The session is the fundamental unit. Raw event counts never appear in any metric denominator.
A "visitor" is a session: one session per visitor_id regardless of how many REENTRY events occur.

## AI-Assisted Decisions

**1. Session boundary design.**
Initial instinct was to open a new session on each ENTRY event. AI analysis surfaced that REENTRY
would then create phantom visitors in the denominator, inflating unique_visitors and suppressing
conversion_rate. The corrected design: visitor_id is the key, one dict per visitor, REENTRY only
updates entry_ts if it is currently unset. This matches the "REENTRY keeps same visitor_id" rule.

**2. POS timestamp handling.**
The IST→UTC conversion was originally scattered across the metrics and POS modules. AI suggestion:
do the conversion exactly once, at the `load_and_process_pos` boundary, so everything downstream
is pure UTC. This eliminated a class of off-by-5h30m bugs in the correlation window.

**3. Division guard pattern.**
AI flagged three implicit division-by-zero paths in the first draft of metrics.py (conversion_rate,
abandonment_rate, revenue_per_visitor). Adopted the `x / y if y > 0 else 0.0` pattern consistently
across all modules rather than try/except, which is harder to audit at a glance.

## Key Trade-offs

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Storage | SQLite behind Repo interface | Direct SQLite calls | One-file swap to Postgres; tests use tmp_path |
| Tracker | ByteTrack via ultralytics | DeepSORT, StrongSORT | No extra weight files; ships inside ultralytics package |
| Staff filtering | Per-session sticky flag | Per-event filter at query time | Avoids staff contaminating zone dwell averages mid-session |
| POS correlation | Billing-match first, exit-time fallback | Pure time-window join | Reduces false positives in busy-hour correlation |
| HTTP 207 | Partial-success multi-status | 422 Unprocessable | Bad events are business-data errors; callers still get partial results |
