# TradePulse

A modular NSE (Indian equities) trading analytics platform. Pulls price and fundamental data from Yahoo Finance, builds cached per-ticker datasets, runs technical and fundamental scanners, and writes dated CSV / HTML / Excel reports plus a Streamlit dashboard for review.

> Project is packaged with `pyproject.toml` and uses a `src/` layout. Current path is `F:\Trading\TradePulse\`.

---

## 📦 Package Metadata

The package metadata in `pyproject.toml` defines runtime requirements:

| Dependency | Version |
|---|---|
| `yfinance` | `0.2.66` |
| `pandas` | `2.3.3` |
| `numpy` | `2.3.5` |
| `plotly` | `6.5.0` |
| `openpyxl` | `3.1.5` |
| `xlsxwriter` | `3.2.9` |
| `streamlit` | `>=1.39,<2.0` |
| `pyarrow` | `>=15.0.0` |

> **Note:** this `numpy` pin may conflict with older local packages such as `numba`, `scipy`, or `vectorbt`.

---

## ✨ Features

| Feature | Description |
|---|---|
| **Incremental per-ticker price caching** | `data/strategy_db/db_status.json` and atomic CSV writes; each ticker fetched at most once per calendar day |
| **Robust Yahoo Finance fetch helpers** | Batch/single symbol history normalization, flat DataFrame output, `None`/empty-safe normalization |
| **Persistent per-ticker fundamental caching** | Parquet format under `data/fundamental_cache/`; cache validation before reuse |
| **Shared indicator library** | EMA, SMA, RSI, ADX, zigzag pivots, weekly trend, Dow confirmations, swing scoring |
| **Central orchestration** | `scripts/run_all.py` — runs each scanner as an isolated subprocess |
| **Package-style imports** | `src.*` imports work without `sys.path` hacks |
| **Streamlit dashboard** | 7-page explorer over dated outputs in `Outputs/` |

---

## 🏗️ Architecture

```mermaid
flowchart TB
    %% Ticker Universe
    subgraph Ticker Universe
        TICKERS[tickers.txt<br/>~2,400 NSE .NS]
    end

    %% Orchestrator
    subgraph Orchestrator [scripts/run_all.py]
        direction LR
        FULL[--mode full<br/>all scanners + master]
        TECH[--mode technical<br/>integrated technical scan]
        FUND[--mode fundamental<br/>Piotroski / Magic Formula]
        SECT[--mode sector<br/>RRG sector rotation]
        MASTER[--mode master<br/>cross-strategy join]
        ALIAS[aliases: swing, advanced, ema]
    end

    %% Scanners (run as subprocesses)
    subgraph Scanners
        direction LR
        ADV[advanced_swing_scanner.py<br/>4 strategies: Volume Breakout, Pullback, MA Crossover, 50 EMA Surge]
        SWING[swing_scanner.py<br/>Dow pivots / ADX / RSI / SwingScore → CSV+HTML]
        EMA[ema_crossover_scanner.py<br/>EMA(9)/EMA(20) cross + Vol + RSI → XLSX]
        FUNDA[fundamental_scanner.py<br/>Piotroski, Magic Formula, Graham, PEG, growth → CSV]
        SECTR[sector_rotation.py<br/>RRG quadrants → HTML + XLSX]
    end

    %% Shared Cache
    subgraph Shared Cache [data/strategy_db/]
        direction LR
        STOCKDB[StockDatabase<br/>per-ticker CSV cache<br/>db_status.json manifest]
    end

    %% Outputs
    subgraph Outputs [Outputs/ (dated reports)]
        direction LR
        SWING_CSV[swing_trading_results_YYYY-MM-DD.csv]
        SWING_HTML[swing_trading_results_YYYY-MM-DD.html]
        EMA_XLSX[EMA_Crossover_Results_YYYY-MM-DD.xlsx]
        TECH_XLSX[Strategy_Screen_Results_YYYY-MM-DD.xlsx<br/>(4 strategy sheets)]
        FUND_CSV[YYYY-MM-DD_Fundamental_Screen.csv]
        SECT_HTML[sector_rotation_report_YYYY-MM-DD.html]
        SECT_XLSX[sector_rotation_stocks_YYYY-MM-DD.xlsx]
        MASTER_CSV[master_screen_YYYY-MM-DD.csv]
    end

    %% Master Screen Analytics
    subgraph Analytics [src/analytics/master_screen.py]
        direction LR
        MS[master_screen.py<br/>joins swing + fundamental + sector,<br/>computes 0-100 master score]
    end

    %% Dashboard
    subgraph Dashboard [src/ui/dashboard.py]
        direction LR
        DASH[Streamlit dashboard<br/>7 pages: Overview, Swing Watchlist,<br/>Master Screen, Sector, Fundamentals,<br/>Advanced Strategies, Historical Browser]
    end

    %% Connections
    TICKERS -->|loads tickers| FULL
    TICKERS -->|loads tickers| TECH
    TICKERS -->|loads tickers| FUND
    TICKERS -->|loads tickers| SECT
    TICKERS -->|loads tickers| MASTER

    FULL -->|subprocess| ADV
    FULL -->|subprocess| SWING
    FULL -->|subprocess| EMA
    FULL -->|subprocess| FUNDA
    FULL -->|subprocess| SECTR

    TECH -->|subprocess| ADV
    TECH -->|reuses cache| SWING
    TECH -->|reuses cache| EMA

    FUNDA -->|subprocess| FUNDA
    SECTR -->|subprocess| SECTR

    ADV -->|reads from| STOCKDB
    SWING -->|reads from| STOCKDB
    EMA -->|reads from| STOCKDB
    FUNDA -->|reads from| data/fundamental_cache/
    SECTR -->|reads from| data/sector_db/

    STOCKDB -->|price data| ADV
    STOCKDB -->|price data| SWING
    STOCKDB -->|price data| EMA

    ADV -->|writes| TECH_XLSX
    SWING -->|writes| SWING_CSV & SWING_HTML
    EMA -->|writes| EMA_XLSX
    FUNDA -->|writes| FUND_CSV
    SECTR -->|writes| SECT_HTML & SECT_XLSX

    MS -->|reads| SWING_CSV
    MS -->|reads| FUND_CSV
    MS -->|reads| SECT_XLSX
    MS -->|writes| MASTER_CSV

    DASH -->|reads latest| SWING_CSV
    DASH -->|reads latest| TECH_XLSX
    DASH -->|reads latest| FUND_CSV
    DASH -->|reads latest| SECT_HTML
    DASH -->|reads latest| SECT_XLSX
    DASH -->|reads latest| MASTER_CSV
