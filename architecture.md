# TradePulse Architecture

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