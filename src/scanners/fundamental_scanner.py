"""Fundamental scanner: Piotroski F-Score, Magic Formula, Graham Number,
PEG, ROE, D/E, growth. Outputs a dated CSV.

Fundamental data changes at most quarterly, so this scanner skips itself
if a report was already generated within the last 30 days (industry
standard monthly rebalance cadence).
"""

import datetime
import glob
import os
import sys

import numpy as np
import pandas as pd

from src.core.config import DATA_FUNDAMENTAL_CACHE, load_tickers
from src.core.logging_helper import logger
from src.core.outputs_helper import output_path
from src.core.ssl_setup import install_certificate_authority  # noqa: F401
from src.core.yfinance_utilsR import safe_fetch_ticker_financials

install_certificate_authority()

# Fundamentals change at most quarterly; monthly rebalance is the standard.
FUNDAMENTAL_SKIP_DAYS = 30


def _cache_file_paths(ticker_symbol, today_str):
    base = os.path.join(DATA_FUNDAMENTAL_CACHE, f"{ticker_symbol}_{today_str}")
    return {
        "info": f"{base}_info.parquet",
        "financials": f"{base}_financials.parquet",
        "balance_sheet": f"{base}_balance_sheet.parquet",
        "cashflow": f"{base}_cashflow.parquet",
    }


def _load_parquet(path):
    try:
        return pd.read_parquet(path)
    except (OSError, ValueError) as exc:
        logger.warning("Fundamental cache load failed for %s: %s", path, exc, exc_info=True)
        return None


def _save_parquet(df, path):
    try:
        df.to_parquet(path, index=True)
        return os.path.exists(path) and os.path.getsize(path) > 0
    except (OSError, ValueError) as exc:
        logger.error("Failed to write fundamental cache %s: %s", path, exc, exc_info=True)
        return False


def _serialize_info(info):
    if info is None:
        return pd.DataFrame()
    return pd.DataFrame([info]).reset_index(drop=True)


def _deserialize_info(df):
    if df is None or df.empty:
        return {}
    return df.iloc[0].to_dict()


def _load_cached_fundamentals(ticker_symbol):
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    paths = _cache_file_paths(ticker_symbol, today_str)

    if not all(os.path.exists(path) for path in paths.values()):
        return None, None, None, None

    info_df = _load_parquet(paths["info"])
    fin = _load_parquet(paths["financials"])
    bs = _load_parquet(paths["balance_sheet"])
    cf = _load_parquet(paths["cashflow"])

    if info_df is None or fin is None or bs is None or cf is None:
        return None, None, None, None

    info = _deserialize_info(info_df)
    return info, fin, bs, cf


def _save_fundamentals_to_cache(ticker_symbol, info, fin, bs, cf):
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    paths = _cache_file_paths(ticker_symbol, today_str)

    info_df = _serialize_info(info)
    success = True
    success &= _save_parquet(info_df, paths["info"])
    success &= _save_parquet(fin, paths["financials"])
    success &= _save_parquet(bs, paths["balance_sheet"])
    success &= _save_parquet(cf, paths["cashflow"])
    return success


def get_financial_data(ticker_symbol):
    """Fetches fundamental data with per-day caching to avoid rate limits."""
    cached_info, cached_fin, cached_bs, cached_cf = _load_cached_fundamentals(ticker_symbol)
    if cached_info is not None:
        logger.info("Loaded fundamental cache for %s", ticker_symbol)
        return cached_info, cached_fin, cached_bs, cached_cf

    info, fin, bs, cf = safe_fetch_ticker_financials(ticker_symbol)
    if info is None:
        logger.error("Error fetching data for %s: no data returned", ticker_symbol)
        return None, None, None, None

    if _save_fundamentals_to_cache(ticker_symbol, info, fin, bs, cf):
        logger.info("Saved fundamental cache for %s", ticker_symbol)
    else:
        logger.warning("Did not persist fundamental cache for %s", ticker_symbol)

    return info, fin, bs, cf


