"""
pipeline/staff.py
─────────────────
Staff detection via behaviour heuristics.

Two layers of staff detection in this system:

Layer 1 — Camera-based (primary):
  CAM_04 is a stockroom/back-office camera.
  ALL detections from CAM_04 are flagged is_staff=True in the pipeline.
  This is the most reliable method — no heuristic needed.

Layer 2 — Behaviour-based (secondary):
  For cameras that cover customer areas, is_staff_by_behaviour() uses
  observable behaviour patterns to classify ambiguous tracks.

  Staff behave differently from customers:
    - They appear in MANY zones (stock checks, helping customers everywhere)
    - They stay for VERY LONG (full shift = 8+ hours, not 20 minutes)
    - They appear across MULTIPLE non-contiguous clips (open to close)

  Heuristic: score 2 out of 3 signals → classify as staff

  Signal 1: visited 6+ distinct zones in a session
  Signal 2: total dwell time >= 120 minutes
  Signal 3: appeared in 4+ distinct video clips/sessions

  Why score ≥ 2 not all 3?
    A long-dwell customer might score 1 (signal 2 only).
    Staff will reliably score 2+ because they combine high zone variety WITH high dwell.

Note: The staff roster (config/staff_roster.yaml) lists staff names but we
don't have face recognition in this pipeline. The roster is available for
future use when a face-rec module is added.
"""

from __future__ import annotations

import os
from typing import Optional

import yaml

# Cache the roster after first load
_roster_cache: Optional[list] = None


def _load_roster(path: Optional[str] = None) -> list[str]:
    """
    Load staff names from config/staff_roster.yaml.
    Returns list of lowercase names.
    """
    global _roster_cache
    if _roster_cache is not None:
        return _roster_cache

    cfg_path = path or os.path.join(
        os.getenv("CONFIG_DIR", "config"), "staff_roster.yaml"
    )
    try:
        with open(cfg_path) as f:
            data = yaml.safe_load(f)
        _roster_cache = [s["name"].lower() for s in data.get("staff", [])]
    except Exception:
        _roster_cache = []

    return _roster_cache


def is_staff_by_behaviour(
    zones_visited: int,
    total_dwell_min: float,
    distinct_appearances: int,
) -> bool:
    """
    Classify a track as staff based on observable behaviour patterns.

    Args:
        zones_visited:        Number of distinct zones this track appeared in
        total_dwell_min:      Total time in store in minutes
        distinct_appearances: Number of separate video clips this track appeared in

    Returns:
        True if the track's behaviour matches staff patterns (score ≥ 2).
        False if the track behaves like a customer.

    Scoring:
        +1 if zones_visited        >= 6    (staff visit many zones; customers usually 1-3)
        +1 if total_dwell_min      >= 120  (staff stay all shift; customers 10-45 min)
        +1 if distinct_appearances >= 4   (staff appear in many clips; customers usually 1)
    """
    score = 0

    if zones_visited >= 6:
        score += 1        # Signal 1: high zone variety

    if total_dwell_min >= 120:
        score += 1        # Signal 2: very long dwell (> 2 hours)

    if distinct_appearances >= 4:
        score += 1        # Signal 3: present across many clips

    return score >= 2
