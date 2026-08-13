# TradePulse Refactoring Specification: System & Algorithmic Hardening

**Document Objective:** This specification outlines mandatory architectural, pipeline, and code-level remediations required to stabilize the TradePulse application. The directives below focus exclusively on resolving the critical flaws identified in the system review, prioritizing data integrity, algorithmic accuracy, and execution robustness.

---

## 1. Architectural & Pipeline Remediation Directives

### 1.1 State Management & Transactional Integrity
* **Target:** `src.core.database_manager.StockDatabase`
* **Current Flaw:** The pipeline uses a global `db_status.txt` guard that lacks transactional semantics, causing false positives on update completions during partial failures.
* **Resolution Directive:**
* Deprecate `db_status.txt`.
* Implement an atomic state-tracking mechanism. Use a lightweight SQLite metadata database or a JSON-based manifest file that records the exact `last_updated` timestamp *per ticker*.
* The update state must only commit upon successful validation and disk write of the individual ticker's CSV cache.
* **Status: PARTIALLY IMPLEMENTED (2026-08-12).** The JSON manifest (`db_status.json`) records `last_updated` per ticker and is written atomically via `tempfile.mkstemp` + `os.replace`. The manifest is only committed after the CSV cache write succeeds.
* **Additional fix (2026-08-12): end-exclusive date bug.** Incremental fetches previously passed `end = today`, but yfinance's `history(start=, end=)` treats `end` as **exclusive**, so `start=end=today` returned nothing and today's bar was never appended — yet the manifest was still marked `last_updated: today`, permanently skipping the ticker. Fixed by passing `end = today + 1 day` so today's bar is included. Verified: `RELIANCE.NS`/`INFY.NS`/`TCS.NS` now end on today's date (251 rows vs 250).



### 1.2 Fundamental Data Caching

* **Target:** `src.scanners.fundamental_scanner` and `src.core`
* **Current Flaw:** The cache path (`data/fundamental_cache/{TICKER}_{YYYY-MM-DD}`) is calculated, but no I/O operations are implemented, bypassing the caching layer entirely.
* **Resolution Directive:**
* Implement read/write logic for fundamental data.
* Serialize the returned DataFrames (`info`, `financials`, `balance_sheet`, `cashflow`) to disk using a fast, typed format (e.g., Parquet) at the computed cache path.
* Ensure subsequent runs on the same date bypass the `safe_fetch_ticker_financials()` network call if the cache files exist and are valid.



### 1.3 Data Shape Normalization

* **Target:** `src.core.yfinance_utilsR.fetch_price_history`
* **Current Flaw:** Inconsistent return schemas (MultiIndex for batch, flat DataFrame for single ticker) shift the burden of data cleaning to downstream callers.
* **Resolution Directive:**
* Enforce a strict API contract: `fetch_price_history` must *always* return a standard, flat `pandas.DataFrame` with a consistent `DatetimeIndex`.
* If a batch download executes, the function must internally melt/flatten the MultiIndex before returning the payload to the orchestrator or scanners.
* **Status: IMPLEMENTED (2026-08-12).** `_normalize_history_df()` now:
  * Coerces the index to a `DatetimeIndex` and drops NaT rows for both single and batch results.
  * For **single** tickers, flattens any MultiIndex to the price level (flat DataFrame).
  * For **batch** downloads, **preserves** the `(Price, Ticker)` MultiIndex so callers can do `df["Close"][ticker]` — this fixes the previous `KeyError: '^NSEI'` in `sector_rotation.py` caused by discarding the ticker level.
  * Returns an empty DataFrame for `None`/delisted symbols instead of raising `AttributeError`.



### 1.4 Execution Environment Hardening

* **Target:** `scripts/force_update_db.py` and overall project structure
* **Current Flaw:** Standalone scripts fail due to `sys.path` dependency issues, highlighting brittle module resolution.
* **Resolution Directive:**
* Remove all `sys.path.append()` hacks from the codebase.
* Introduce a `pyproject.toml` or `setup.py` at the project root to allow the application to be installed in editable mode (`pip install -e .`).
* Ensure all intra-project imports use absolute module paths (e.g., `from src.core.config import ...`).



---

## 2. Code-Level & Algorithmic Remediation Directives

