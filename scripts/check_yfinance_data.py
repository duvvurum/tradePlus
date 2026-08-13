"""Diagnostic helper: inspects what yfinance exposes for a given ticker.

Run as a script to print available info keys, key ratios, and the
head of the financial statements / balance sheet / cashflow.
"""

import yfinance as yf
import pandas as pd


def check_fundamental_data(ticker_symbol):
    print(f"Fetching data for {ticker_symbol}...")
    ticker = yf.Ticker(ticker_symbol)

    try:
        info = ticker.info
        print("\n--- Available Info Keys (First 20) ---")
        print(list(info.keys())[:20])

        print("\n--- Key Ratios ---")
        keys_to_check = [
            "forwardPE", "trailingPE", "pegRatio", "priceToBook",
            "returnOnEquity", "returnOnAssets", "profitMargins",
            "operatingMargins", "debtToEquity", "currentRatio",
            "freeCashflow", "earningsGrowth", "revenueGrowth",
        ]
        for k in keys_to_check:
            print(f"{k}: {info.get(k, 'N/A')}")
    except Exception as e:
        print(f"Error fetching info: {e}")

    try:
        print("\n--- Financials (Head) ---")
        print(ticker.financials.head())
    except Exception as e:
        print(f"Error fetching financials: {e}")

    try:
        print("\n--- Balance Sheet (Head) ---")
        print(ticker.balance_sheet.head())
    except Exception as e:
        print(f"Error fetching balance sheet: {e}")

    try:
        print("\n--- Cashflow (Head) ---")
        print(ticker.cashflow.head())
    except Exception as e:
        print(f"Error fetching cashflow: {e}")


if __name__ == "__main__":
    check_fundamental_data("RELIANCE.NS")
    check_fundamental_data("TCS.NS")