"""Integrated technical scanner.

Runs the full technical analysis suite on every ticker in tickers.txt in a
single pass over the shared StockDatabase cache (price data fetched at most
once per day):

    Advanced strategies (one Excel, one sheet per strategy):
        1. Volume Breakout
        2. Pullback (Strong Uptrend Momentum)
        3. MA Crossover (10/20/50/200 EMA)
        4. 50 EMA Surge

    Swing scanner (Dow pivots / ADX / RSI / SwingScore)  -> CSV + HTML
    EMA crossover (EMA 9/20)                              -> XLSX

All three report formats are produced so downstream consumers
(master_screen, dashboard) keep working unchanged.
"""

import os
import sys

import pandas as pd

from src.core.config import load_tickers
from src.core.database_manager import StockDatabase
from src.core.indicators import calculate_ema, calculate_rsi
from src.core.outputs_helper import output_path

# Reuse the swing and EMA analyses so there is a single source of truth.
from src.scanners.ema_crossover_scanner import analyze_stock as ema_analyze_stock
from src.scanners.ema_crossover_scanner import write_ema_report
from src.scanners.swing_scanner import analyze_stock as swing_analyze_stock
from src.scanners.swing_scanner import write_swing_report


# --- Indicator wrappers used by individual strategies ---

def calculate_sma(series, period):
    return series.rolling(window=period).mean()


def calculate_pivots(df):
    try:
        if len(df) < 1:
            return {}
        last_row = df.iloc[-1]
        H, L, C = last_row["High"], last_row["Low"], last_row["Close"]
        P = (H + L + C) / 3
        R1 = (2 * P) - L
        S1 = (2 * P) - H
        R2 = P + (H - L)
        S2 = P - (H - L)
        R3 = H + 2 * (P - L)
        S3 = L - 2 * (H - P)
        return {
            "Pivot": round(P, 2),
            "R1": round(R1, 2), "R2": round(R2, 2), "R3": round(R3, 2),
            "S1": round(S1, 2), "S2": round(S2, 2), "S3": round(S3, 2),
        }
    except Exception:
        return {}


def get_trade_setup(df, entry_price):
    try:
        recent_low = df["Low"].tail(5).min()
        if recent_low >= entry_price:
            recent_low = entry_price * 0.98
        risk = entry_price - recent_low
        if risk <= 0:
            risk = entry_price * 0.01
        target = entry_price + (2 * risk)
        return {
            "Entry": round(entry_price, 2),
            "Stop Loss": round(recent_low, 2),
            "Target": round(target, 2),
            "Risk": round(risk, 2),
            "Reward": round(risk * 2, 2),
        }
    except Exception:
        return {}


def check_consolidation(df, window=10, threshold=0.03):
    if len(df) < 50:
        return False
    last_n = df.iloc[-window:]
    max_price = last_n["High"].max()
    min_price = last_n["Low"].min()
    range_pct = (max_price - min_price) / min_price
    return range_pct < 0.08


def enrich_result(result, df, ticker):
    rsi_series = calculate_rsi(df["Close"])
    result["RSI"] = round(rsi_series.iloc[-1], 2)
    result.update(calculate_pivots(df))
    entry = result.get("Price", df["Close"].iloc[-1])
    result.update(get_trade_setup(df, entry))
    return result


# --- Strategy 1: Volume Breakout ---

