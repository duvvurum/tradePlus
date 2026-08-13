"""Diagnostic helper: smoke-tests NSE sector ticker availability in yfinance.

Now uses src.core.config.SECTORS so the source of truth is shared
with sector_rotation.py and the dashboard.
"""

from src.core.config import BENCHMARK, SECTORS
from src.core.yfinance_utilsR import fetch_price_history


def main():
    sectors = [BENCHMARK] + list(SECTORS.values())
    print("Checking Sector Availability...")
    for s in sectors:
        try:
            data = fetch_price_history(
                ticker_symbol=s,
                period="1mo",
                interval="1d",
                retries=2,
                delay=0.5,
                timeout=10,
                group_by="column",
            )
            if not data.empty:
                print(f"[OK]   {s} - {len(data)} rows")
            else:
                print(f"[FAIL] {s} - Empty")
        except Exception as e:
            print(f"[ERROR] {s} - {e}")


if __name__ == "__main__":
    main()