"""EMA(9) / EMA(20) crossover scanner.

Detects fresh and 2-day-old bullish crossovers with Volume > 2M and
RSI in 30-60. Outputs an Excel file with all candidates.
"""

import os
import sys

import pandas as pd

from src.core.config import DATA_STRATEGY_DB
from src.core.indicators import calculate_ema, calculate_rsi
from src.core.outputs_helper import output_path


def analyze_stock(ticker, data_dir=None):
    data_dir = data_dir or DATA_STRATEGY_DB
    try:
        file_path = os.path.join(data_dir, f"{ticker}.csv")
        if not os.path.exists(file_path):
            return None

        df = pd.read_csv(file_path, index_col=0, parse_dates=True)
        if df.empty or len(df) < 50:
            return None

        df["EMA9"] = calculate_ema(df["Close"], 9)
        df["EMA20"] = calculate_ema(df["Close"], 20)
        df["RSI"] = calculate_rsi(df["Close"], 14)

        curr = df.iloc[-1]
        prev = df.iloc[-2]

        recent_crossover = False
        days_ago = 0

        if (prev["EMA9"] <= prev["EMA20"]) and (curr["EMA9"] > curr["EMA20"]):
            recent_crossover = True
            days_ago = 0
        elif len(df) >= 3 and (df.iloc[-3]["EMA9"] <= df.iloc[-3]["EMA20"]) and (prev["EMA9"] > prev["EMA20"]):
            recent_crossover = True
            days_ago = 1
        elif len(df) >= 4 and (df.iloc[-4]["EMA9"] <= df.iloc[-4]["EMA20"]) and (df.iloc[-3]["EMA9"] > df.iloc[-3]["EMA20"]):
            recent_crossover = True
            days_ago = 2

        uptrend_today = curr["EMA9"] > curr["EMA20"]
        crossover = recent_crossover and uptrend_today

        vol_condition2 = curr["Volume"] > 2000000
        rsi_condition = 30 <= curr["RSI"] <= 60

        recommendation = "Avoid"
        signal_type = "None"

        if crossover and vol_condition2 and rsi_condition:
            recommendation = "Trade"
            if days_ago == 0:
                signal_type = "Fresh Crossover (Today)"
            else:
                signal_type = f"Crossover ({days_ago} days ago)"

        recent_lows = df["Low"].tail(5)
        stop_loss = recent_lows.min()
        if stop_loss >= curr["Close"] * 0.99:
            stop_loss = curr["Close"] * 0.99

        entry_price = curr["Close"]
        risk = entry_price - stop_loss
        target_price = entry_price + (2 * risk)  # 1:2 Risk Reward

        return {
            "Ticker": ticker,
            "Date": curr.name.strftime("%Y-%m-%d"),
            "Close": round(curr["Close"], 2),
            "EMA 9": round(curr["EMA9"], 2),
            "EMA 20": round(curr["EMA20"], 2),
            "RSI": round(curr["RSI"], 2),
            "Volume": int(curr["Volume"]),
            "Recommendation": recommendation,
            "Signal Type": signal_type,
            "Cond_Crossover": crossover,
            "Cond_Vol3M": vol_condition2,
            "Cond_RSI": rsi_condition,
            "Target Price": round(target_price, 2),
            "Stop Loss": round(stop_loss, 2),
        }

    except Exception:
        return None


def write_ema_report(df_results):
    """Sort, print, and persist the EMA crossover results.

    Produces the dated XLSX report in Outputs/. Accepts the DataFrame of
    results from ``analyze_stock`` so callers (e.g. the integrated
    technical scanner) can reuse the exact same report format.
    """
    if df_results is None or df_results.empty:
        print("No results found.")
        return

    df_results = df_results.copy()
    df_results.sort_values(by=["Recommendation"], ascending=False, inplace=True)

    today_str = pd.Timestamp.now().strftime("%Y-%m-%d")
    output_file = output_path(f"EMA_Crossover_Results_{today_str}.xlsx")

    try:
        with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
            df_results.to_excel(writer, index=False, sheet_name="EMA Crossover")
        print(f"Results saved to {output_file}")

        print("\n--- Top 'Trade' Recommendations ---")
        trade_recs = df_results[df_results["Recommendation"] == "Trade"]
        if not trade_recs.empty:
            print(trade_recs.head().to_string(index=False))
        else:
            print("No stocks met ALL criteria (Crossover + Vol>3M + RSI 30-60).")

        print("\n--- High Volume Crossovers (ignoring RSI) ---")
        high_vol_cross = df_results[df_results["Cond_Crossover"] & df_results["Cond_Vol3M"]]
        if not high_vol_cross.empty:
            print(high_vol_cross[["Ticker", "Close", "RSI", "Volume", "Signal Type"]].to_string(index=False))
        else:
            print("No stocks met Crossover + Vol > 3M criteria.")
    except Exception as e:
        print(f"Error saving Excel: {e}")
        df_results.to_csv(output_path(f"EMA_Crossover_Results_{today_str}.csv"), index=False)
        print("Saved as CSV instead.")


def main():
    print("--- EMA Crossover Swing Scanner ---")

    ticker_file = "tickers.txt"
    if len(sys.argv) > 1:
        ticker_file = sys.argv[1]

    if not os.path.exists(ticker_file):
        print(f"Error: {ticker_file} not found.")
        return

    with open(ticker_file, "r", encoding="utf-8") as f:
        tickers = [line.strip() for line in f if line.strip()]

    print(f"Scanning {len(tickers)} stocks...")
    results = []

    for i, ticker in enumerate(tickers):
        print(f"Scanning {ticker}...", end="\r")
        res = analyze_stock(ticker)
        if res:
            results.append(res)

    print("\nScan Complete.")
    write_ema_report(pd.DataFrame(results))


if __name__ == "__main__":
    main()
