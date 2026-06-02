"""
app/funnel.py
─────────────
Compute the 4-stage customer conversion funnel.

The funnel answers: "Where are we losing customers?"

Stages (in order):
  1. ENTRY        — visitor entered the store
  2. ZONE_VISIT   — visitor browsed at least one product zone
  3. BILLING      — visitor joined the billing queue
  4. PURCHASE     — visitor completed a transaction (matched to POS)

Each stage is a SUBSET of the previous stage (funnel only goes down or stays flat).
Drop-off % between stages highlights the biggest conversion leak.

Example:
  93 entered → 57 visited a zone (38.7% left without browsing)
  57 browsed → 14 reached billing (75.4% browsed but didn't go to billing)
  14 at billing → 1 purchased (92.9% reached billing but didn't convert)
"""

from __future__ import annotations

from .sessions import build_sessions
from .pos import load_and_process_pos, correlate_conversions, POS_CSV_PATH


def compute_funnel(events: list[dict], pos_csv: str = POS_CSV_PATH) -> dict:
    """
    Compute funnel stage counts and drop-off percentages.

    Args:
        events:  List of event dicts for one store, one day.
        pos_csv: Path to POS CSV file for purchase correlation.

    Returns:
        {
            "stages": {
                "stage_entry":      {"count": N, "drop_off_from_previous_pct": 0.0},
                "stage_zone_visit": {"count": N, "drop_off_from_previous_pct": X},
                "stage_billing":    {"count": N, "drop_off_from_previous_pct": X},
                "stage_purchase":   {"count": N, "drop_off_from_previous_pct": X},
            },
            "total_sessions": N,
        }
    """
    sessions = build_sessions(events)
    # Funnel is for CUSTOMERS only — staff sessions excluded
    customer_sessions = [s for s in sessions if not s.get("is_staff")]

    # ── Stage 1: Entry ─────────────────────────────────────────────────────
    # Sessions where we recorded an entry timestamp
    stage_entry = [s for s in customer_sessions if s.get("entry_ts") is not None]

    # ── Stage 2: Zone visit ────────────────────────────────────────────────
    # Sessions that entered at least one product zone
    # (s["zones"] is a dict; non-empty = visited at least one zone)
    stage_zone = [s for s in customer_sessions if s.get("zones")]

    # ── Stage 3: Billing ───────────────────────────────────────────────────
    # Sessions where visitor joined the billing queue
    stage_billing = [
        s for s in customer_sessions
        if s.get("billing") and s["billing"].get("join_ts")
    ]

    # ── Stage 4: Purchase ──────────────────────────────────────────────────
    # Sessions correlated with a POS invoice (actual purchase)
    baskets = load_and_process_pos(pos_csv)
    converted_ids = correlate_conversions(baskets, customer_sessions)
    stage_purchase = [s for s in customer_sessions if s["visitor_id"] in converted_ids]

    # ── Build output with drop-off percentages ─────────────────────────────
    counts = [len(stage_entry), len(stage_zone), len(stage_billing), len(stage_purchase)]
    labels = ["stage_entry", "stage_zone_visit", "stage_billing", "stage_purchase"]

    stages = {}
    for i, label in enumerate(labels):
        # Drop-off = (previous_stage - this_stage) / previous_stage × 100
        prev = counts[i - 1] if i > 0 else counts[0]
        drop_off = round((prev - counts[i]) / prev * 100, 1) if prev > 0 and i > 0 else 0.0
        stages[label] = {"count": counts[i], "drop_off_from_previous_pct": drop_off}

    return {
        "stages": stages,
        "total_sessions": len(customer_sessions),
    }
