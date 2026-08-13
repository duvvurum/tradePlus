# TradePulse

A modular NSE (Indian equities) trading analytics platform. Pulls price and fundamental data from Yahoo Finance, builds cached per-ticker datasets, runs technical and fundamental scanners, and writes dated CSV / HTML / Excel reports plus a Streamlit dashboard for review.

> Project is packaged with `pyproject.toml` and uses a `src/` layout. Current path is `F:\Trading\TradePulse\`.

---

## Current capabilities

- Incremental per-ticker price caching with `data/strategy_db/db_status.json` and atomic CSV writes
- Robust Yahoo Finance fetch helpers for batch/single symbol history normalization and flat DataFrame output
- Persistent per-ticker fundamental caching in Parquet format under `data/fundamental_cache/`
- Shared indicator library for EMA, SMA, RSI, ADX, zigzag pivots, weekly trend, Dow confirmations, and swing scoring
- Central orchestration with `scripts/run_all.py`
- Package-style imports from `src/` without `sys.path` hacks
- Streamlit dashboard support in `src/ui/dashboard.py`

---

## Dependencies

The package metadata in `pyproject.toml` defines runtime requirements:

- `yfinance==0.2.66`
- `pandas==2.3.3`
- `numpy==2.3.5`
- `plotly==6.5.0`
- `openpyxl==3.1.5`
- `xlsxwriter==3.2.9`
- `streamlit>=1.39,<2.0`
- `pyarrow>=15.0.0`

> Note: this `numpy` pin may conflict with older local packages such as `numba`, `scipy`, or `vectorbt`.

---

## Implementation highlights

- `src/core/database_manager.py`
  - per-ticker CSV cache and JSON manifest (`db_status.json`)
  - atomic writes for cache and manifest updates
  - incremental refresh support per ticker
  - **end-exclusive fix**: yfinance's `history(start=, end=)` treats `end` as exclusive, so incremental fetches pass `end = today + 1 day` to include today's bar

- `src/core/yfinance_utilsR.py`
  - batch symbol detection via strict type checking (list/tuple/set) plus comma/space heuristics
  - **MultiIndex preservation for batch downloads** — keeps the `(Price, Ticker)` index so callers can do `df["Close"][ticker]`; single-ticker results are flattened to a flat `DatetimeIndex` DataFrame
  - `None`/empty-safe normalization (delisted symbols return an empty DataFrame instead of crashing)
  - `auto_adjust`/`actions`/`adj` are forwarded to `Ticker.history()` (only `group_by` is stripped as batch-only)
  - guarded fetch retries with exponential backoff and timeout support
  - `safe_fetch_ticker_financials` uses the shared logger, guards `None` returns, and falls back to quarterly statements

- `src/scanners/fundamental_scanner.py`
  - per-symbol Parquet cache for `info`, `financials`, `balance_sheet`, and `cashflow`
  - cache validation before reuse to reduce repeated API calls

- `src/core/indicators.py`
  - corrected zigzag pivot initialization and pivot detection logic
  - `compute_swing_score()` avoids sentinel fallback values and returns NaN-safe scores

- `scripts/run_all.py`
  - central orchestrator for scanner stages and report generation
  - replaces legacy command wrappers with package imports

- `src/core/logging_helper.py`
  - shared logger configuration for consistent runtime diagnostics

---

## Architecture

```
                 ┌─────────────────────────────────────────────┐
                 │  tickers.txt  (master list, ~2,400 NSE .NS) │
                 └────────────────┬────────────────────────────┘
                                  │
                ┌─────────────────▼──────────────────────┐
                │     scripts/run_all.py  (orchestrator)  │
                │     --mode full | swing | ema |        │
                │     advanced | fundamental | sector |  │
                │     master                              │
                └─────────────────┬──────────────────────┘
                                  │  runs each as a subprocess
        ┌────────────┬────────────┼────────────┬───────────────┐
        ▼            ▼            ▼            ▼               ▼
  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐
  │ Advanced │ │  Swing   │ │   EMA    │ │   Funda  │ │     Sector     │
  │  Swing   │ │ Scanner  │ │ Cross    │ │ -mentals │ │   Rotation     │
  │ Scanner  │ │ Scanner  │ │ Scanner  │ │ Scanner  │ │    Scanner     │
  └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘ └────────┬───────┘
       │            │            │            │                │
       │            │            │            │                │
       ▼            ▼            ▼            ▼                ▼
  ┌─────────────────────────────────────────────────────────────────┐
  │                       Outputs/ (dated)                          │
  │   swing_trading_results_YYYY-MM-DD.{csv,html}                   │
  │   EMA_Crossover_Results_YYYY-MM-DD.xlsx                         │
  │   Strategy_Screen_Results_YYYY-MM-DD.xlsx                       │
  │   YYYY-MM-DD_Fundamental_Screen.csv                             │
  │   sector_rotation_report_YYYY-MM-DD.html                        │
  │   sector_rotation_stocks_YYYY-MM-DD.xlsx                        │
  │   master_screen_YYYY-MM-DD.csv                                 │
  └─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
                ┌─────────────────────────────────────┐
                │       src/analytics/master_screen   │
                │   joins swing + fundamentals +      │
                │   sector quadrant, ranks 0-100      │
                └──────────────────┬──────────────────┘
                                   │
                                   ▼
                ┌─────────────────────────────────────┐
                │       src/ui/dashboard.py           │
                │   7-page Streamlit dashboard        │
                │   - Overview                        │
                │   - Today's Swing Watchlist         │
                │   - Master Screen                   │
                │   - Sector Rotation                 │
                │   - Fundamentals                    │
                │   - Advanced Strategies             │
                │   - Historical Browser              │
                └─────────────────────────────────────┘

   Shared infrastructure used by every scanner (one source of truth):

   ┌──────────────────────────┐  ┌──────────────────────────┐  ┌────────────────────────────────┐
   │   src/core/config.py     │  │  src/core/indicators.py  │  │ src/core/database_manager.py   │
   │   shared paths, ticker   │  │  EMA, SMA, RSI, ADX,     │  │ per-ticker CSV cache,          │
   │   universe, constants    │  │  zigzag, weekly trend,   │  │ manifest state, atomic writes, │
   │                          │  │  Dow uptrend,            │  │ incremental refresh             │
   │                          │  │  compute_swing_score     │  │                                │
   └──────────────────────────┘  └──────────────────────────┘  └────────────────────────────────┘
