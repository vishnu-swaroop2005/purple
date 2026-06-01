# Store Intelligence System

Real-time store analytics: CCTV → detection/tracking → events → conversion metrics.

**North-star metric:** `conversion_rate = buyers ÷ unique non-staff visitors`

## 5-Command Setup

```bash
git clone <repo-url> store-intelligence
cd store-intelligence
docker compose up --build -d
curl http://localhost:8000/health
curl -X POST http://localhost:8000/events/ingest \
  -H "Content-Type: application/json" \
  -d @data/sample_events.jsonl
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET  | `/health` | Service health + feed lag per store |
| POST | `/events/ingest` | Idempotent event ingest (up to 500/batch) |
| GET  | `/stores/{id}/metrics` | Conversion rate, dwell, queue depth |
| GET  | `/stores/{id}/funnel` | 4-stage entry→zone→billing→purchase funnel |
| GET  | `/stores/{id}/heatmap` | Per-zone visit count, dwell, attention vs sales gap |
| GET  | `/stores/{id}/anomalies` | Queue spike, conversion drop, dead zone alerts |

## Run Tests Locally

```bash
pip install -r requirements.txt
pytest tests/ -v --tb=short
```

## Detection Pipeline

```bash
# Process a video file
./pipeline/run.sh /path/to/cctv_clip.mp4 ST1008
```

## Key Design Rules

- Staff (`is_staff=true`) excluded from ALL customer metrics
- REENTRY never creates a second visitor in the denominator
- All timestamps UTC/ISO-8601; POS times converted from IST at load time
- Division always guarded — zero traffic returns `0.0`, never `NaN`
- Events ingested with `confidence < 0.4` still emitted — flagged as `LOW` confidence band
