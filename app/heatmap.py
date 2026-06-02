"""
app/heatmap.py
──────────────
Compute zone-level heatmap data for the store floor.

Answers: "Where do customers spend their time, and does that time translate to sales?"

For each zone tracked in the event stream:
  - visit_count:       how many unique sessions entered this zone
  - avg_dwell_ms:      average time spent in the zone (ms) per visiting session
  - normalised_score:  0-100 score relative to the busiest zone (100 = busiest)

The attention_vs_sales analysis compares:
  - dwell_share:  this zone's fraction of total time spent in the store
  - sales_share:  this zone's fraction of total revenue (requires brand→zone POS mapping)
  - gap:          dwell_share - sales_share
                  positive gap = people spend time here but it doesn't convert
                  negative gap = people buy quickly without much browsing

Note: sales_share is currently 0.0 for all zones because we don't have
brand→zone mapping in the POS CSV. In production, add a brand_zone_map
to config/store_ST1008.yaml and use it here.
"""

from __future__ import annotations

from .sessions import build_sessions
from .pos import load_and_process_pos, POS_CSV_PATH


def compute_heatmap(events: list[dict], pos_csv: str = POS_CSV_PATH) -> dict:
    """
    Compute per-zone visit and dwell metrics.

    Args:
        events:  List of event dicts for one store, one day.
        pos_csv: Path to POS CSV (used for revenue totals in attention_vs_sales).

    Returns:
        {
            "zones": {
                zone_id: {
                    "visit_count":       int,
                    "avg_dwell_ms":      float,
                    "normalised_score":  float,   # 0.0–100.0
                }
            },
            "data_confidence": "OK" | "LOW",
            "attention_vs_sales": {
                zone_id: {
                    "dwell_share":  float,   # fraction of total dwell in this zone
                    "sales_share":  float,   # fraction of total revenue (0.0 if no mapping)
                    "gap":          float,   # dwell_share - sales_share
                }
            }
        }
    """
    sessions = build_sessions(events)
    customer_sessions = [s for s in sessions if not s.get("is_staff")]

    # Aggregate visit counts and total dwell per zone
    zone_visits: dict[str, int] = {}   # zone_id → number of sessions that visited
    zone_dwell: dict[str, int] = {}    # zone_id → total dwell ms across all sessions

    for s in customer_sessions:
        for zone, dwell in s.get("zones", {}).items():
            zone_visits[zone] = zone_visits.get(zone, 0) + 1
            zone_dwell[zone] = zone_dwell.get(zone, 0) + dwell

    # If no zone data at all, return empty response
    if not zone_visits:
        return {
            "zones": {},
            "data_confidence": "LOW",
            "attention_vs_sales": {},
        }

    # Normalise scores: busiest zone = 100, others proportional
    max_visits = max(zone_visits.values()) or 1  # guard: max of non-empty dict is always >= 1
    total_dwell = sum(zone_dwell.values()) or 1  # guard: avoid division by zero

    # Load POS for revenue totals (used in attention_vs_sales)
    baskets = load_and_process_pos(pos_csv)
    total_revenue = sum(b["value_inr"] for b in baskets) or 1.0  # guard: avoid division by zero

    zones_out = {}
    avs = {}

    for zone in zone_visits:
        visits = zone_visits[zone]
        dwell = zone_dwell.get(zone, 0)
        avg_dwell = dwell / visits if visits > 0 else 0.0  # guarded division
        score = round(visits / max_visits * 100, 1)

        zones_out[zone] = {
            "visit_count": visits,
            "avg_dwell_ms": round(avg_dwell, 1),
            "normalised_score": score,
        }

        # Attention vs Sales analysis
        dwell_share = round(dwell / total_dwell, 4)
        zone_revenue = _zone_revenue(zone, baskets)  # 0.0 without brand→zone mapping
        sales_share = round(zone_revenue / total_revenue, 4)

        avs[zone] = {
            "dwell_share": dwell_share,
            "sales_share": sales_share,
            "gap": round(dwell_share - sales_share, 4),
        }

    total_sess = len(customer_sessions)
    return {
        "zones": zones_out,
        # LOW if fewer than 20 sessions — results not statistically reliable
        "data_confidence": "LOW" if total_sess < 20 else "OK",
        "attention_vs_sales": avs,
    }


def _zone_revenue(zone_id: str, baskets: list[dict]) -> float:
    """
    Calculate revenue attributable to a specific zone.

    Currently returns 0.0 for all zones because the POS CSV doesn't have
    a reliable brand→zone mapping. In production, load a brand_zone_map
    from config/store_ST1008.yaml and use it to filter baskets by zone.

    Example future implementation:
        brand_zone_map = {"FOH_MAKEUP": ["Faces Canada", "Swiss Beauty"], ...}
        return sum(b["value_inr"] for b in baskets
                   if b.get("brand") in brand_zone_map.get(zone_id, []))
    """
    return 0.0
