"""Local price cache for yfinance data.

Maintains one CSV per ticker under data/strategy_db/ and a per-day
status flag so each ticker is only fetched once per calendar day even
when multiple scanners run in sequence. Designed for incremental
updates: subsequent runs only download new trading days, not the full
history.

The data directory comes from src.core.config so all scanners share
the same cache.
"""

import datetime
import json
import os
import tempfile
import warnings

import pandas as pd

from .config import DATA_STRATEGY_DB
from .logging_helper import logger
from .yfinance_utilsR import fetch_price_history


class StockDatabase:
    def __init__(self, data_dir=None):
        """
        Initialize the database manager.
        data_dir: Directory to store the CSV files. Defaults to the
                  project's shared cache directory.
        """
        self.data_dir = data_dir or DATA_STRATEGY_DB
        os.makedirs(self.data_dir, exist_ok=True)

    def get_ticker_file_path(self, ticker):
        """Return the on-disk cache file path for a given ticker."""
        return os.path.join(self.data_dir, f"{ticker}.csv")

    def get_data(self, ticker):
        """Read a ticker's cached daily CSV and return it as a DataFrame.

        Returns ``None`` if the cache file does not exist or cannot be read.
        The returned frame has a ``DatetimeIndex`` and the standard OHLCV
        columns (``Open``, ``High``, ``Low``, ``Close``, ``Volume``, ...).
        """
        file_path = self.get_ticker_file_path(ticker)
        if not os.path.exists(file_path):
            return None
        try:
            df = pd.read_csv(file_path, index_col=0, parse_dates=True)
            if df.empty:
                return None
            return df
        except Exception as exc:
            logger.warning("Failed to read cached data for %s: %s", ticker, exc, exc_info=True)
            return None

    def get_status_manifest_path(self):
        return os.path.join(self.data_dir, "db_status.json")

    def load_status_manifest(self):
        manifest_path = self.get_status_manifest_path()
        if not os.path.exists(manifest_path):
            return {}
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to load database status manifest: %s", exc, exc_info=True)
            return {}

    def save_status_manifest(self, manifest):
        manifest_path = self.get_status_manifest_path()
        temp_fd, temp_path = tempfile.mkstemp(dir=self.data_dir, prefix="db_status_", suffix=".json")
        try:
            with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, manifest_path)
        except OSError as exc:
            logger.error("Failed to write database status manifest: %s", exc, exc_info=True)
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    def get_ticker_status(self, ticker):
        manifest = self.load_status_manifest()
        return manifest.get(ticker)

    def is_ticker_updated(self, ticker, target_date=None):
        saved = self.get_ticker_status(ticker)
        if not saved:
            return False
        if target_date is None:
            target_date = datetime.datetime.now().strftime("%Y-%m-%d")
        return saved.get("last_updated") == target_date

    def set_ticker_updated(self, ticker, last_updated):
        manifest = self.load_status_manifest()
        manifest[ticker] = {"last_updated": last_updated}
        self.save_status_manifest(manifest)

    def update_database(self, tickers_list):
        """
        Updates the local database for the given list of tickers.
        Fetches missing data incrementally and tracks per-ticker state.
        """
        print(f"Updating database for {len(tickers_list)} tickers in '{self.data_dir}'...")

        warnings.simplefilter(action="ignore", category=FutureWarning)

        for i, ticker in enumerate(tickers_list):
            self._update_single_ticker(ticker)
            if (i + 1) % 10 == 0:
                print(f"Processed {i + 1}/{len(tickers_list)}", end="\r")

        print(f"Processed {len(tickers_list)}/{len(tickers_list)}")

    def _update_single_ticker(self, ticker):
        file_path = self.get_ticker_file_path(ticker)

        start_date = None
        existing_df = None

        if os.path.exists(file_path):
            try:
                existing_df = pd.read_csv(file_path, index_col=0, parse_dates=True)
                if not existing_df.empty:
                    last_date = existing_df.index[-1]
                    start_date = (last_date + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
            except Exception as e:
                print(f"Error reading existing data for {ticker}, will re-fetch all. Error: {e}")

        today_str = datetime.datetime.now().strftime("%Y-%m-%d")

        if self.is_ticker_updated(ticker, target_date=today_str):
            logger.info("Ticker %s is already updated for %s", ticker, today_str)
            return

        # If start_date > today, this ticker is already up to date.
        if start_date and start_date > today_str:
            logger.info("Ticker %s already has data through %s", ticker, last_date)
            self.set_ticker_updated(ticker, today_str)
            return

        # yfinance's history(start=, end=) treats `end` as EXCLUSIVE, so to
        # include today's bar we must pass end = today + 1 day. Otherwise an
        # incremental fetch with start=end=today returns nothing and today's
        # row is never appended to the cache.
        end_date = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%d") if start_date else None

        try:
            new_data = fetch_price_history(
                ticker_symbol=ticker,
                start=start_date,
                end=end_date,
                period="5y" if not start_date else None,
                interval="1d",
                auto_adjust=False,
                back_adjust=False,
                actions=False,
                rounding=False,
                retries=3,
                delay=1,
                timeout=20,
                group_by="column",
            )

            if new_data.empty:
                logger.warning("No new data fetched for %s", ticker)
                return

            if isinstance(new_data.columns, pd.MultiIndex):
                new_data.columns = new_data.columns.get_level_values(0)

            if existing_df is not None and not new_data.empty:
                new_data = new_data[~new_data.index.isin(existing_df.index)]
                combined_df = pd.concat([existing_df, new_data])
            else:
                combined_df = new_data

            temp_path = f"{file_path}.tmp"
            combined_df.to_csv(temp_path)
            if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                os.replace(temp_path, file_path)
                self.set_ticker_updated(ticker, today_str)
            else:
                logger.error("Failed to persist %s: temporary file invalid", ticker)
                if os.path.exists(temp_path):
                    os.remove(temp_path)

        except Exception as exc:
            logger.error("Failed to update %s: %s", ticker, exc, exc_info=True)


if __name__ == "__main__":
    # Standalone usage: refresh the cache from tickers.txt
    from .config import load_tickers

    tickers = load_tickers()
    if not tickers:
        print("tickers.txt not found or empty.")
    else:
        db = StockDatabase()
        db.update_database(tickers)