```

### Scanner Frequency Standards

| Scanner | Underlying Data Change Frequency | Recommended Skip Window | Rationale |
|---|---|---|---|
| **Technical (integrated)** | Price/volume — daily | N/A (no skip) | Daily signals; cache fetches once per day |
| **Fundamental** | Quarterly financials (10-Q/10-K) | **30 days** (monthly rebalance) | Data changes at most 4×/year; monthly rebalance is the quant industry standard |
| **Sector rotation** | Weekly closes (RRG methodology) | **7 days** (weekly) | RRG RS-Ratio/RS-Momentum is inherently a weekly signal |

---

## 📁 Project Layout

```text
F:\Trading\TradePulse\
├── src/
│   ├── core/
│   │   ├── config.py                shared paths, ticker universe, constants
│   │   ├── logging_helper.py        centralized logger configuration
│   │   ├── outputs_helper.py        routes reports to Outputs/
│   │   ├── database_manager.py      per-ticker CSV cache + manifest state
│   │   ├── yfinance_utilsR.py       normalized Yahoo Finance history + fundamentals helpers
│   │   ├── indicators.py            EMA / SMA / RSI / ADX / zigzag / weekly trend / Dow / SwingScore
│   │   └── ssl_setup.py             optional SSL transport setup for data fetches
│   ├── scanners/
│   │   ├── swing_scanner.py         Dow pivots + ADX + RSI + volume + SwingScore → CSV+HTML
│   │   ├── ema_crossover_scanner.py Fresh EMA(9)/EMA(20) cross + Vol + RSI → XLSX
│   │   ├── advanced_swing_scanner.py 4 strategies in one Excel (Volume Breakout, Pullback, MA Cross, 50EMA Surge)
│   │   ├── fundamental_scanner.py       Piotroski F-Score, Magic Formula, Graham, PEG, growth → CSV
│   │   ├── sector_rotation.py           RRG quadrants (sectors + per stock) → HTML + XLSX
│   │   └── __init__.py
│   ├── analytics/
│   │   └── master_screen.py             Cross-strategy join + 0-100 master score → CSV
│   └── ui/
│       └── dashboard.py                 Streamlit dashboard
├── scripts/
│   ├── run_all.py                       Orchestrator (replaces .bat wrappers)
│   ├── force_update_db.py               Force refresh local CSV cache
│   ├── check_yfinance_data.py           Diagnostic: inspect yfinance fields
│   ├── test_sectors.py                  Diagnostic: confirm sector ticker availability
│   └── __init__.py
├── data/                                (gitignored — auto-populated)
│   ├── strategy_db/                     per-ticker daily CSV cache
│   ├── fundamental_cache/               per-ticker fundamental cache
│   └── sector_db/                       sector index cache
├── Outputs/                             (gitignored — dated reports land here)
├── tickers.txt                           master ticker list
├── requirements.txt                      runtime dependencies
├── pyproject.toml                      editable packaging metadata
├── .env.example                         environment variable template
├── .gitignore
├── TradePulse.code-workspace
├── Run_Technical_Scanner.bat       → orchestrator --mode technical
├── Run_Fundamental_Scanner.bat   → orchestrator --mode fundamental
├── Run_Sector_Rotation.bat       → orchestrator --mode sector
└── Run_App_Dashboard.bat           → streamlit run src/ui/dashboard.py
```

---

## 🛠️ Installation

```bash
# 1. Create & activate a virtual environment (if you don't already have .venv)
python -m venv .venv
.venv\Scripts\activate          # Windows

