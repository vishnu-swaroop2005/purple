# CLAUDE.md — Store Intelligence (Apex Retail hiring challenge)

## What we're building
A containerised Store Intelligence system: raw CCTV clips → detection/tracking → structured events
→ idempotent ingest API → real-time store analytics → live dashboard.
The ONE metric everything serves: **offline store conversion rate = buyers ÷ unique non-staff visitors**
Every trade-off is judged by: does this make that number more ACCURATE or more USEFUL?

## Acceptance gate — protect above all
- `docker compose up` starts the API with NO manual steps beyond `git clone`
- Python 3.11, FastAPI + Pydantic v2, SQLite default behind a Repo interface (Postgres-ready)
- Detection: ultralytics YOLOv8n + ByteTrack
- POST /events/ingest must be idempotent by event_id, support partial success, NEVER return 5xx for bad data

## Non-negotiable rules
- Exclude is_staff=true from ALL customer metrics
- Handle zero-traffic / all-staff clips: return 0.0 / status flags — never NaN, null, or exception. Guard every division.
- Session (per visitor_id) is the unit for funnel & conversion — NEVER count raw events
- REENTRY keeps same visitor_id, must NOT create a second visitor in the denominator
- POS: collapse line items → invoices (1 invoice = 1 conversion); filter returns and pure-GWP; treat POS times as IST → convert UTC; correlate by 5-min window + billing-zone presence
- Never suppress low-confidence detections — emit with confidence_band flag
- NEVER hardcode metric outputs. All numbers must derive from ingested events / POS

## Conventions
- All timestamps: UTC, ISO-8601 Z format. IST only for display
- Structured JSON logs per request: trace_id, store_id, endpoint, latency_ms, event_count, status_code
- Every test file starts with # PROMPT: / # CHANGES MADE: block
- Append one line to docs/DECISIONS.log for every non-trivial choice
- Config-driven per-store geometry in config/*.yaml (zones, entry line, glass masks, camera ownership, open hours)

## Definition of done per commit
It runs. It has a test. Division is guarded. It reads from real data. DECISIONS.log has a line for the key choice. Commit.