```

---

## Project layout

```
F:\Trading\TradePulse\
├── src\
│   ├── core\
│   │   ├── config.py            shared paths, ticker universe, constants
│   │   ├── logging_helper.py    centralized logger configuration
│   │   ├── outputs_helper.py    routes reports to Outputs/
│   │   ├── database_manager.py  per-ticker CSV cache + manifest state
│   │   ├── yfinance_utilsR.py   normalized Yahoo Finance history + fundamentals helpers
│   │   ├── indicators.py        EMA / SMA / RSI / ADX / zigzag / weekly trend / Dow / SwingScore
│   │   └── ssl_setup.py         optional SSL transport setup for data fetches
│   ├── scanners\
│   │   ├── swing_scanner.py             Dow pivots + ADX + RSI + volume + SwingScore → CSV+HTML
│   │   ├── ema_crossover_scanner.py     Fresh EMA(9)/EMA(20) cross + Vol + RSI → XLSX
│   │   ├── advanced_swing_scanner.py    4 strategies in one Excel (Volume Breakout, Pullback, MA Cross, 50EMA Surge)
│   │   ├── fundamental_scanner.py       Piotroski F-Score, Magic Formula, Graham, PEG, growth → CSV
│   │   ├── sector_rotation.py           RRG quadrants (sectors + per stock) → HTML + XLSX
│   │   └── __init__.py
│   ├── analytics\
│   │   └── master_screen.py             Cross-strategy join + 0-100 master score → CSV
│   └── ui\
│       └── dashboard.py                 Streamlit dashboard
├── scripts\
│   ├── run_all.py                       Orchestrator (replaces 3 separate .bat calls)
│   ├── force_update_db.py               Force refresh local CSV cache
│   ├── check_yfinance_data.py           Diagnostic: inspect yfinance fields
│   ├── test_sectors.py                  Diagnostic: confirm sector ticker availability
│   └── __init__.py
├── data\                               (gitignored — auto-populated)
│   ├── strategy_db\                     per-ticker daily CSV cache
│   ├── fundamental_cache\               per-ticker fundamental cache
│   └── sector_db\                       sector index cache
├── Outputs\                            (gitignored — dated reports land here)
├── tickers.txt                          master ticker list
├── requirements.txt                     runtime dependencies
├── pyproject.toml                      editable packaging metadata
├── .env.example                         environment variable template
├── .gitignore
├── TradePulse.code-workspace
├── Run_Swing_Scanner.bat                → orchestrator --mode swing
├── Run_Advanced_Swing_Scanner.bat       → orchestrator --mode advanced
└── Run_App_Dashboard.bat                → streamlit run src/ui/dashboard.py
```

---

## Installation

```bash
# 1. Create & activate a virtual environment (if you don't already have .venv)
python -m venv .venv
.venv\Scripts\activate          # Windows