def strategy_one_volume(df, ticker):
    try:
        if len(df) < 50:
            return None
        curr = df.iloc[-1]
        prev = df.iloc[-2]

        if curr["Close"] <= 300:
            return None
        gain_pct = (curr["Close"] - prev["Close"]) / prev["Close"] * 100
        if gain_pct <= 5:
            return None

        avg_vol_20 = df["Volume"].rolling(window=20).mean().iloc[-1]
        if avg_vol_20 == 0:
            return None
        if curr["Volume"] <= 10 * avg_vol_20:
            return None

        turnover = curr["Close"] * curr["Volume"]
        if turnover <= 10_000_000:
            return None

        df_prev = df.iloc[:-1]
        is_consolidating = check_consolidation(df_prev, window=15)

        res = {
            "Strategy": "Volume Breakout",
            "Ticker": ticker,
            "Price": curr["Close"],
            "Gain %": round(gain_pct, 2),
            "Volume": curr["Volume"],
            "Avg Vol": round(avg_vol_20, 0),
            "Vol Multiple": round(curr["Volume"] / avg_vol_20, 1),
            "Consolidating (Pre-Breakout)": is_consolidating,
        }
        return enrich_result(res, df, ticker)
    except Exception:
        return None


# --- Strategy 2: Pullback / Strong Uptrend Momentum ---

def strategy_two_pullback(df, ticker):
    try:
        if len(df) < 180:
            return None
        curr = df.iloc[-1]

        if curr["Close"] <= 300:
            return None
        if (curr["Close"] * curr["Volume"]) <= 10_000_000:
            return None

        avg_vol_20 = df["Volume"].rolling(window=20).mean().iloc[-1]
        if avg_vol_20 == 0 or curr["Volume"] <= 10 * avg_vol_20:
            return None

        gain_30 = (curr["Close"] - df["Close"].iloc[-30]) / df["Close"].iloc[-30] * 100
        gain_90 = (curr["Close"] - df["Close"].iloc[-90]) / df["Close"].iloc[-90] * 100
        gain_180 = (curr["Close"] - df["Close"].iloc[-180]) / df["Close"].iloc[-180] * 100

        if gain_30 >= 20 and gain_90 >= 30 and gain_180 >= 50:
            res = {
                "Strategy": "Strong Uptrend Momentum",
                "Ticker": ticker,
                "Price": curr["Close"],
                "Gain 30d %": round(gain_30, 1),
                "Gain 90d %": round(gain_90, 1),
                "Gain 180d %": round(gain_180, 1),
                "Vol Multiple": round(curr["Volume"] / avg_vol_20, 1),
            }
            return enrich_result(res, df, ticker)
        return None
    except Exception:
        return None


# --- Strategy 3: Moving Average Crossover ---

def strategy_three_ma_crossover(df, ticker):
    try:
        if len(df) < 200:
            return None
        df = df.copy()
        df["EMA10"] = calculate_ema(df["Close"], 10)
        df["EMA20"] = calculate_ema(df["Close"], 20)
        df["EMA50"] = calculate_ema(df["Close"], 50)
        df["EMA200"] = calculate_ema(df["Close"], 200)

        curr = df.iloc[-1]
        prev = df.iloc[-2]

        signal = None
        crossover_type = ""

        if prev["EMA10"] <= prev["EMA20"] and curr["EMA10"] > curr["EMA20"]:
            signal, crossover_type = True, "10 EMA x 20 EMA"
        elif prev["EMA20"] <= prev["EMA50"] and curr["EMA20"] > curr["EMA50"]:
            signal, crossover_type = True, "20 EMA x 50 EMA"
        elif prev["EMA50"] <= prev["EMA200"] and curr["EMA50"] > curr["EMA200"]:
            signal, crossover_type = True, "50 EMA x 200 EMA"

        if signal:
            res = {
                "Strategy": "MA Crossover",
                "Ticker": ticker,
                "Price": round(curr["Close"], 2),
                "Crossover": crossover_type,
            }
            return enrich_result(res, df, ticker)
        return None
    except Exception:
        return None


# --- Strategy 4: 50 EMA Surge ---