### 2.1 API Contract & Argument Sanitization

* **Target:** `src.core.yfinance_utilsR.fetch_price_history`
* **Current Flaw:** Batch-specific arguments (like `group_by`) are blindly forwarded to `Ticker.history()`, causing runtime exceptions and retry-loop exhaustion.
* **Resolution Directive:**
* Implement a `**kwargs` sanitizer.
* Before invoking `Ticker.history()` for a single ticker, explicitly `pop()` or filter out any arguments that belong exclusively to the `yfinance.download` batch API.
* **Status: IMPLEMENTED (2026-08-12).** `_sanitize_history_kwargs()` now strips only `group_by` (the sole batch-only kwarg) before calling `Ticker.history()`. `auto_adjust`, `actions`, and `adj` are **forwarded** because they are valid for `Ticker.history()` — previously they were wrongly stripped, silently corrupting `database_manager.py`'s `auto_adjust=False` requests.



### 2.2 Strict Type Checking for Batch Detection

* **Target:** `src.core.yfinance_utilsR.fetch_price_history`
* **Current Flaw:** Detecting batch requests via string inspection (searching for commas/spaces) is highly brittle and error-prone.
* **Resolution Directive:**
* Replace string heuristics with strict Python type checking.
* Logic: If `isinstance(ticker_symbol, (list, tuple, set))` or if the input is a string that explicitly contains a predefined delimiter (after stripping whitespace), split into a list. Otherwise, treat it strictly as a single ticker request.
* **Status: IMPLEMENTED (2026-08-12).** `_is_batch_symbol()` now uses strict type checking for `list`/`tuple`/`set`/`frozenset`, and only falls back to comma/space heuristics for strings. A single ticker string (no comma, no multi-token whitespace) is treated strictly as a single request.



### 2.3 Strict Exception Handling & Telemetry

* **Target:** Global Codebase (specifically `yfinance_utilsR.py` and scanners)
* **Current Flaw:** Pervasive use of `except Exception: pass` masks tracebacks and critical failures.
* **Resolution Directive:**
* Eradicate all bare `except` blocks.
* Catch only specific, expected exceptions (e.g., `TimeoutError`, `requests.exceptions.HTTPError`, `KeyError`).
* Integrate Python's standard `logging` library. All caught exceptions must be logged with `logger.warning()` or `logger.error(..., exc_info=True)` to preserve the stack trace without halting the subprocess abruptly.
* **Status: IMPLEMENTED (2026-08-12) in `yfinance_utilsR.py`.** `fetch_price_history` catches specific exceptions (`TimeoutError`, `requests.exceptions.RequestException`, `ValueError`, `KeyError`, `OSError`) and logs them with `logger.warning(..., exc_info=True)`; unexpected errors use `logger.error(..., exc_info=True)`. `safe_fetch_ticker_financials` now uses the shared `logger` (replacing `print`) and logs with `exc_info=True`. No bare `except: pass` remains in this module.



### 2.4 Zigzag Algorithmic Accuracy

* **Target:** `src.core.indicators.calculate_zigzag`
* **Current Flaw:** The initial pivot arbitrarily anchors to `dates[0]` and the very first price points, corrupting the temporal alignment of subsequent pivots.
* **Resolution Directive:**
* Refactor the initialization logic.
* The algorithm must scan a dynamic forward-looking window from index 0 to definitively identify the first true local maxima or minima based on the required percentage deviation, rather than hardcoding the 0-th index as a guaranteed pivot.



### 2.5 Quantitative Metric Validation (Sentinel Eradication)

* **Target:** `src.scanners.swing_scanner.compute_swing_score`
* **Current Flaw:** The use of arbitrary sentinels (e.g., `999.0`) for invalid or negative `swing_low`s skews composite score calculations and generates false trade signals.
* **Resolution Directive:**
* Remove all `999.0` sentinel fallback logic.
* If an upstream pivot detection fails or returns an invalid value (e.g., `swing_low <= 0`), the function must explicitly return `np.nan` for the respective metrics.
* Update the composite scoring logic to gracefully ignore or heavily penalize rows containing `NaN` inputs, preventing flawed tickers from surfacing in the final `Outputs/` reports.