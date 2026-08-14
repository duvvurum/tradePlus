"""Cross-strategy master screen.

Joins today's outputs from three scanners and produces a single ranked
CSV combining technical, fundamental, and sector signals.

A ticker ranks higher when it passes all three lenses simultaneously:
    1. Swing (src/scanners/swing_scanner.py)         → SwingScore & Gate
    2. Fundamentals (src/scanners/fundamental_scanner.py) → Piotroski Score
    3. Sector Rotation (src/scanners/sector_rotation.py) → Leading/Improving quadrant

Outputs:  Outputs/master_screen_<YYYY-MM-DD>.csv
"""

import glob
import os
from datetime import datetime

import pandas as pd

from src.core.outputs_helper import output_path


def _latest(pattern):
    """Return the most recent file matching glob pattern, or None."""
    files = sorted(glob.glob(pattern), reverse=True)
    return files[0] if files else None


def _load_swing():
    """Load the most recent swing_scanner CSV."""
    path = _latest(os.path.join(output_path(""), "swing_trading_results_*.csv"))
    if not path:
        return None
    df = pd.read_csv(path)
    keep = ["Ticker", "Price", "ADX", "RSI", "Wk Trend", "Range %",
            "Score", "Gate", "Vol Ratio", "Upside %", "Entry", "Stop", "Target", "R:R"]
    for c in keep:
        if c not in df.columns:
            df[c] = None
    return df[keep].rename(columns={"Wk Trend": "Swing_Trend", "Price": "Swing_Price"})


def _load_fundamental():
    """Load the most recent fundamental CSV."""
    path = _latest(os.path.join(output_path(""), "*_Fundamental_Screen.csv"))
    if not path:
        return None
    df = pd.read_csv(path)
    keep = ["Ticker", "Piotroski Score", "ROCE %", "Earnings Yield %",
            "ROE %", "PEG", "D/E Ratio", "Rev Growth %", "Earn Growth %", "P/E"]
    for c in keep:
        if c not in df.columns:
            df[c] = None
    return df[keep]


def _load_sector_rotation():
    """Load the most recent sector_rotation_stocks.xlsx (All Stocks sheet)."""
    path = _latest(os.path.join(output_path(""), "sector_rotation_stocks_*.xlsx"))
    if not path:
        return None
    try:
        df = pd.read_excel(path, sheet_name="All Stocks")
    except Exception:
        return None
    keep = ["Ticker", "RS_Ratio", "RS_Momentum", "Category"]
    for c in keep:
        if c not in df.columns:
            df[c] = None
    return df[keep].rename(columns={"Category": "Sector_Quadrant"})


def compute_master_score(row):
    """Composite cross-strategy score (0-100).

    Heavily rewards tickers that clear multiple lenses at once — the
    kind of confluence that's rare enough to act on.

    Components:
      - SwingScore (already 0-100), max 35 pts
      - Piotroski Score (0-9), max 25 pts
      - Sector Quadrant (Leading/Improving=20, Lagging=0, others=10), max 20 pts
      - Fundamentals (ROCE + Earnings Yield), max 20 pts
    """
    parts = []

    swing_score = float(row.get("Score") or 0)
    parts.append(min(swing_score, 100) * 0.35)

    piotroski = float(row.get("Piotroski Score") or 0)
    parts.append(min(piotroski, 9) / 9 * 25)

    quadrant = str(row.get("Sector_Quadrant") or "")
    if quadrant == "Leading":
        parts.append(20)
    elif quadrant == "Improving":
        parts.append(15)
    elif quadrant in ("Weakening", "Unknown"):
        parts.append(10)
    else:
        parts.append(5)

    roce = float(row.get("ROCE %") or 0)
    ey = float(row.get("Earnings Yield %") or 0)
    fund_pts = 0
    if roce > 20: fund_pts += 10
    elif roce > 10: fund_pts += 6
    elif roce > 0: fund_pts += 3
    if ey > 8: fund_pts += 10
    elif ey > 4: fund_pts += 6
    elif ey > 0: fund_pts += 3
    parts.append(min(fund_pts, 20))

    return round(sum(parts), 1)


def passes_master_gate(row):
    """True only if the ticker clears all three lenses meaningfully."""
    swing_ok = bool(row.get("Gate"))
    fund_ok = float(row.get("Piotroski Score") or 0) >= 7
    sector_ok = str(row.get("Sector_Quadrant") or "") in ("Leading", "Improving")
    return swing_ok and fund_ok and sector_ok


def main():
    today = datetime.now().strftime("%Y-%m-%d")
    print(f"--- Master Screen ({today}) ---")

    swing = _load_swing()
    fund = _load_fundamental()
    sector = _load_sector_rotation()

    if swing is None and fund is None and sector is None:
        print("No scanner outputs found in Outputs/. Run the scanners first.")
        return
    # If only some lenses produced data, fall through and merge what's
    # available — a partial master screen beats no master screen at all.

    print(f"  swing:      {0 if swing is None else len(swing)} rows")
    print(f"  fundamental:{0 if fund is None else len(fund)} rows")
    print(f"  sector:     {0 if sector is None else len(sector)} rows")

    tickers = set()
    if swing is not None: tickers.update(swing["Ticker"].tolist())
    if fund is not None: tickers.update(fund["Ticker"].tolist())
    if sector is not None: tickers.update(sector["Ticker"].tolist())

    if not tickers:
        print("No tickers to merge.")
        return

    merged = pd.DataFrame({"Ticker": sorted(tickers)})

    if swing is not None:
        merged = merged.merge(swing, on="Ticker", how="left")
    if sector is not None:
        merged = merged.merge(sector, on="Ticker", how="left")
    if fund is not None:
        merged = merged.merge(fund, on="Ticker", how="left")

    merged["Master Score"] = merged.apply(compute_master_score, axis=1)
    merged["Master Gate"] = merged.apply(passes_master_gate, axis=1)

    sort_cols = ["Master Gate", "Master Score", "Score", "Piotroski Score"]
    sort_orders = [False, False, False, False]
    for c in ("Master Score", "Score", "Piotroski Score"):
        if c not in merged.columns:
            sort_cols.remove(c)
            sort_orders.pop()
    merged.sort_values(by=sort_cols, ascending=sort_orders, inplace=True)

    out = output_path(f"master_screen_{today}.csv")
    merged.to_csv(out, index=False)
    print(f"\nSaved master screen to {out}")

    gate_count = int(merged["Master Gate"].sum()) if "Master Gate" in merged.columns else 0
    print(f"Tickers passing ALL three lenses: {gate_count}")
    if gate_count:
        cols = ["Ticker", "Master Score", "Swing_Trend", "Score", "Gate",
                "Piotroski Score", "Sector_Quadrant", "RS_Ratio", "RS_Momentum",
                "R:R", "Entry", "Target"]
        cols = [c for c in cols if c in merged.columns]
        print("\n--- Top Master-Gate Candidates ---")
        print(merged[merged["Master Gate"] == True][cols].head(20).to_string(index=False))


if __name__ == "__main__":
    main()