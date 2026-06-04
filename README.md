# Store Intelligence

**The offline conversion funnel, observable in real time.** Buyers ÷ unique non-staff visitors — the same statistical precision Purplle uses online, now on the physical floor.

---

## 5 Commands From Clone To Working API

```bash
git clone <repo-url> store-intelligence
cd store-intelligence
docker compose up --build -d
sleep 10
curl http://localhost:8000/health
```

That's the whole acceptance gate. Zero manual steps.

To seed the API with real events for the included Brigade Bangalore demo data:

```bash
curl -X POST http://localhost:8000/events/ingest \
  -H "Content-Type: application/json" \
  -d @data/sample_events.jsonl
```

---

## Run the Detection Pipeline on a Video Clip

The repo ships with the 5 CCTV clips from the challenge under `data/cctv/CCTV Footage/`. Process all five and stream events to the live API:

```bash
python scripts/run_pipeline.py \
  --api http://127.0.0.1:8000 \
  --cameras CAM_01 CAM_02 CAM_03 CAM_04 CAM_05 \
  --skip-frames 8
```

Single clip:

```bash
python scripts/run_pipeline.py --cameras CAM_03 --skip-frames 5
```

Dry run (no API calls — useful for validating detection counts):

```bash
python scripts/run_pipeline.py --cameras CAM_05 --dry-run
```

The pipeline runs YOLOv8n + ByteTrack, applies all 20 detection edge cases (group entry, 3-second trap, glass reflection filtering, sticky staff, cross-camera dedup), and POSTs events to `/events/ingest` in 80-event batches.

---

## Live Dashboard

After the API is up:

```
http://localhost:8000/
http://localhost:8000/dashboard/
```

Both URLs serve the same Purplle-branded dashboard. The page hosts:
- **Live Operations view** — 4 metric cards, MJPEG camera stream with YOLO overlays, real-time alerts, zone performance with dwell-vs-sales gap
- **Store Report view** — date picker → Generate → snapshot + funnel + zone table + alerts; export CSV / JSON

The SSE endpoints powering the live updates:
- `GET /dashboard/stream/ST1008` — every 2s: `{conversion_rate, unique_visitors, buyers, current_queue_depth, revenue_inr, ts_utc}`
- `GET /api/live?store_id=ST1008&date=2026-04-10` — every 3s: full metrics + anomalies + heatmap + funnel

The MJPEG stream is at `GET /stream/{camera_id}` and renders annotated frames with bounding boxes, zone polygons, and the entry line.

---

## Tests & Coverage

```bash
pip install -r requirements.txt
python -m pytest tests/ -v
python -m pytest tests/ --cov=app --cov=pipeline --cov-report=term-missing
```

**Current state:** 144 tests passing, 69% overall statement coverage. Every business-logic module is at 78% or higher: `funnel.py` 100%, `models.py` 92%, `anomalies.py` 90%, `db.py` 86%, `ingestion.py` 85%, `pos.py` 81%, `heatmap.py` 81%, `metrics.py` 80%, `health.py` 79%, `sessions.py` 78%.

The two modules below 70% (`app/stream.py`, `app/main.py` HTTP routes) are integration code exercised by the live pipeline run, not by unit tests.

The Brigade Bangalore POS CSV is included so the EC-35 invoice-collapse assertion runs against real data:

```bash
python -m pytest tests/test_pos_edges.py::TestEC35MultiItemBasket -v
```

This explicitly asserts `len(baskets) == 24` from the 101 line items. If anyone ever regresses the loader, this test fails loudly.

---

## All Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET  | `/`                                | Purplle dashboard (Live Ops + Report views) |
| GET  | `/dashboard/`                      | Same dashboard, spec'd URL |
| GET  | `/dashboard/stream/{store_id}`     | SSE — conversion + queue every 2s |
| GET  | `/api/live`                        | SSE — full metrics + anomalies every 3s |
| GET  | `/stream/{camera_id}`              | MJPEG video with YOLO overlays |
| GET  | `/health`                          | Per-store LIVE / STALE_FEED |
| POST | `/events/ingest`                   | Idempotent batch ingest (max 500) |
| GET  | `/events/recent`                   | Last N events (event-feed panel) |
| GET  | `/stores/{store_id}/metrics`       | Conversion, dwell, queue, revenue |
| GET  | `/stores/{store_id}/funnel`        | 4-stage funnel with drop-off % |
| GET  | `/stores/{store_id}/heatmap`       | Zone dwell vs sales gap |
| GET  | `/stores/{store_id}/anomalies`     | Queue spike, conversion drop, dead zone |
| GET  | `/reports/export`                  | CSV / JSON report download |
| GET  | `/docs`                            | Swagger UI |

All store endpoints accept `?date=YYYY-MM-DD` to query historical data. Footage date is `2026-04-10`.

---

## Documentation

- [docs/DESIGN.md](docs/DESIGN.md) — Architecture, sessions-as-unit-of-truth, AI-assisted decisions, trade-offs
- [docs/CHOICES.md](docs/CHOICES.md) — 3 load-bearing decisions with options / AI suggestion / chosen / why
- [docs/DECISIONS.log](docs/DECISIONS.log) — 30+ line-per-decision audit log
- [GUIDE.md](GUIDE.md) — Beginner-friendly run-and-debug guide

---

## Key Design Rules

- Staff (`is_staff=true`) excluded from ALL customer metrics
- REENTRY never creates a second visitor in the denominator
- All timestamps UTC/ISO-8601; POS times converted from IST at load time
- Every division guarded — zero traffic returns `0.0`, never `NaN`
- Events ingested with low confidence still emitted, flagged as `LOW` band — never silently dropped
