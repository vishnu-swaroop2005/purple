# 📦 Store Intelligence System — Complete Guide
### Everything you need to run, understand, and debug this project

---

## 📋 Table of Contents

1. [What Is This?](#1-what-is-this)
2. [How It Works — Big Picture](#2-how-it-works--big-picture)
3. [What's In Every Folder](#3-whats-in-every-folder)
4. [What Every File Does](#4-what-every-file-does)
5. [Setup & Running — Step by Step](#5-setup--running--step-by-step)
6. [Running the CCTV Pipeline](#6-running-the-cctv-pipeline)
7. [All API Endpoints](#7-all-api-endpoints)
8. [Understanding the Output](#8-understanding-the-output)
9. [How the Key Numbers Are Calculated](#9-how-the-key-numbers-are-calculated)
10. [Debugging Common Errors](#10-debugging-common-errors)
11. [Useful Links & References](#11-useful-links--references)

---

## 1. What Is This?

Imagine you own a beauty store. Hundreds of customers walk in every day. You want to know:

- **How many people walked in?**
- **How many actually bought something?**
- **Which product shelf do people spend the most time at?**
- **Is there a long queue at the billing counter?**

This system answers all of that — **automatically** — using your existing CCTV cameras.

Here's the journey of data through the system:

```
CCTV Camera footage
       ↓
  AI detects every person in the video (YOLOv8)
       ↓
  Each person gets a unique tracking ID (ByteTrack)
       ↓
  System figures out which zone they're in (Zone Detection)
       ↓
  Events are sent to an API (like "V001 entered LAKME zone at 8:12pm")
       ↓
  API stores everything in a database (SQLite)
       ↓
  You ask the API: "What's today's conversion rate?"
       ↓
  API reads the database and gives you a clean JSON answer
```

**The one number that matters most:**
```
Conversion Rate = Number of people who bought something
                  ÷ Number of unique (non-staff) visitors
```

---

## 2. How It Works — Big Picture

### The 5 Cameras and What They Watch

| Camera | File | What It Sees | Role |
|--------|------|--------------|------|
| CAM_01 | `CAM 1.mp4` | Product shelves — Good Vibes, The Face Shop, Minimalist | Product zone |
| CAM_02 | `CAM 2.mp4` | Main floor — Faces Canada, Lakme, Swiss Beauty | Product zone |
| CAM_03 | `CAM 3.mp4` | Glass entrance door | **Entry/Exit detection** |
| CAM_04 | `CAM 4.mp4` | Back stockroom | **Staff-only** (everyone here = staff) |
| CAM_05 | `CAM 5.mp4` | Billing counter with POS laptop | **Billing detection** |

### The Event Types

When something happens in the store, we create an **event**. These are all the types:

| Event Type | What It Means |
|---|---|
| `ENTRY` | A person walked into the store |
| `EXIT` | A person walked out |
| `REENTRY` | Same person came back in (counts as the SAME visitor, not a new one) |
| `ZONE_ENTER` | Person stepped into a product zone (e.g., walked into the Lakme section) |
| `ZONE_EXIT` | Person left a product zone |
| `ZONE_DWELL` | Person spent time in a zone (records how many milliseconds) |
| `BILLING_QUEUE_JOIN` | Person joined the billing counter queue |
| `BILLING_QUEUE_ABANDON` | Person left the queue without buying |

### The Session Concept (Very Important!)

A **session** = one person's entire visit to the store.

- If "Visitor V001" enters, browses, exits, then comes back in — that's **1 session**, not 2.
- If a staff member is detected — their session is **excluded** from all customer metrics.
- Sessions are the building block for every metric.

---

## 3. What's In Every Folder

```
store-intelligence/
│
├── 📄 CLAUDE.md              ← Rules and constraints for this project
├── 📄 GUIDE.md               ← THIS FILE — the complete guide
├── 📄 README.md              ← Quick-start (5 commands to get running)
├── 📄 Dockerfile             ← Instructions to build a Docker container
├── 📄 docker-compose.yml     ← Runs everything with one command
├── 📄 requirements.txt       ← All Python packages needed
│
├── 📁 app/                   ← The API server (FastAPI)
│   ├── main.py               ← All 6 API endpoints live here
│   ├── models.py             ← Defines what an "Event" looks like
│   ├── db.py                 ← Reads/writes to the SQLite database
│   ├── ingestion.py          ← Handles receiving and storing events
│   ├── sessions.py           ← Groups events into visitor sessions
│   ├── pos.py                ← Reads the POS (cashier) CSV file
│   ├── metrics.py            ← Calculates conversion rate, dwell, etc.
│   ├── funnel.py             ← Calculates the entry→zone→billing→purchase funnel
│   ├── heatmap.py            ← Calculates which zones are busiest
│   └── anomalies.py          ← Detects problems (long queues, dead zones, etc.)
│
├── 📁 pipeline/              ← The AI vision pipeline (processes video)
│   ├── detect.py             ← Runs YOLOv8n to find people in each frame
│   ├── tracker.py            ← Assigns a tracking ID to each person across frames
│   ├── zones.py              ← Figures out which zone a person is standing in
│   ├── staff.py              ← Detects if someone behaves like staff
│   ├── emit.py               ← Builds events and sends them to the API
│   └── run.sh                ← Shell script to process one video file
│
├── 📁 scripts/               ← Helper scripts
│   ├── run_pipeline.py       ← 🔑 Main script — processes ALL 5 cameras
│   ├── probe_videos.py       ← Check video metadata (fps, resolution, duration)
│   └── save_frames.py        ← Save a sample frame from each camera as JPG
│
├── 📁 config/                ← Store configuration (no hardcoded numbers)
│   ├── store_ST1008.yaml     ← Zone polygons, camera roles, entry line position
│   └── staff_roster.yaml     ← Names of staff members
│
├── 📁 data/                  ← All data files
│   ├── sample_events.jsonl   ← 20 sample events for testing
│   ├── pos_transactions.csv  ← POS (cashier) transactions — who bought what
│   ├── store_intelligence.db ← SQLite database (auto-created when API starts)
│   └── cctv/                 ← Your CCTV footage goes here
│       └── CCTV Footage/
│           ├── CAM 1.mp4
│           ├── CAM 2.mp4
│           ├── CAM 3.mp4
│           ├── CAM 4.mp4
│           └── CAM 5.mp4
│
├── 📁 tests/                 ← Automated tests (run these to check everything works)
│   ├── test_ingestion.py
│   ├── test_sessions.py
│   ├── test_metrics.py
│   ├── test_funnel.py
│   └── test_anomalies.py
│
└── 📁 docs/                  ← Design decisions
    ├── DESIGN.md
    ├── CHOICES.md
    └── DECISIONS.log
```

---

## 4. What Every File Does

### `app/models.py` — The Blueprint for an Event
Defines what a valid event looks like. Every event must have:
- `event_id` — a unique ID (auto-generated if not provided)
- `store_id` — which store (e.g., "ST1008")
- `camera_id` — which camera detected this (e.g., "CAM_01")
- `visitor_id` — which person (e.g., "ST1008_T0042")
- `event_type` — one of the 8 types listed above
- `timestamp` — must be UTC timezone (raises an error if not)
- `confidence` — how sure the AI is (0.0 to 1.0)
- `is_staff` — is this person a staff member?

### `app/db.py` — The Database Layer
Talks to SQLite. Key functions:
- `insert_ignore(event)` → saves an event; returns `False` if it's a duplicate (same `event_id`)
- `events_for(store_id, start, end)` → fetches all events for a store in a time window
- `last_event_ts(store_id)` → when was the last event received?

### `app/ingestion.py` — Smart Event Receiver
Takes a batch of up to 500 events, validates each one, stores the good ones, reports the bad ones. Never crashes on bad data — it just tells you which events failed and why.

### `app/sessions.py` — Turning Events Into Visits
This is the brain. It takes a list of raw events and groups them into sessions:
- One session per `visitor_id`
- REENTRY events merge into the existing session (no double-counting)
- If any event in a session has `is_staff=True`, the entire session is marked staff
- Dwell time is capped at 10 minutes per event (prevents a stuck camera from inflating numbers)

### `app/pos.py` — Reading the Cash Register Data
Reads `pos_transactions.csv` and:
1. Filters out returns and gift-with-purchase items under ₹5
2. Collapses multiple line items into one invoice
3. Converts Indian Standard Time (IST) → UTC
4. Matches invoices to billing sessions within a 5-minute window → "this person bought something"

### `app/metrics.py` — The Main Dashboard Numbers
Calculates: conversion rate, dwell by zone, queue depth, abandonment rate, revenue per visitor.
**Every division is guarded** — if there are zero visitors, it returns `0.0`, never crashes.

### `app/funnel.py` — The Sales Funnel
Counts how many sessions reached each stage:
```
ENTRY → ZONE VISIT → BILLING → PURCHASE
  93  →     57     →    14   →     1
```

### `app/heatmap.py` — Which Zones Are Hottest
For each zone: how many sessions visited it, average dwell time, normalised score (0-100).
Also calculates `dwell_share` vs `sales_share` — if people spend a lot of time in a zone but don't buy from it, that's a merchandising signal.

### `app/anomalies.py` — Automatic Alerts
Three types of alerts:
1. **BILLING_QUEUE_SPIKE** — 6+ people in queue = WARN, 8+ = CRITICAL
2. **CONVERSION_DROP** — today's rate is less than half the 7-day average and you have 20+ visitors
3. **DEAD_ZONE** — a zone had zero visits in the last 60 minutes of footage

### `app/main.py` — The API Server
Wires all the above together into HTTP endpoints. Also logs every request as structured JSON.

### `pipeline/detect.py` — Finding People in Frames
Uses YOLOv8n (a fast AI model) to find every person in a video frame. Only keeps class_id=0 (persons). Low-confidence detections are NOT dropped — they're flagged with `confidence_band: "LOW"`.

### `pipeline/tracker.py` — Following People Across Frames
Uses ByteTrack (built into ultralytics) to assign a consistent ID to each person across frames. If person #42 walks behind a shelf and reappears, they still get ID #42.

### `pipeline/zones.py` — Which Zone Are They Standing In?
Uses a ray-casting algorithm (a classic computational geometry trick) to check if a person's feet position falls inside a zone polygon. Each zone is defined by coordinates in the camera's frame.

### `pipeline/emit.py` — Sending Events to the API
Builds a correctly-formatted event dict and POSTs it to `/events/ingest`.

### `scripts/run_pipeline.py` — The Master Runner
Processes all 5 cameras in sequence:
- Probes each video for fps, frame count, timestamp
- Runs detection + tracking on every Nth frame (configurable)
- Applies camera-role logic (entry cam → line crossing, billing cam → queue join, etc.)
- Posts events in batches of 80 to the API
- Prints a summary at the end

---

## 5. Setup & Running — Step by Step

### Option A: Docker (Recommended — Zero Setup)

> Docker handles all dependencies automatically. You don't need to install Python packages manually.

**Step 1: Install Docker Desktop**
→ Download from https://www.docker.com/products/docker-desktop/
→ Install and start it. You'll see a whale icon in your taskbar.

**Step 2: Clone or copy the project**
```bash
cd C:\Users\YourName\Desktop
# If you have git:
git clone <your-repo-url> store-intelligence
# Or just copy the folder there
cd store-intelligence
```

**Step 3: Start everything**
```bash
docker compose up --build
```
This will:
- Download Python 3.11
- Install all packages from `requirements.txt`
- Start the API server on port 8000

You'll see something like:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
```
That means it's ready.

**Step 4: Test it's working**
Open a new terminal and run:
```bash
curl http://localhost:8000/health
```
You should see:
```json
{"service": "ok", "stores": {}}
```

**Step 5: Send some test events**
```bash
curl -X POST http://localhost:8000/events/ingest \
  -H "Content-Type: application/json" \
  -d @data/sample_events.jsonl
```
You should see:
```json
{"ingested": 20, "duplicates": 0, "rejected": []}
```

---

### Option B: Running Locally Without Docker

**Step 1: Make sure you have Python 3.10 or 3.11**
```bash
python --version
# Should show Python 3.10.x or 3.11.x
```
Download Python from https://www.python.org/downloads/ if needed.

**Step 2: Install packages**
```bash
cd store-intelligence
pip install -r requirements.txt
```
This installs FastAPI, ultralytics (YOLOv8), pandas, and everything else.

**Step 3: Set environment variables**

On Windows (PowerShell):
```powershell
$env:DB_PATH = "data/store_intelligence.db"
$env:CONFIG_DIR = "config"
$env:DATA_DIR = "data"
$env:POS_CSV_PATH = "data/pos_transactions.csv"
```

On Mac/Linux (Terminal):
```bash
export DB_PATH=data/store_intelligence.db
export CONFIG_DIR=config
export DATA_DIR=data
export POS_CSV_PATH=data/pos_transactions.csv
```

**Step 4: Start the API server**
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Step 5: Run the tests (always do this first!)**
```bash
python -m pytest tests/ -v
```
You should see:
```
10 passed in 2.06s ✅
```

---

## 6. Running the CCTV Pipeline

> This processes the actual video files and generates real events.

### Step 1: Place your videos
Make sure your videos are at:
```
data/cctv/CCTV Footage/CAM 1.mp4
data/cctv/CCTV Footage/CAM 2.mp4
data/cctv/CCTV Footage/CAM 3.mp4
data/cctv/CCTV Footage/CAM 4.mp4
data/cctv/CCTV Footage/CAM 5.mp4
```

### Step 2: Make sure the API is running
```bash
# In a separate terminal:
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Step 3: Run the pipeline

**Full run (all 5 cameras):**
```bash
python scripts/run_pipeline.py --api http://127.0.0.1:8000
```

**Test run first (no events sent to API):**
```bash
python scripts/run_pipeline.py --dry-run
```

**Process only specific cameras:**
```bash
python scripts/run_pipeline.py --cameras CAM_01 CAM_02
```

**Faster processing (skip more frames — less accurate but quicker):**
```bash
python scripts/run_pipeline.py --skip-frames 15
# Default is 5. Higher = faster but fewer events.
# skip-frames=5 → processes 1 in every 6 frames → ~5fps from 30fps
```

### Step 4: Check the results

After the pipeline finishes (takes 3-5 minutes for all cameras), query the API.

The videos are from **10 April 2026**, so use `?date=2026-04-10`:

```bash
# Conversion rate and visitor count
curl "http://127.0.0.1:8000/stores/ST1008/metrics?date=2026-04-10"

# Sales funnel breakdown
curl "http://127.0.0.1:8000/stores/ST1008/funnel?date=2026-04-10"

# Which zones are busiest
curl "http://127.0.0.1:8000/stores/ST1008/heatmap?date=2026-04-10"

# Any alerts/anomalies
curl "http://127.0.0.1:8000/stores/ST1008/anomalies?date=2026-04-10"
```

---

## 7. All API Endpoints

The API runs at `http://localhost:8000`. You can also open `http://localhost:8000/docs` in your browser for an interactive UI (Swagger UI — auto-generated by FastAPI).

---

### `GET /health`
**What it does:** Checks if the server is alive and shows the last event time per store.

**Example request:**
```bash
curl http://localhost:8000/health
```

**Example response:**
```json
{
  "service": "ok",
  "stores": {
    "ST1008": {
      "last_event": "2026-04-10T14:42:28+00:00",
      "lag_s": 312.5,
      "feed": "LIVE"
    }
  }
}
```

**`feed` values:**
- `"LIVE"` → last event was less than 10 minutes ago
- `"STALE_FEED"` → last event was more than 10 minutes ago (camera might be down)

---

### `POST /events/ingest`
**What it does:** Receives events from the pipeline and stores them. Handles up to 500 events per request. If you send the same event twice, it ignores the duplicate (idempotent).

**Example request:**
```bash
curl -X POST http://localhost:8000/events/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "events": [
      {
        "store_id": "ST1008",
        "camera_id": "CAM_01",
        "visitor_id": "V001",
        "event_type": "ENTRY",
        "timestamp": "2026-04-10T14:40:00+00:00",
        "confidence": 0.92,
        "is_staff": false,
        "dwell_ms": 0
      }
    ]
  }'
```

**Example response (success):**
```json
{
  "ingested": 1,
  "duplicates": 0,
  "rejected": []
}
```

**Example response (partial failure — HTTP 207):**
```json
{
  "ingested": 3,
  "duplicates": 1,
  "rejected": [
    {
      "index": 2,
      "error": "confidence must be in [0, 1], got 1.5",
      "event_id": null
    }
  ]
}
```

**HTTP status codes:**
- `200` → all events ingested successfully
- `207` → some events were rejected (but the good ones were saved)
- `400` → the entire request body is malformed JSON

---

### `GET /stores/{store_id}/metrics`
**What it does:** The main dashboard. Returns conversion rate, visitor count, zone dwell times, queue status, revenue.

**Parameters:**
- `store_id` — e.g., `ST1008`
- `date` (optional) — `YYYY-MM-DD` format. Defaults to today UTC.

**Example request:**
```bash
curl "http://localhost:8000/stores/ST1008/metrics?date=2026-04-10"
```

**Example response:**
```json
{
  "unique_visitors": 93,
  "buyers": 1,
  "conversion_rate": 0.0108,
  "avg_dwell_ms_by_zone": {
    "LAKME": 49571.1,
    "GOOD_VIBES": 73620.1,
    "FACES_CANADA": 32337.9
  },
  "current_queue_depth": 3,
  "abandonment_rate": 0.0,
  "revenue_inr": 35715.5,
  "revenue_per_visitor_inr": 384.04,
  "status": "OK",
  "data_confidence": "OK",
  "store_id": "ST1008",
  "date": "2026-04-10",
  "as_of": "2026-06-01T14:00:00+00:00"
}
```

**Key fields explained:**
| Field | Meaning |
|---|---|
| `unique_visitors` | Number of unique non-staff sessions today |
| `buyers` | How many visitors made a purchase (matched to POS) |
| `conversion_rate` | `buyers / unique_visitors` (0.0108 = 1.08%) |
| `avg_dwell_ms_by_zone` | Average milliseconds spent per zone per visitor |
| `current_queue_depth` | People at billing counter in last 5 min of footage |
| `abandonment_rate` | Fraction of queue-joiners who left without buying |
| `status` | `"OK"` or `"NO_TRAFFIC"` (if zero visitors) |
| `data_confidence` | `"OK"` (20+ visitors) or `"LOW"` (fewer than 20) |

---

### `GET /stores/{store_id}/funnel`
**What it does:** Shows the conversion funnel — how many visitors made it through each stage.

**Example request:**
```bash
curl "http://localhost:8000/stores/ST1008/funnel?date=2026-04-10"
```

**Example response:**
```json
{
  "stages": {
    "stage_entry": {
      "count": 93,
      "drop_off_from_previous_pct": 0.0
    },
    "stage_zone_visit": {
      "count": 57,
      "drop_off_from_previous_pct": 38.7
    },
    "stage_billing": {
      "count": 14,
      "drop_off_from_previous_pct": 75.4
    },
    "stage_purchase": {
      "count": 1,
      "drop_off_from_previous_pct": 92.9
    }
  },
  "total_sessions": 93,
  "store_id": "ST1008",
  "date": "2026-04-10"
}
```

**How to read this:**
- 93 people walked in
- 57 of them went to a product zone (38.7% just turned around and left)
- 14 of the 57 went to the billing counter (75.4% browsed but didn't buy)
- Only 1 of the 14 at billing completed a purchase (92.9% drop at final step)

---

### `GET /stores/{store_id}/heatmap`
**What it does:** Zone-by-zone breakdown — visits, dwell time, and whether dwell translates to sales.

**Example request:**
```bash
curl "http://localhost:8000/stores/ST1008/heatmap?date=2026-04-10"
```

**Example response:**
```json
{
  "zones": {
    "LAKME": {
      "visit_count": 18,
      "avg_dwell_ms": 49571.1,
      "normalised_score": 100.0
    },
    "GOOD_VIBES": {
      "visit_count": 12,
      "avg_dwell_ms": 73620.1,
      "normalised_score": 66.7
    },
    "THE_FACE_SHOP": {
      "visit_count": 2,
      "avg_dwell_ms": 15597.0,
      "normalised_score": 11.1
    }
  },
  "data_confidence": "OK",
  "attention_vs_sales": {
    "LAKME": {
      "dwell_share": 0.2574,
      "sales_share": 0.0,
      "gap": 0.2574
    }
  },
  "store_id": "ST1008",
  "date": "2026-04-10"
}
```

**Key fields:**
| Field | Meaning |
|---|---|
| `visit_count` | How many sessions entered this zone |
| `avg_dwell_ms` | Average time spent there in milliseconds (49571ms ≈ 49 seconds) |
| `normalised_score` | Relative popularity 0-100 (100 = busiest zone) |
| `dwell_share` | This zone's share of total time spent across all zones |
| `sales_share` | This zone's share of revenue (0.0 if no brand-level POS mapping) |
| `gap` | `dwell_share - sales_share` — big gap = people browse but don't buy |

---

### `GET /stores/{store_id}/anomalies`
**What it does:** Automatic alerts when something needs attention.

**Example request:**
```bash
curl "http://localhost:8000/stores/ST1008/anomalies?date=2026-04-10"
```

**Example response:**
```json
{
  "store_id": "ST1008",
  "anomalies": [
    {
      "type": "BILLING_QUEUE_SPIKE",
      "severity": "CRITICAL",
      "value": 9,
      "suggested_action": "Open second counter - 9 in queue, abandonment risk high"
    },
    {
      "type": "CONVERSION_DROP",
      "severity": "WARN",
      "value": 0.0108,
      "suggested_action": "Investigate: conversion 1.1% vs 7d avg 20.0% - check staffing and stock"
    },
    {
      "type": "DEAD_ZONE",
      "severity": "INFO",
      "value": "MINIMALIST",
      "suggested_action": "Zone MINIMALIST has zero visits - check camera coverage or consider re-merchandising"
    }
  ],
  "count": 3,
  "date": "2026-04-10"
}
```

**Anomaly types:**
| Type | Trigger | Severity |
|---|---|---|
| `BILLING_QUEUE_SPIKE` | 6+ in queue | WARN |
| `BILLING_QUEUE_SPIKE` | 8+ in queue | CRITICAL |
| `CONVERSION_DROP` | Today's rate < 50% of 7-day average AND 20+ visitors | WARN |
| `DEAD_ZONE` | A configured zone had zero visits in last 60 min of footage | INFO |

---

## 8. Understanding the Output

### Real Results From the Actual CCTV Footage

After running the pipeline on the 5 provided CCTV videos (10 April 2026, ~2.5 minutes each):

```
📹 CAM_01 (product zone):   26 people tracked →  75 events
📹 CAM_02 (product zone):   45 people tracked → 247 events
📹 CAM_03 (entry camera):    0 tracks,           16 entry/exit crossing events
📹 CAM_04 (stockroom):       0 tracks (empty)    0 events
📹 CAM_05 (billing):        21 people tracked →  42 events
─────────────────────────────────────────────────────────
TOTAL:                       92 unique tracks,  380 events posted
```

### What the Metrics Mean

```
unique_visitors: 93         ← 93 distinct people visited (non-staff)
buyers: 1                   ← 1 person's visit matched a POS transaction
conversion_rate: 1.08%      ← Normal for a 2.5-min evening clip
                              (full-day rate would be higher)

Top zones by visits:
  LAKME:         18 visits  avg 49 sec  ← Most popular
  FACES_CANADA:  15 visits  avg 32 sec
  GOOD_VIBES:    12 visits  avg 73 sec  ← Highest dwell time!
  THE_FACE_SHOP:  2 visits  avg 15 sec  ← Needs attention
  MINIMALIST:     0 visits              ← DEAD_ZONE alert fired
```

---

## 9. How the Key Numbers Are Calculated

### Conversion Rate
```
conversion_rate = buyers / unique_visitors   (if unique_visitors > 0 else 0.0)

buyers          = sessions whose visitor_id matched a POS invoice
                  (within 5-minute window before invoice time)
unique_visitors = count of sessions where is_staff == False
```

### Dwell Time Per Zone
```
For each session:
  For each ZONE_DWELL event:
    zone_dwell[zone_id] += min(dwell_ms, 600_000)   ← capped at 10 minutes

avg_dwell[zone] = sum of dwell across all sessions / number of sessions that visited it
```

### Funnel Drop-off
```
drop_off_pct = (count_at_previous_stage - count_at_this_stage) 
               / count_at_previous_stage × 100
```

### Queue Depth
```
Look at the last 5 minutes of footage.
Count visitors who sent BILLING_QUEUE_JOIN but NOT yet EXIT or BILLING_QUEUE_ABANDON.
```

---

## 10. Debugging Common Errors

### ❌ "No module named 'ultralytics'"
**Cause:** YOLOv8 not installed.
```bash
pip install ultralytics
```

### ❌ "No module named 'pytest'"
**Cause:** Test packages not installed.
```bash
pip install pytest pytest-cov httpx
```

### ❌ "Cannot open video" / "0 tracks detected"
**Cause 1:** Wrong path to video files.
Check that your files are at exactly:
```
data/cctv/CCTV Footage/CAM 1.mp4
data/cctv/CCTV Footage/CAM 2.mp4
...
```
Run the probe script to verify:
```bash
python scripts/probe_videos.py
```
Expected output:
```
CAM_01: 1920x1080  fps=30.0  readable=True
```
If `readable=False` → the video file is corrupt or the path is wrong.

**Cause 2:** `skip_frames` is too high and missing all detections.
Try `--skip-frames 2` for denser sampling.

### ❌ "Connection refused" when posting events
**Cause:** The API server isn't running.
Start it first:
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Then in a second terminal, run the pipeline.

### ❌ Metrics show `status: "NO_TRAFFIC"` even after running the pipeline
**Cause:** The events in the database are from a different date than what the API is querying.

The CCTV footage is from **10 April 2026**. The API defaults to today's date.
Always add `?date=2026-04-10` to your requests:
```bash
curl "http://127.0.0.1:8000/stores/ST1008/metrics?date=2026-04-10"
```

To see which dates have data in the database, check the health endpoint after ingesting:
```bash
curl http://127.0.0.1:8000/health
# Look at "last_event" field
```

### ❌ `unique_visitors` is unexpectedly high (lots of duplicate people)
**Cause:** The tracker is losing track of people and re-assigning new IDs.
**Fix:** Reduce `--skip-frames` so the tracker gets more frames per second to maintain continuity:
```bash
python scripts/run_pipeline.py --skip-frames 2
```

### ❌ Staff appearing in visitor counts
**Cause:** CAM_04 events not being flagged as staff.
Check that `config/store_ST1008.yaml` has:
```yaml
camera_roles:
  CAM_04: staff_only
```
And verify the pipeline processed CAM_04:
```bash
python scripts/run_pipeline.py --cameras CAM_04 --dry-run
```

### ❌ Tests failing
Run tests with verbose output to see exactly which assertion failed:
```bash
python -m pytest tests/ -v --tb=long
```
Each test file has a `# PROMPT:` comment at the top explaining what it tests.

### ❌ `docker compose up` fails with "port 8000 already in use"
**Cause:** Something else is using port 8000 (maybe you started uvicorn manually).
```bash
# On Windows PowerShell:
Stop-Process -Name python -Force

# Or change the port in docker-compose.yml:
ports:
  - "8001:8000"   ← change 8001 to any free port
```

### ❌ `bytetrack.yaml not found` error
**Cause:** YOLOv8 needs the tracker config file. It's usually bundled with ultralytics.
```bash
pip install --upgrade ultralytics
```

### ❌ Database is full of old test data, want a fresh start
```bash
# Stop the server first, then:
del data\store_intelligence.db    # Windows
rm data/store_intelligence.db     # Mac/Linux
# Restart the server — it creates a fresh database automatically
```

---

### Where to Look When Something Goes Wrong

```
Problem                          → Where to look
─────────────────────────────────────────────────────────────
API won't start                  → Check requirements.txt installed
                                   python -m pip install -r requirements.txt

Events not saving                → Check DB_PATH env var is set correctly
                                   Check data/ folder exists and is writable

Wrong metrics                    → Add ?date=YYYY-MM-DD to your request
                                   Check what date events were ingested:
                                   curl /health → look at "last_event"

No people detected in video      → Run scripts/probe_videos.py first
                                   Try --skip-frames 2 for denser sampling
                                   Save a sample frame: python scripts/save_frames.py

Duplicate visitor IDs            → Lower --skip-frames (tracker loses people between frames)

Staff counted as customers       → Check CAM_04 role = staff_only in config yaml

Zone data missing from heatmap   → Zone polygons in config/store_ST1008.yaml
                                   may not match actual camera positions
                                   Run save_frames.py and visually inspect

Tests fail after code change     → python -m pytest tests/ -v --tb=long
                                   Read the assertion error carefully
```

---

## 11. Useful Links & References

### Technologies Used

| Tool | What It's For | Link |
|------|--------------|-------|
| **FastAPI** | Building the REST API | https://fastapi.tiangolo.com |
| **Pydantic v2** | Validating event data | https://docs.pydantic.dev/latest/ |
| **YOLOv8n** | Detecting people in video frames | https://docs.ultralytics.com |
| **ByteTrack** | Tracking people across frames | https://github.com/ifzhang/ByteTrack |
| **SQLite** | Local database (zero setup) | https://www.sqlite.org/index.html |
| **Uvicorn** | Running the FastAPI server | https://www.uvicorn.org |
| **pandas** | Reading and processing the POS CSV | https://pandas.pydata.org |
| **OpenCV** | Reading video frames | https://opencv.org |
| **pytest** | Running automated tests | https://docs.pytest.org |
| **Docker** | Containerising the whole system | https://www.docker.com |

### FastAPI Auto-Generated Docs

Once the server is running, open these in your browser:
- **Swagger UI (interactive):** http://localhost:8000/docs
  - You can try every endpoint directly in the browser
  - Click an endpoint → "Try it out" → fill in parameters → "Execute"
- **ReDoc (readable):** http://localhost:8000/redoc

### Understanding YOLOv8

YOLOv8n is the "nano" (smallest, fastest) version of the YOLOv8 object detection model.
- On first run, it downloads `yolov8n.pt` (6.2 MB) from GitHub automatically
- "n" means nano — trades some accuracy for speed (perfect for CCTV)
- Class ID 0 = person (we filter for only persons)
- Official docs: https://docs.ultralytics.com/models/yolov8/

### Understanding ByteTrack

ByteTrack solves the problem: "Is the person I detected in frame 200 the same person I detected in frame 195?"
- It uses the bounding box position and motion to link detections across frames
- When `persist=True` in `model.track()`, it remembers track IDs between frames
- Paper: https://arxiv.org/abs/2110.06864

### Understanding Ray-Casting (Zone Detection)

To check if a person's feet are inside a zone polygon, we use the ray-casting algorithm:
- Imagine shooting a ray from the person's position infinitely to the right
- Count how many times it crosses the polygon's edges
- Odd number of crossings = inside the polygon
- Even number = outside
- Explained visually: https://en.wikipedia.org/wiki/Point_in_polygon

### SQLite Browser

To look inside the database visually (no code needed):
- Download **DB Browser for SQLite**: https://sqlitebrowser.org
- Open `data/store_intelligence.db`
- Click the "Browse Data" tab and select the `events` table
- You'll see every event stored, with timestamps, visitor IDs, zones, etc.

---

## Quick Reference Card

```
🚀 START EVERYTHING (local, no Docker):
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

🎥 PROCESS CCTV VIDEOS:
   python scripts/run_pipeline.py --api http://127.0.0.1:8000

🧪 RUN TESTS:
   python -m pytest tests/ -v

📊 CHECK RESULTS (use date from your footage):
   curl "http://127.0.0.1:8000/stores/ST1008/metrics?date=2026-04-10"
   curl "http://127.0.0.1:8000/stores/ST1008/funnel?date=2026-04-10"
   curl "http://127.0.0.1:8000/stores/ST1008/heatmap?date=2026-04-10"
   curl "http://127.0.0.1:8000/stores/ST1008/anomalies?date=2026-04-10"

🌐 INTERACTIVE API DOCS:
   http://localhost:8000/docs

🐛 FRESH START (wipe database):
   del data\store_intelligence.db  (Windows)
   rm data/store_intelligence.db   (Mac/Linux)

🔍 CHECK IF VIDEOS ARE READABLE:
   python scripts/probe_videos.py

🖼️ SAVE SAMPLE FRAMES FROM CAMERAS:
   python scripts/save_frames.py
   # Frames saved to data/cctv/frames/
```

---

*This guide was written to be understood by anyone — from developers to store managers. If something is unclear, check the `docs/` folder for deeper technical decisions, or open `http://localhost:8000/docs` for the interactive API explorer.*
