# Key Architectural Choices

## Choice 1: YOLOv8n + ByteTrack over alternatives

**Options considered:**
- YOLOv8n + ByteTrack (ultralytics built-in)
- YOLOv5 + DeepSORT
- Detectron2 + StrongSORT

**AI suggested:** YOLOv8n because it ships as a single pip package with the tracker bundled,
eliminating separate weight downloads and version mismatches in the Docker build.

**I chose:** YOLOv8n + ByteTrack.

**Why:** ByteTrack requires no re-ID appearance model, so it works without GPU-intensive
embedding extraction. For a retail store (low crowd density, good lighting) pure motion-based
tracking is sufficient. The Dockerfile stays slim. DeepSORT needs a separate appearance network
which would bloat the image and require an extra download step, breaking the "no manual steps
beyond git clone" acceptance gate.

---

## Choice 2: Session-centric schema

**Options considered:**
- Count raw events (simpler, fewer lines of code)
- Count unique visitor_id strings directly from events table
- Build sessions as the unit of measure

**AI suggested:** Sessions, because REENTRY events and staff filtering both require statefulness
that a raw count cannot express. A visitor who re-enters the store must not be counted twice.

**I chose:** Sessions as the primary unit.

**Why:** The conversion formula (`buyers ÷ unique non-staff visitors`) requires exactly one
denominator entry per real person regardless of how many times they appear in the event stream.
Only a session object — which merges all events for a visitor_id and carries a sticky is_staff
flag — can express this correctly. Raw event counting would systematically overcount the
denominator and therefore underreport conversion rate.

---

## Choice 3: SQLite-first with Repo interface

**Options considered:**
- SQLite with direct sqlite3 calls throughout
- SQLite behind a SQLiteRepo class (chosen)
- PostgreSQL from day one

**AI suggested:** Repo pattern so tests can inject a tmp_path database and production can swap
to Postgres by changing a single file.

**I chose:** SQLiteRepo with get_repo() singleton.

**Why:** The acceptance gate requires `docker compose up` with NO manual steps. SQLite requires
zero infrastructure — no separate database container, no connection string secrets, no
`docker compose` ordering dependencies. The Repo interface (insert_ignore, events_for,
last_event_ts) is narrow enough that a PostgresRepo implementation is a 60-line drop-in.
Tests use `pytest`'s `tmp_path` fixture to get isolated databases in parallel.