def calculate_piotroski_f_score(info, fin, bs, cf):
    """0-9 Piotroski F-Score."""
    score = 0
    try:
        if fin is None or bs is None or cf is None:
            return 0
        if fin.empty or bs.empty or cf.empty:
            return 0
        cols = sorted(fin.columns, reverse=True)
        if len(cols) < 2:
            return 0
        cur_year, prev_year = cols[0], cols[1]

        def get_val(df, key, col):
            try:
                if key in df.index:
                    return df.loc[key, col]
                return 0
            except (KeyError, TypeError, IndexError, ValueError):
                return 0

        total_assets_cur = get_val(bs, "Total Assets", cur_year)
        total_assets_prev = get_val(bs, "Total Assets", prev_year)
        net_income = get_val(fin, "Net Income", cur_year)

        op_cash_flow = get_val(cf, "Operating Cash Flow", cur_year)
        if op_cash_flow == 0:
            op_cash_flow = get_val(cf, "Total Cash From Operating Activities", cur_year)

        long_term_debt_cur = get_val(bs, "Long Term Debt", cur_year)
        long_term_debt_prev = get_val(bs, "Long Term Debt", prev_year)

        current_assets_cur = get_val(bs, "Current Assets", cur_year)
        current_liab_cur = get_val(bs, "Current Liabilities", cur_year)
        current_ratio_cur = current_assets_cur / current_liab_cur if current_liab_cur else 0

        current_assets_prev = get_val(bs, "Current Assets", prev_year)
        current_liab_prev = get_val(bs, "Current Liabilities", prev_year)
        current_ratio_prev = current_assets_prev / current_liab_prev if current_liab_prev else 0

        shares_cur = get_val(bs, "Share Issued", cur_year)
        shares_prev = get_val(bs, "Share Issued", prev_year)

        gross_profit_cur = get_val(fin, "Gross Profit", cur_year)
        revenue_cur = get_val(fin, "Total Revenue", cur_year)
        gross_margin_cur = gross_profit_cur / revenue_cur if revenue_cur else 0

        gross_profit_prev = get_val(fin, "Gross Profit", prev_year)
        revenue_prev = get_val(fin, "Total Revenue", prev_year)
        gross_margin_prev = gross_profit_prev / revenue_prev if revenue_prev else 0

        asset_turnover_cur = revenue_cur / total_assets_cur if total_assets_cur else 0
        asset_turnover_prev = revenue_prev / total_assets_prev if total_assets_prev else 0

        roa_cur = net_income / total_assets_cur if total_assets_cur else 0
        roa_prev = get_val(fin, "Net Income", prev_year) / total_assets_prev if total_assets_prev else 0

        if net_income > 0: score += 1
        if op_cash_flow > 0: score += 1
        if roa_cur > roa_prev: score += 1
        if op_cash_flow > net_income: score += 1
        if long_term_debt_cur < long_term_debt_prev: score += 1
        if current_ratio_cur > current_ratio_prev: score += 1
        if shares_cur <= shares_prev: score += 1
        if gross_margin_cur > gross_margin_prev: score += 1
        if asset_turnover_cur > asset_turnover_prev: score += 1
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        logger.warning("Piotroski score calculation failed: %s", exc, exc_info=True)
    return score


def calculate_magic_formula_metrics(info, fin, bs):
    try:
        if fin is None or fin.empty or len(fin.columns) == 0:
            return 0, 0
        cols = sorted(fin.columns, reverse=True)
        cur_year = cols[0]
        if "EBIT" in fin.index:
            ebit = fin.loc["EBIT", cur_year]
        elif "Ebit" in fin.index:
            ebit = fin.loc["Ebit", cur_year]
        elif "Operating Income" in fin.index:
            ebit = fin.loc["Operating Income", cur_year]
        else:
            ebit = info.get("ebitda", 0)

        enterprise_value = info.get("enterpriseValue", 0)
        earnings_yield = (ebit / enterprise_value) * 100 if enterprise_value > 0 else 0

        if bs is not None and not bs.empty:
            total_assets = bs.loc["Total Assets", cur_year] if "Total Assets" in bs.index else 0
            current_liab = bs.loc["Current Liabilities", cur_year] if "Current Liabilities" in bs.index else 0
        else:
            total_assets = current_liab = 0

        capital_employed = total_assets - current_liab
        roce = (ebit / capital_employed) * 100 if capital_employed > 0 else 0

        return round(earnings_yield, 2), round(roce, 2)
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        logger.warning("Magic formula calculation failed: %s", exc, exc_info=True)
        return 0, 0


