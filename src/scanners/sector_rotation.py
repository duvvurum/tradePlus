"""Sector rotation scanner.

Computes an RRG-style quadrant for each NSE sector index relative to
Nifty 50, plus the same quadrant for every ticker in tickers.txt.
Outputs:
    - HTML report with two charts (RRG scatter + weekly performance)
    - Excel workbook with one sheet per RRG quadrant for stocks

The RRG methodology is inherently weekly, so this scanner skips itself
if a report was already generated within the last 7 days.
"""

import glob
import os
from datetime import datetime, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.core.yfinance_utilsR import fetch_price_history

from src.core.config import (
    BENCHMARK,
    DEFAULT_LOOKBACK_WEEKS,
    DEFAULT_RRG_MOMENTUM_WINDOW,
    DEFAULT_RRG_WINDOW,
    SECTORS,
    load_tickers,
)
from src.core.outputs_helper import output_path
from src.core.yfinance_utilsR import fetch_price_history
from src.core.ssl_setup import install_certificate_authority  # noqa: F401

install_certificate_authority()


LOOKBACK_WEEKS = DEFAULT_LOOKBACK_WEEKS
RRG_WINDOW = DEFAULT_RRG_WINDOW
MOMENTUM_WINDOW = DEFAULT_RRG_MOMENTUM_WINDOW

# RRG-style sector rotation is inherently a weekly signal.
SECTOR_SKIP_DAYS = 7


def fetch_data(tickers):
    """Fetches weekly data for the given tickers."""
    print("Fetching data...")
    start_date = (datetime.now() - timedelta(weeks=LOOKBACK_WEEKS + 20)).strftime("%Y-%m-%d")

    data = fetch_price_history(
        ticker_symbol=tickers,
        start=start_date,
        interval="1wk",
        auto_adjust=True,
        retries=3,
        delay=1,
        timeout=20,
        group_by="column",
    )
    if isinstance(data.columns, pd.MultiIndex):
        closes = data["Close"]
    else:
        closes = data["Close"] if "Close" in data else data
    return closes


def calculate_rrg_components(closes, benchmark_symbol, sector_symbol, window=14, mom_window=5):
    rs = closes[sector_symbol] / closes[benchmark_symbol]
    ma_rs = rs.rolling(window=window).mean()
    rs_ratio = 100 * (rs / ma_rs)
    rs_momentum = 100 + ((rs_ratio - rs_ratio.shift(mom_window)) / rs_ratio.shift(mom_window)) * 100

    return pd.DataFrame({
        "Date": rs.index,
        "Sector": sector_symbol,
        "RS": rs,
        "RS_Ratio": rs_ratio,
        "RS_Momentum": rs_momentum,
    })


def generate_report(results, sector_closes):
    print("Generating report...")
    TAIL_LENGTH = 12
    all_data = []
    latest_date = None

    for sector_name, df in results.items():
        tail = df.dropna().tail(TAIL_LENGTH).copy()
        if tail.empty:
            continue
        tail["SectorName"] = sector_name
        all_data.append(tail)
        if latest_date is None:
            latest_date = tail["Date"].iloc[-1]

    if not all_data:
        print("No valid data to plot.")
        return

    full_df = pd.concat(all_data)

    fig_rrg = px.scatter(
        full_df,
        x="RS_Ratio",
        y="RS_Momentum",
        color="SectorName",
        hover_data=["Date", "RS_Ratio", "RS_Momentum"],
        text="SectorName",
        title=f"Sector Rotation (Approx. RRG) - {latest_date.date()}",
        labels={"RS_Ratio": "Relative Strength (Trend)", "RS_Momentum": "Momentum (Rate of Change)"},
        template="plotly_dark",
        height=800,
    )

    for sector_name in results.keys():
        sector_df = full_df[full_df["SectorName"] == sector_name]
        if sector_df.empty:
            continue
        fig_rrg.add_trace(go.Scatter(
            x=sector_df["RS_Ratio"], y=sector_df["RS_Momentum"],
            mode="lines", line=dict(width=1), name=sector_name,
            showlegend=False, opacity=0.5,
        ))
        head = sector_df.iloc[-1]
        fig_rrg.add_trace(go.Scatter(
            x=[head["RS_Ratio"]], y=[head["RS_Momentum"]],
            mode="markers+text", marker=dict(size=10),
            text=[sector_name], textposition="top center",
            name=sector_name, showlegend=False,
        ))

    fig_rrg.add_hline(y=100, line_dash="dash", line_color="gray")
    fig_rrg.add_vline(x=100, line_dash="dash", line_color="gray")
    fig_rrg.add_annotation(x=102, y=102, text="LEADING", showarrow=False, font=dict(color="green", size=20))
    fig_rrg.add_annotation(x=102, y=98, text="WEAKENING", showarrow=False, font=dict(color="yellow", size=20))
    fig_rrg.add_annotation(x=98, y=98, text="LAGGING", showarrow=False, font=dict(color="red", size=20))
    fig_rrg.add_annotation(x=98, y=102, text="IMPROVING", showarrow=False, font=dict(color="cyan", size=20))

    perf_data = sector_closes.tail(52).copy()
    normalized_perf = (perf_data / perf_data.iloc[0]) * 100

    fig_perf = go.Figure()
    for col in normalized_perf.columns:
        fig_perf.add_trace(go.Scatter(
            x=normalized_perf.index, y=normalized_perf[col],
            mode="lines", name=col,
        ))
    fig_perf.update_layout(
        title="Weekly Sector Performance (Rebased to 100)",
        xaxis_title="Date", yaxis_title="Performance (Base 100)",
        template="plotly_dark", height=600, hovermode="x unified",
    )

    today_str = datetime.now().strftime("%Y-%m-%d")
    output_file = output_path(f"sector_rotation_report_{today_str}.html")
    with open(output_file, "w", encoding="utf-8") as f:
        f.write("<html><head><title>Sector Rotation Report</title></head><body>")
        f.write(fig_rrg.to_html(full_html=False, include_plotlyjs="cdn"))
        f.write("<br><hr><br>")
        f.write(fig_perf.to_html(full_html=False, include_plotlyjs=False))
        f.write("</body></html>")
    print(f"Report saved to {output_file}")


