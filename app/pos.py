"""
app/pos.py
──────────
POS (Point of Sale) data loader and purchase correlator.

Responsibilities:
  1. Read the cashier CSV file and turn it into clean invoice records
  2. Match invoices to visitor sessions → identify which sessions ended in a purchase

POS CSV format expected:
    invoice_number, invoice_type, return_id, order_date, order_time,
    total_amount, store_id, brand

    invoice_type: "SALES" or "RETURNS"
    order_date:   DD/MM/YYYY
    order_time:   HH:MM:SS  (IST — Indian Standard Time, UTC+5:30)

Key processing rules:
  - Only "SALES" invoice_type rows kept (returns filtered out)
  - Rows with a return_id value are dropped (linked to a return transaction)
  - Baskets under ₹5 are dropped (GWP — gift-with-purchase, not a real sale)
  - Multiple line items for the same invoice_number are collapsed into one invoice
  - All timestamps converted from IST → UTC at load time
    (all downstream code is UTC-only — conversion happens ONCE here)

Correlation strategy (correlate_conversions):
  1. PRIMARY: find a non-staff session with a BILLING_QUEUE_JOIN whose
     join_ts is within `window_s` seconds BEFORE the basket timestamp.
     → Best match = smallest delta. Mark as attributed.
  2. FALLBACK: if no billing session found, find any non-staff session
     whose exit_ts (or last event ts) is within `window_s` before the basket.
     → Catches customers who bypassed the queue detection camera.

Why 5-minute window (300 seconds)?
  Typical billing transaction takes 1-3 minutes. 5 minutes gives buffer
  for camera lag, OCR timestamp drift, and slow transactions.
  Too wide → false matches. Too narrow → missed matches.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import pandas as pd

# IST is UTC+5:30 — no daylight saving time in India
IST_OFFSET = timedelta(hours=5, minutes=30)

# Default path — overridden by POS_CSV_PATH environment variable
POS_CSV_PATH = os.getenv("POS_CSV_PATH", "data/pos_transactions.csv")


def load_and_process_pos(csv_path: str = POS_CSV_PATH) -> list[dict]:
    """
    Load the POS CSV and return a list of clean invoice dicts.

    Each invoice dict:
        {
            "invoice_number": str,
            "ts_utc":         datetime (UTC, tz-aware),
            "value_inr":      float,
            "store_id":       str,
        }

    Returns [] (empty list) if:
      - File doesn't exist
      - File is empty
      - No valid sales rows remain after filtering
    """
    if not os.path.exists(csv_path):
        return []

    try:
        df = pd.read_csv(csv_path)
    except Exception:
        return []

    if df.empty:
        return []

    # Normalise column names: lowercase, spaces → underscores
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    # ── Filter 1: Keep only SALES rows ────────────────────────────────────
    if "invoice_type" in df.columns:
        df = df[df["invoice_type"].str.strip().str.upper() == "SALES"]

    # ── Filter 2: Drop rows linked to a return transaction ────────────────
    if "return_id" in df.columns:
        df = df[df["return_id"].isna() | (df["return_id"].astype(str).str.strip() == "")]

    # ── Filter 3: Drop zero/negative amounts ─────────────────────────────
    amount_col = next((c for c in df.columns if "amount" in c or "total" in c), None)
    if amount_col:
        df = df[pd.to_numeric(df[amount_col], errors="coerce").fillna(0) > 0]

    if df.empty:
        return []

    # Find the invoice number column (any column with "invoice" but not "type")
    inv_col = next((c for c in df.columns if "invoice" in c and "type" not in c), None)
    if not inv_col:
        return []

    # ── Parse timestamps (IST) ─────────────────────────────────────────────
    df = _parse_timestamps(df)
    if "ts_ist" not in df.columns:
        return []

    # ── Collapse line items → one row per invoice ─────────────────────────
    # Take the sum of amounts and the EARLIEST order_time for the invoice ts
    agg: dict = {amount_col: "sum", "ts_ist": "min"}
    if "store_id" in df.columns:
        agg["store_id"] = "first"

    invoices = df.groupby(inv_col).agg(agg).reset_index()
    invoices.rename(
        columns={inv_col: "invoice_number", amount_col: "total_amount"},
        inplace=True,
    )

    # ── Filter 4: Drop pure GWP baskets (under ₹5) ────────────────────────
    # GWP = Gift With Purchase — these are not real revenue transactions
    invoices = invoices[invoices["total_amount"] >= 5]

    # ── Convert IST → UTC ──────────────────────────────────────────────────
    # This is the ONE place where IST is converted. All downstream code is UTC.
    def to_utc(ts_ist) -> Optional[datetime]:
        if pd.isna(ts_ist):
            return None
        if isinstance(ts_ist, datetime):
            return (ts_ist - IST_OFFSET).replace(tzinfo=timezone.utc)
        return None

    invoices["ts_utc"] = invoices["ts_ist"].apply(to_utc)
    invoices = invoices[invoices["ts_utc"].notna()]

    # Build output list
    baskets = []
    for _, row in invoices.iterrows():
        baskets.append({
            "invoice_number": str(row["invoice_number"]),
            "ts_utc": row["ts_utc"],
            "value_inr": float(row["total_amount"]),
            "store_id": str(row.get("store_id", "")),
        })
    return baskets


def _parse_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """
    Parse order date + time columns into a single ts_ist column (naive datetime, IST).

    Tries two strategies:
      1. Separate date + time columns (order_date, order_time)
      2. Single datetime column (order_datetime or created_at)
    """
    date_col = next((c for c in df.columns if "date" in c), None)
    time_col = next((c for c in df.columns if "time" in c), None)

    if date_col and time_col:
        # Combine "10/04/2026" + "20:12:00" → "10/04/2026 20:12:00"
        combined = df[date_col].astype(str) + " " + df[time_col].astype(str)
        df["ts_ist"] = pd.to_datetime(combined, errors="coerce", dayfirst=True)
    else:
        dt_col = next((c for c in df.columns if "datetime" in c or "created" in c), None)
        if dt_col:
            df["ts_ist"] = pd.to_datetime(df[dt_col], errors="coerce", dayfirst=True)

    return df


def correlate_conversions(
    baskets: list[dict],
    sessions: list[dict],
    window_s: int = 300,
) -> set:
    """
    Match POS invoices to visitor sessions to identify purchases.

    Args:
        baskets:  List of invoice dicts from load_and_process_pos()
        sessions: List of session dicts from build_sessions()
                  (should be pre-filtered to non-staff only)
        window_s: Match window in seconds. Default 300 = 5 minutes.

    Returns:
        Set of visitor_ids that are confirmed buyers.

    Algorithm:
        For each basket (invoice), find the best matching session:
        1. Look for sessions with a billing queue join within window_s before basket ts
           (billing-to-purchase correlation — most reliable)
        2. If none found, look for sessions whose last known ts is within window_s
           (exit-time fallback — catches visitors who weren't seen at billing camera)
        Each session is attributed to at most ONE basket (first-match wins).
    """
    converted: set = set()
    # Only match non-staff sessions
    non_staff = [s for s in sessions if not s.get("is_staff")]

    # Track which sessions have already been attributed to a basket
    for s in non_staff:
        s.setdefault("_attributed", False)

    window = timedelta(seconds=window_s)

    for basket in baskets:
        bts = _ensure_utc(basket["ts_utc"])
        best_session: Optional[dict] = None
        best_delta = timedelta.max

        # ── Primary match: billing queue join within window ────────────────
        for s in non_staff:
            if s.get("_attributed"):
                continue
            billing = s.get("billing")
            if not billing or billing.get("join_ts") is None:
                continue
            jts = _ensure_utc(billing["join_ts"])
            delta = bts - jts  # positive = basket happened after queue join
            if timedelta(0) <= delta <= window and delta < best_delta:
                best_session = s
                best_delta = delta

        # ── Fallback match: session exit time within window ────────────────
        if best_session is None:
            for s in non_staff:
                if s.get("_attributed"):
                    continue
                last_ts = _ensure_utc(s.get("exit_ts")) or _last_event_ts(s)
                if last_ts is None:
                    continue
                delta = bts - last_ts
                if timedelta(0) <= delta <= window and delta < best_delta:
                    best_session = s
                    best_delta = delta

        if best_session is not None:
            best_session["_attributed"] = True
            converted.add(best_session["visitor_id"])

    return converted


def _last_event_ts(session: dict) -> Optional[datetime]:
    """Get the timestamp of the last event in a session (for fallback correlation)."""
    events = session.get("events", [])
    if not events:
        return None
    from .sessions import _ts  # local import to avoid circular dependency
    return max(_ts(e) for e in events)


def _ensure_utc(ts) -> Optional[datetime]:
    """
    Coerce any timestamp-like value to a UTC-aware datetime.
    Handles: datetime objects (naive or aware), ISO strings, None.
    """
    if ts is None:
        return None
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            return ts.replace(tzinfo=timezone.utc)
        return ts
    if isinstance(ts, str):
        try:
            dt = datetime.fromisoformat(ts)
        except ValueError:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt
    return None