# 2. Install runtime dependencies
pip install -r requirements.txt

# 3. (Optional) Configure environment overrides
copy .env.example .env          # Windows
# cp .env.example .env         # macOS / Linux
```

> The project ships with a populated `data/strategy_db/` cache (~2,368 tickers) so the first scanner run after install can analyze the universe without re-fetching anything.

---

## 🚀 Daily Workflow

```bash
# Run everything (refresh cache + all scanners + master screen)
python scripts/run_all.py --mode full

# Or run individual stages:
python scripts/run_all.py --mode technical    # integrated technical scan (daily)
python scripts/run_all.py --mode fundamental  # fundamental scan (monthly, skips if < 30 days)
python scripts/run_all.py --mode sector       # sector rotation (weekly, skips if < 7 days)
python scripts/run_all.py --mode master       # cross-strategy master screen

# Open the dashboard
streamlit run src/ui/dashboard.py
```

Or double-click the launchers:

- `Run_Technical_Scanner.bat` → integrated technical scanner only
- `Run_Fundamental_Scanner.bat` → fundamental scanner only
- `Run_Sector_Rotation.bat` → sector rotation scanner only
- `Run_App_Dashboard.bat` → Streamlit dashboard

---

## 📊 How the Swing Score Works

`src/core/indicators.py:compute_swing_score(row)` produces a 0-100 score and a hard gate:

| Component | Weight | What it measures |
|---|---|---|
| **Trend** | 30% | Weekly uptrend + ADX 25-40 sweet spot + Dow-theory HH+HL confirmation |
| **RSI** | 25% | Sweet spot 50-60; penalises overbought (>70) and absent momentum (<45) |
| **Volume** | 25% | ≥1.2× average = breakout confirmation; ≥2× = strong surge |
| **S/R proximity** | 20% | Price near swing low (entry zone) + ≥15% upside to swing high (≥1:3 R:R) |

**The Gate flag** requires all four: weekly uptrend, RSI in 45-75, ADX in 20-60, volume ≥1.2×, price ≤ swing_low × 1.07, and ≥12% upside. Only ticker rows where `Gate = True` should be considered for action.

The **Master Screen** adds two more lenses on top: Piotroski F-Score ≥ 7 (quality), and a Leading/Improving sector quadrant (relative strength).

---

## ⚙️ Environment Variables

All optional — see `.env.example` for documentation. Yahoo Finance needs no API key today; the `.env.example` file documents the hooks for future paid data providers (Alpha Vantage, Polygon, etc.).

---

## 📁 Data Directories

| Directory | Source | Purpose |
|---|---|---|
| `data/strategy_db/` | `StockDatabase` (cache) | Per-ticker daily CSVs, refreshed once per day |
| `data/fundamental_cache/` | `fundamental_scanner.py` | Per-ticker fundamental snapshots |
| `data/sector_db/` | `sector_rotation.py` | Reserved — sector data is currently fetched live |
| `Outputs/` | every scanner | Dated CSV / HTML / XLSX reports |

These are gitignored. Delete them to force a full re-fetch.

---

## 👥 Sibling Projects

This project used to share a workspace with three siblings. After the August 2026 rename, the layout is:

```text
F:\Trading\
├── TradePulse/        ← this project (was F:\MyScreen/)
├── ShortTermInv/      ← separate Streamlit-based analysis project
├── ReturnCalculator/  ← separate Flask return-calc utility
└── README.md          ← workspace overview
```

`ShortTermInv/` and `ReturnCalculator/` are independent codebases with their own setups. `Backtesting/` (planned follow-up work) lives inside this project at `src/backtesting/` when you start it.

---

## 📅 Next Steps (Planned)

- **Backtesting framework** — measure historical hit rate of the SwingScore + Master Gate model
- **Scheduled refresh** — Task Scheduler entrypoint to run `scripts/run_all.py --mode full` nightly
- **Notification layer** — email / Telegram alert when a new Gate-passing ticker appears

---

## 📄 License

Personal use.