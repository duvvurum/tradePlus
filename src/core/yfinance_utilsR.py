"""Robust yfinance wrapper utilities.

Provides:

- ``fetch_price_history``: single or batch historical price fetches with
  retries, exponential backoff, and correct MultiIndex handling.
- ``safe_fetch_ticker_financials``: financial statement fetches with
  quarterly fallbacks and None-safety.
"""

import time
from typing import Any

import pandas as pd
import requests
import yfinance as yf

from .logging_helper import logger


def _is_batch_symbol(symbol: Any) -> bool:
    """Return True if ``symbol`` represents a batch of tickers."""
    if isinstance(symbol, (list, tuple, set, frozenset)):
        return True
    if isinstance(symbol, str):
        stripped = symbol.strip()
        if "," in stripped:
            return True
        # A single ticker never contains a space; multiple tickers
        # separated by whitespace do.
        return " " in stripped and len(stripped.split()) > 1
    return False


def _normalize_history_df(df, is_batch: bool) -> pd.DataFrame:
    """Normalize a yfinance history result into a clean DataFrame.

    - Coerce the index to a DatetimeIndex and drop rows with NaT index values.
    - For batch downloads, keep the (Price, Ticker) MultiIndex intact so
      callers can do ``df["Close"][ticker]``.
    - For single tickers, flatten any stray MultiIndex to the price level.
    """
    if df is None or not isinstance(df, pd.DataFrame):
        return pd.DataFrame()

    if df.empty:
        return df

    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.to_datetime(df.index, errors="coerce")
    df = df.loc[~df.index.isna()]

    if is_batch:
        # Keep the (Price, Ticker) MultiIndex so callers can select
        # df["Close"] -> DataFrame indexed by ticker.
        return df

    # Single ticker: flatten any MultiIndex to the price level.
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = df.columns.get_level_values(0)
    return df


def fetch_price_history(
    ticker_symbol,
    period: str = "1y",
    interval: str = "1d",
    start: str = None,
    end: str = None,
    retries: int = 3,
    delay: float = 1.0,
    **kwargs,
) -> pd.DataFrame:
    """Fetch historical price data using yfinance.

    Accepts either a single ticker string or an iterable/list of tickers. Any
    extra keyword arguments are forwarded to yfinance (e.g. ``auto_adjust``,
    ``group_by``, ``timeout``, etc.).

    Returns an empty DataFrame if all attempts fail.
    """
    def _sanitize_history_kwargs(kwargs):
        # ``group_by`` is only meaningful for yf.download(); Ticker.history()
        # does not accept it.  ``auto_adjust``/``actions``/``adj`` ARE valid
        # for Ticker.history() and must be forwarded so callers like
        # database_manager (auto_adjust=False) get the intended prices.
        single_kwargs = {k: v for k, v in kwargs.items() if k != "group_by"}
        if "group_by" in kwargs:
            logger.info("Removing batch-only kwarg 'group_by' for Ticker.history()")
        return single_kwargs

    is_batch = _is_batch_symbol(ticker_symbol)

    for attempt in range(retries):
        try:
            if is_batch:
                df = yf.download(
                    tickers=ticker_symbol,
                    period=period if not start else None,
                    start=start,
                    end=end,
                    interval=interval,
                    **kwargs,
                )
            else:
                ticker = yf.Ticker(ticker_symbol)
                history_kwargs = _sanitize_history_kwargs(kwargs)
                if start:
                    df = ticker.history(start=start, end=end, interval=interval, **history_kwargs)
                else:
                    df = ticker.history(period=period, interval=interval, **history_kwargs)

            df = _normalize_history_df(df, is_batch)
            if not df.empty:
                return df

            logger.warning(
                "Attempt %d returned no data for %s (period=%s, interval=%s)",
                attempt + 1, ticker_symbol, period, interval,
            )

        except (TimeoutError, requests.exceptions.RequestException, ValueError, KeyError, OSError) as exc:
            logger.warning("Attempt %d failed for %s: %s", attempt + 1, ticker_symbol, exc, exc_info=True)
        except Exception as exc:
            logger.error("Unexpected error fetching price history for %s: %s", ticker_symbol, exc, exc_info=True)

        if attempt < retries - 1:
            # Exponential backoff to reduce the chance of being rate-limited.
            time.sleep(delay * (2 ** attempt))

    logger.error("Failed to fetch price history for %s after %d attempts.", ticker_symbol, retries)
    return pd.DataFrame()


def safe_fetch_ticker_financials(ticker_symbol: str, retries: int = 2, delay: float = 1.0):
    """Fetch ticker financials using native yfinance objects.

    Returns ``(info, financials, balance_sheet, cashflow)``.  Each statement
    falls back to the quarterly variant when the annual one is empty or None.
    Returns ``(None, None, None, None)`` if all attempts fail.
    """
    for attempt in range(retries):
        try:
            ticker = yf.Ticker(ticker_symbol)
            info = ticker.info or {}

            # Fetch financials with quarterly fallbacks.  Guard against
            # None returns (older yfinance versions return None for
            # delisted/invalid symbols).
            fin = ticker.financials
            if fin is None or (isinstance(fin, pd.DataFrame) and fin.empty):
                fin = ticker.quarterly_financials

            bs = ticker.balance_sheet
            if bs is None or (isinstance(bs, pd.DataFrame) and bs.empty):
                bs = ticker.quarterly_balance_sheet

            cf = ticker.cashflow
            if cf is None or (isinstance(cf, pd.DataFrame) and cf.empty):
                cf = ticker.quarterly_cashflow

            return info, fin, bs, cf
        except Exception as exc:
            logger.warning(
                "Financial fetch attempt %d failed for %s: %s",
                attempt + 1, ticker_symbol, exc, exc_info=True,
            )
            if attempt < retries - 1:
                time.sleep(delay * (2 ** attempt))

    logger.error("Failed to fetch financials for %s after %d attempts.", ticker_symbol, retries)
    return None, None, None, None