def categorize_rrg(rs_ratio, rs_momentum):
    if rs_ratio > 100 and rs_momentum > 100:
        return "Leading"
    elif rs_ratio > 100 and rs_momentum < 100:
        return "Weakening"
    elif rs_ratio < 100 and rs_momentum < 100:
        return "Lagging"
    elif rs_ratio < 100 and rs_momentum > 100:
        return "Improving"
    return "Unknown"


def process_stocks(stock_tickers, benchmark_closes):
    print(f"Processing {len(stock_tickers)} stocks...")
    BATCH_SIZE = 50
    results = []

    for i in range(0, len(stock_tickers), BATCH_SIZE):
        batch = stock_tickers[i:i + BATCH_SIZE]
        try:
            closes = fetch_data(batch)
            if closes.empty:
                continue
            aligned_bench = benchmark_closes.reindex(closes.index).ffill()

            for ticker in batch:
                if ticker not in closes.columns:
                    continue
                stock_close = closes[ticker]
                if stock_close.isnull().sum() > len(stock_close) * 0.5:
                    continue

                rs = stock_close / aligned_bench
                ma_rs = rs.rolling(window=RRG_WINDOW).mean()
                rs_ratio = 100 * (rs / ma_rs)
                rs_momentum = 100 + ((rs_ratio - rs_ratio.shift(MOMENTUM_WINDOW)) / rs_ratio.shift(MOMENTUM_WINDOW)) * 100

                last_ratio = rs_ratio.iloc[-1]
                last_mom = rs_momentum.iloc[-1]
                if pd.isna(last_ratio) or pd.isna(last_mom):
                    continue

                results.append({
                    "Ticker": ticker,
                    "RS_Ratio": round(last_ratio, 2),
                    "RS_Momentum": round(last_mom, 2),
                    "Category": categorize_rrg(last_ratio, last_mom),
                    "Close": round(stock_close.iloc[-1], 2),
                })
        except Exception as e:
            print(f"Error processing batch {i}: {e}")
    return pd.DataFrame(results)


def generate_excel_report(stock_results):
    if stock_results.empty:
        print("No stock results to save.")
        return

    today_str = datetime.now().strftime("%Y-%m-%d")
    output_file = output_path(f"sector_rotation_stocks_{today_str}.xlsx")
    print(f"Generating Excel report: {output_file}...")
    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        stock_results.to_excel(writer, sheet_name="All Stocks", index=False)
        for category in ["Leading", "Weakening", "Lagging", "Improving"]:
            df_cat = stock_results[stock_results["Category"] == category]
            df_cat.to_excel(writer, sheet_name=category, index=False)
    print("Excel report saved.")


def main():
    # Skip if a sector rotation report was already generated recently (the
    # RRG methodology is inherently a weekly signal).
    now = datetime.now()
    existing = glob.glob(os.path.join(output_path(""), "sector_rotation_report_*.html"))
    if existing:
        latest_file = max(existing)
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(latest_file))
            age_days = (now - mtime).days
            if age_days < SECTOR_SKIP_DAYS:
                print(
                    f"[skip] Sector rotation already run {age_days}d ago "
                    f"({os.path.basename(latest_file)}). "
                    f"Skipping to avoid unnecessary Yahoo Finance calls. "
                    f"Use --mode sector after {SECTOR_SKIP_DAYS} days, "
                    f"or delete/rename the existing report to force a re-run."
                )
                return
        except (OSError, ValueError):
            pass  # If we can't read the mtime, proceed with the run.

    sector_tickers = [BENCHMARK] + list(SECTORS.values())
    sector_closes = fetch_data(sector_tickers)
    if sector_closes.empty:
        print("Failed to fetch sector data.")
        return

    results = {}
    print("Processing sectors...")
    for sector_name, sector_ticker in SECTORS.items():
        if sector_ticker not in sector_closes.columns:
            continue
        results[sector_name] = calculate_rrg_components(
            sector_closes, BENCHMARK, sector_ticker,
            window=RRG_WINDOW, mom_window=MOMENTUM_WINDOW,
        )
    generate_report(results, sector_closes)

    stock_tickers = load_tickers()
    if stock_tickers:
        benchmark_closes = sector_closes[BENCHMARK]
        stock_results = process_stocks(stock_tickers, benchmark_closes)
        generate_excel_report(stock_results)
    else:
        print("No stock tickers found in tickers.txt")


if __name__ == "__main__":
    main()