# 2. Install runtime dependencies
pip install -r requirements.txt

# 3. (Optional) Configure environment overrides
copy .env.example .env         # Windows
# cp .env.example .env         # macOS / Linux
```

> The project ships with a populated `data/strategy_db/` cache (2,368 tickers) so the first scanner run after install can analyze the universe without re-fetching anything.

---

## Daily workflow

```bash
# Run everything (refresh cache + all scanners + master screen)
python scripts/run_all.py --mode full

# Just one stage
python scripts/run_all.py --mode swing
python scripts/run_all.py --mode master

# Open the dashboard
streamlit run src/ui/dashboard.py
```

Or double-click the launchers:
- `Run_Swing_Scanner.bat` → swing scanner only
- `Run_Advanced_Swing_Scanner.bat` → 4-strategy Excel
- `Run_App_Dashboard.bat` → Streamlit dashboard

---

## How the swing score works

`src/core/indicators.py:compute_swing_score(row)` produces a 0-100 score and a hard gate:

| Component | Weight | What it measures |
|---|---|---|
| **Trend** | 30% | Weekly uptrend + ADX 25-40 sweet spot + Dow-theory HH+HL confirmation |
| **RSI** | 25% | Sweet spot 50-60; penalises overbought (>70) and absent momentum (<45) |
| **Volume** | 25% | ≥1.2× average = breakout confirmation; ≥2× = strong surge |
| **S/R proximity** | 20% | Price near swing low (entry zone) + ≥15% upside to swing high (≥1:3 R:R) |

The **Gate** flag requires all four: weekly uptrend, RSI in 45-75, ADX in 20-60, volume ≥1.2×, price ≤ swing_low × 1.07, and ≥12% upside. Only ticker rows where `Gate = True` should be considered for action.

The **Master Screen** adds two more lenses on top: Piotroski F-Score ≥ 7 (quality), and a Leading/Improving sector quadrant (relative strength).

---

## Environment variables

All optional — see `.env.example` for documentation. Yahoo Finance needs no API key today; the `.env.example` file documents the hooks for future paid data providers (Alpha Vantage, Polygon, etc.).

---

## Data directories

| Directory | Source | Purpose |
|---|---|---|
| `data/strategy_db/` | `StockDatabase` (cache) | Per-ticker daily CSVs, refreshed once per day |
| `data/fundamental_cache/` | `fundamental_scanner.py` | Per-ticker fundamental snapshots |
| `data/sector_db/` | `sector_rotation.py` | Reserved — sector data is currently fetched live |
| `Outputs/` | every scanner | Dated CSV / HTML / XLSX reports |

These are gitignored. Delete them to force a full re-fetch.

---

## Sibling projects

This project used to share a workspace with three siblings. After the August 2026 rename, the layout is:

```
F:\Trading\
├── TradePulse\        ← this project (was F:\MyScreen\)
├── ShortTermInv\      ← separate Streamlit-based analysis project
├── ReturnCalculator\  ← separate Flask return-calc utility
└── README.md          ← workspace overview
```

`ShortTermInv\` and `ReturnCalculator\` are independent codebases with their own setups. `Backtesting\` (planned follow-up work) lives inside this project at `src/backtesting/` when you start it.

---

## Next steps (planned)

- **Backtesting framework** — measure historical hit rate of the SwingScore + Master Gate model
- **Scheduled refresh** — Task Scheduler entrypoint to run `scripts/run_all.py --mode full` nightly
- **Notification layer** — email / Telegram alert when a new Gate-passing ticker appears

---

## License

Personal use.