def calculate_intrinsic_value(info):
    try:
        eps = info.get("trailingEps", 0) or 0
        bvps = info.get("bookValue", 0) or 0
        if eps > 0 and bvps > 0:
            return round(np.sqrt(22.5 * eps * bvps), 2)
    except (TypeError, ValueError, AttributeError) as exc:
        logger.warning("Intrinsic value calculation failed: %s", exc, exc_info=True)
    return 0


def analyze_ticker(ticker):
    print(f"Analyzing {ticker}...", end="")
    info, fin, bs, cf = get_financial_data(ticker)
    if info is None:
        print(" Failed.")
        return None

    def safe_float(val):
        try:
            return float(val) if val is not None else 0
        except (TypeError, ValueError):
            return 0

    price = safe_float(info.get("currentPrice", info.get("regularMarketPrice", 0)))
    pe = safe_float(info.get("trailingPE", 0))
    peg = safe_float(info.get("pegRatio", 0))
    roe = safe_float(info.get("returnOnEquity", 0))
    if roe:
        roe = round(roe * 100, 2)
    debt_equity = safe_float(info.get("debtToEquity", 0))
    if debt_equity:
        debt_equity = round(debt_equity / 100, 2)

    f_score = calculate_piotroski_f_score(info, fin, bs, cf)
    ey, roce = calculate_magic_formula_metrics(info, fin, bs)
    graham_num = calculate_intrinsic_value(info)

    rev_growth = safe_float(info.get("revenueGrowth", 0))
    if rev_growth:
        rev_growth = round(rev_growth * 100, 2)
    earn_growth = safe_float(info.get("earningsGrowth", 0))
    if earn_growth:
        earn_growth = round(earn_growth * 100, 2)

    if peg == 0 and pe > 0 and earn_growth > 0:
        try:
            peg = round(pe / earn_growth, 2)
        except (TypeError, ValueError, ZeroDivisionError) as exc:
            logger.warning("PEG calculation failed for %s: %s", ticker, exc, exc_info=True)

    print(" Done.")

    return {
        "Ticker": ticker,
        "Price": price,
        "Piotroski Score": f_score,
        "ROCE %": roce,
        "Earnings Yield %": ey,
        "ROE %": roe,
        "PEG": peg,
        "D/E Ratio": debt_equity,
        "Rev Growth %": rev_growth,
        "Earn Growth %": earn_growth,
        "Graham Num": graham_num,
        "P/E": pe,
    }


def main():
    # Skip if a fundamental report was already generated recently (the
    # underlying data changes at most quarterly; monthly rebalance is standard).
    now = datetime.datetime.now()
    existing = glob.glob(os.path.join(output_path(""), "*_Fundamental_Screen.csv"))
    if existing:
        latest_file = max(existing)
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(latest_file))
            age_days = (now - mtime).days
            if age_days < FUNDAMENTAL_SKIP_DAYS:
                print(
                    f"[skip] Fundamental screen already run {age_days}d ago "
                    f"({os.path.basename(latest_file)}). "
                    f"Skipping to avoid unnecessary Yahoo Finance calls. "
                    f"Use --mode fundamental after {FUNDAMENTAL_SKIP_DAYS} days, "
                    f"or delete/rename the existing report to force a re-run."
                )
                return
        except (OSError, ValueError):
            pass  # If we can't read the mtime, proceed with the run.

    ticker_file = sys.argv[1] if len(sys.argv) > 1 else "tickers.txt"
    if not os.path.exists(ticker_file):
        print(f"{ticker_file} not found.")
        return

    with open(ticker_file, "r", encoding="utf-8") as f:
        tickers = [t.strip() for t in f if t.strip()]

    print(f"Starting Fundamental Scan on {len(tickers)} stocks.")
    results = []
    for t in tickers:
        data = analyze_ticker(t)
        if data:
            results.append(data)

    df = pd.DataFrame(results)
    if df.empty:
        print("No results generated.")
        return

    cols = ["Ticker", "Price", "Piotroski Score", "ROCE %", "Earnings Yield %",
            "ROE %", "PEG", "D/E Ratio", "Rev Growth %", "Earn Growth %",
            "Graham Num", "P/E"]
    for c in cols:
        if c not in df.columns:
            df[c] = 0
    df = df[cols]

    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    csv_name = output_path(f"{today_str}_Fundamental_Screen.csv")
    df.to_csv(csv_name, index=False)
    print(f"\nSaved results to {csv_name}")


if __name__ == "__main__":
    main()