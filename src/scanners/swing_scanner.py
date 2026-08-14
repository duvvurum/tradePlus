"""Weekly swing scanner using Dow-theory pivots, ADX, RSI, weekly trend,
volume surge, and proximity to swing high/low support-resistance.

Outputs a dated CSV + sortable HTML report to Outputs/. Each row is also
scored by src.core.indicators.compute_swing_score so a 0-100 SwingScore
and gate flag are appended.
"""

import os
import sys

# Ensure direct script execution works even when Python resolves imports from
# the script directory instead of the repository root.
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import numpy as np
import pandas as pd
import yfinance as yf
import time

from src.core.ssl_setup import install_certificate_authority  # noqa: F401
install_certificate_authority()

from src.core.config import DATA_STRATEGY_DB, TICKERS_FILE
from src.core.yfinance_utilsR import fetch_price_history
from src.core.indicators import (
    calculate_adx,
    calculate_rsi,
    calculate_weekly_trend,
    calculate_zigzag,
    compute_swing_score,
    is_dow_uptrend,
)
from src.core.outputs_helper import output_path


def analyze_stock(ticker):
    try:
        file_path = os.path.join(DATA_STRATEGY_DB, f"{ticker}.csv")
        today_str = pd.Timestamp.now().strftime("%Y-%m-%d")

        data = pd.DataFrame()
        loaded_from_cache = False

        if os.path.exists(file_path):
            try:
                temp_data = pd.read_csv(file_path, index_col=0, parse_dates=True)
                if not temp_data.empty:
                    last_date = temp_data.index[-1].strftime("%Y-%m-%d")
                    if last_date == today_str:
                        data = temp_data
                        loaded_from_cache = True
            except Exception:
                pass

        if not loaded_from_cache:
            data = fetch_price_history(
                ticker_symbol=ticker,
                period="1y",
                interval="1d",
                retries=3,
                delay=1,
                timeout=10,
                group_by="column",
            )

            if data.empty:
                print(f"No price data fetched for {ticker}; skipping.")

            if not data.empty:
                if isinstance(data.columns, pd.MultiIndex):
                    data.columns = data.columns.get_level_values(0)
                data.to_csv(file_path)

        if data.empty or len(data) < 50:
            return None

        data["ADX"] = calculate_adx(data)

        current_price = data["Close"].iloc[-1]
        current_adx = data["ADX"].iloc[-1]

        pivots = calculate_zigzag(data, threshold=0.09)

        if len(pivots) < 2:
            return None

        last_pivot = pivots[-1]

        recent_low = 0
        recent_high = 0

        if last_pivot["Type"] == "Low":
            recent_low = last_pivot["Value"]
            for p in reversed(pivots[:-1]):
                if p["Type"] == "High":
                    recent_high = p["Value"]
                    break
        else:
            recent_high = last_pivot["Value"]
            for p in reversed(pivots[:-1]):
                if p["Type"] == "Low":
                    recent_low = p["Value"]
                    break

        if recent_low == 0 or recent_high == 0:
            return None

        range_percent = ((recent_high - recent_low) / recent_low) * 100

        near_support = current_price <= (recent_low * 1.02) and current_price >= (recent_low * 0.98)

        tv_symbol = ticker.replace(".NS", "")
        tv_link = f"https://www.tradingview.com/chart/?symbol=NSE:{tv_symbol}"

        current_volume = data["Volume"].iloc[-1]
        avg_volume = data["Volume"].rolling(window=20).mean().iloc[-1]

        volume_surge = False
        if avg_volume > 0 and current_volume > (1.5 * avg_volume):
            volume_surge = True

        weekly_trend = calculate_weekly_trend(data)

        data["RSI"] = calculate_rsi(data["Close"])
        current_rsi = data["RSI"].iloc[-1]

        near_resistance = current_price <= (recent_high * 1.05) and current_price >= (recent_high * 0.95)

        result = {
            "Ticker": ticker,
            "Price": round(current_price, 2),
            "ADX": round(current_adx, 2),
            "RSI": round(current_rsi, 2),
            "Swing Low": round(recent_low, 2),
            "Swing High": round(recent_high, 2),
            "Range %": round(range_percent, 2),
            "Volume": int(current_volume),
            "Avg Vol": int(avg_volume),
            "Wk Trend": weekly_trend,
            "Near Support": near_support,
            "Near Resist": near_resistance,
            "Status": "Unknown",
            "Chart": tv_link,
        }

        dow_uptrend = is_dow_uptrend(pivots, min_diff_percent=0.03)

        if dow_uptrend:
            result["Status"] = "BUY SIGNAL (Dow Uptrend)"
        elif weekly_trend == "Upward" and volume_surge:
            result["Status"] = "BUY SIGNAL (Trend Surge)"
        elif current_adx < 30 and range_percent >= 2:
            if near_support:
                result["Status"] = "BUY SIGNAL (Range)"
            else:
                result["Status"] = "Range Bound (Wait)"
        else:
            if current_adx >= 30:
                result["Status"] = "Trending (Avoid)"
            else:
                result["Status"] = "Low Volatility"

        score_row = compute_swing_score(result)
        if score_row is not None:
            result.update(score_row)
        else:
            result.update({
                "Score": 0.0, "Gate": False, "Vol Ratio": 0.0,
                "Upside %": 0.0, "Entry": 0.0, "Stop": 0.0,
                "Target": 0.0, "R:R": 0.0,
            })

        return result

    except Exception as e:
        print(f"Error analyzing {ticker}: {e}")
        return None