def strategy_four_50ema(df, ticker):
    try:
        if len(df) < 60:
            return None
        curr = df.iloc[-1]
        prev = df.iloc[-2]

        if curr["Close"] <= 300:
            return None

        avg_vol_50 = df["Volume"].rolling(window=50).mean().iloc[-1]
        avg_turnover = avg_vol_50 * curr["Close"]
        if avg_turnover <= 10_000_000:
            return None

        gain_pct = (curr["Close"] - prev["Close"]) / prev["Close"] * 100
        if gain_pct < 3:
            return None
        if curr["Volume"] <= 3 * avg_vol_50:
            return None
        ema50 = calculate_ema(df["Close"], 50).iloc[-1]
        if curr["Close"] <= ema50:
            return None
        if curr["Volume"] <= 1.5 * prev["Volume"]:
            return None

        res = {
            "Strategy": "50 EMA Surge",
            "Ticker": ticker,
            "Price": curr["Close"],
            "Gain %": round(gain_pct, 2),
            "Volume": curr["Volume"],
            "Avg Vol 50": round(avg_vol_50, 0),
            "Vol Multiple (vs Avg)": round(curr["Volume"] / avg_vol_50, 1),
        }
        return enrich_result(res, df, ticker)
    except Exception:
        return None


# --- Main driver ---

def main():
    print("--- Integrated Technical Scanner (Advanced + Swing + EMA) ---")

    db = StockDatabase()

    ticker_file = "tickers.txt"
    if len(sys.argv) > 1:
        ticker_file = sys.argv[1]

    if not os.path.exists(ticker_file):
        print(f"Error: {ticker_file} not found.")
        return

    with open(ticker_file, "r", encoding="utf-8") as f:
        tickers = [line.strip() for line in f if line.strip()]

    # Refresh the shared price cache once; all three analyses read from it.
    db.update_database(tickers)

    print(f"\nScanning {len(tickers)} stocks...")

    results = {
        "Vol Breakout": [],
        "Pullback": [],
        "MA Crossover": [],
        "50 EMA Surge": [],
    }
    swing_results = []
    ema_results = []

    for i, ticker in enumerate(tickers):
        print(f"Analyzing {ticker}...", end="\r")
        df = db.get_data(ticker)
        if df is None or df.empty:
            continue

        # Advanced strategies (4 sheets in one Excel)
        r1 = strategy_one_volume(df, ticker)
        if r1: results["Vol Breakout"].append(r1)
        r2 = strategy_two_pullback(df, ticker)
        if r2: results["Pullback"].append(r2)
        r3 = strategy_three_ma_crossover(df, ticker)
        if r3: results["MA Crossover"].append(r3)
        r4 = strategy_four_50ema(df, ticker)
        if r4: results["50 EMA Surge"].append(r4)

        # Swing scanner (CSV + HTML for master_screen / dashboard)
        swing_res = swing_analyze_stock(ticker)
        if swing_res:
            swing_results.append(swing_res)

        # EMA crossover (XLSX for dashboard)
        ema_res = ema_analyze_stock(ticker)
        if ema_res:
            ema_results.append(ema_res)

    print("\nScan Complete. Generating Reports...")

    # Report 1: Advanced strategies Excel (4 sheets)
    today_str = pd.Timestamp.now().strftime("%Y-%m-%d")
    output_file = output_path(f"Strategy_Screen_Results_{today_str}.xlsx")

    try:
        with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
            for name, sheet in (
                ("Vol Breakout", "Volume Breakout"),
                ("Pullback", "Pullback"),
                ("MA Crossover", "MA Crossover"),
                ("50 EMA Surge", "50 EMA Surge"),
            ):
                if results[name]:
                    pd.DataFrame(results[name]).to_excel(writer, sheet_name=sheet, index=False)
                else:
                    pd.DataFrame({"Message": ["No stocks found"]}).to_excel(writer, sheet_name=sheet, index=False)
        print(f"Results saved to {output_file}")
    except Exception as e:
        print(f"Error saving Excel: {e}")

    # Report 2: Swing scanner CSV + HTML
    write_swing_report(swing_results)

    # Report 3: EMA crossover XLSX
    write_ema_report(pd.DataFrame(ema_results))


if __name__ == "__main__":
    main()