def write_swing_report(results):
    """Sort, print, and persist the swing scanner results.

    Produces the dated CSV + HTML report in Outputs/. Accepts the list of
    result dicts from ``analyze_stock`` so callers (e.g. the integrated
    technical scanner) can reuse the exact same report format.
    """
    if not results:
        print("No data could be fetched.")
        return

    df_results = pd.DataFrame(results)
    df_results.sort_values(
        by=["Gate", "Score", "Range %"],
        ascending=[False, False, False],
        inplace=True,
    )

    print("\n--- Top 10 Results ---")
    print(df_results.drop(columns=["Chart"]).head(10).to_string(index=False))

    today_str = pd.Timestamp.now().strftime("%Y-%m-%d")
    csv_file = output_path(f"swing_trading_results_{today_str}.csv")
    df_results.to_csv(csv_file, index=False)
    print(f"\nSaved {len(df_results)} results to {csv_file}")

    html_file = output_path(f"swing_trading_results_{today_str}.html")

    df_html = df_results.copy()

    def make_ticker_link(row):
        return f'<a href="{row["Chart"]}" target="_blank">{row["Ticker"]}</a>'

    df_html["Ticker"] = df_html.apply(make_ticker_link, axis=1)
    df_html = df_html.drop(columns=["Chart"])

    table_html = df_html.to_html(
        escape=False, index=False, justify="center", border=0,
        classes="display compact cell-border stripe", table_id="resultsTable",
    )

    full_html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>Swing Trading Scanner Results - {today_str}</title>
    <link rel="stylesheet" type="text/css" href="https://cdn.datatables.net/1.13.6/css/jquery.dataTables.min.css">
    <style>
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; margin: 20px; background-color: #f4f4f9; }}
        h1 {{ text-align: center; color: #333; }}
        .container {{ max-width: 1200px; margin: 0em auto; background: white; padding: 20px; box-shadow: 0 0 10px rgba(0,0,0,0.1); border-radius: 8px; }}
        a {{ text-decoration: none; color: #007bff; font-weight: bold; }}
        a:hover {{ text-decoration: underline; }}
        table.dataTable tbody td {{ text-align: center; }}
        table.dataTable thead th {{ text-align: center; background-color: #007bff; color: white; }}
    </style>
    <script type="text/javascript" language="javascript" src="https://code.jquery.com/jquery-3.7.0.js"></script>
    <script type="text/javascript" language="javascript" src="https://cdn.datatables.net/1.13.6/js/jquery.dataTables.min.js"></script>
    <script>
        $(document).ready(function() {{
            $('#resultsTable').DataTable({{
                "pageLength": 25,
                "lengthMenu": [[10, 25, 50, -1], [10, 25, 50, "All"]],
                "order": []
            }});
        }});
    </script>
</head>
<body>
    <div class="container">
        <h1>Swing Trading Scanner Results ({today_str})</h1>
        <p style="text-align: center;">Click on a Ticker to view the chart on TradingView.</p>
        <div class="summary-table">
            {table_html}
        </div>
    </div>
</body>
</html>
"""

    with open(html_file, "w", encoding="utf-8") as f:
        f.write(full_html)

    print(f"Saved HTML report to {html_file}")


def main():
    ticker_file = TICKERS_FILE
    if len(sys.argv) > 1:
        ticker_file = sys.argv[1]

    if not os.path.exists(ticker_file):
        print(f"Error: ticker list not found at {ticker_file}.")
        return

    with open(ticker_file, "r", encoding="utf-8") as f:
        tickers = [line.strip() for line in f if line.strip()]

    print(f"Analyzing {len(tickers)} stocks...")
    results = []

    for ticker in tickers:
        print(f"Scanning {ticker}...", end="\r")
        res = analyze_stock(ticker)
        if res:
            results.append(res)

    print("\nAnalysis Complete.")
    write_swing_report(results)


if __name__ == "__main__":
    main()
