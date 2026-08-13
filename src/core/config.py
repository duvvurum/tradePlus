"""Central configuration for the TradePulse project.

Single source of truth for paths, the master ticker list, sector
benchmarks, and shared constants. All scanners and the dashboard
import from this module rather than hardcoding values.
"""

import os

# --- Paths ---
# PROJECT_ROOT points at the directory that contains src/, scripts/, data/, Outputs/.
# We resolve from this file so config works regardless of where Python was invoked.
_HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
SRC_ROOT = os.path.join(PROJECT_ROOT, "src")
SCRIPTS_ROOT = os.path.join(PROJECT_ROOT, "scripts")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "Outputs")
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
DATA_STRATEGY_DB = os.path.join(DATA_DIR, "strategy_db")
DATA_FUNDAMENTAL_CACHE = os.path.join(DATA_DIR, "fundamental_cache")
DATA_SECTOR_DB = os.path.join(DATA_DIR, "sector_db")
TICKERS_FILE = os.path.join(PROJECT_ROOT, "tickers.txt")

for _d in (OUTPUT_DIR, DATA_DIR, DATA_STRATEGY_DB, DATA_FUNDAMENTAL_CACHE, DATA_SECTOR_DB):
    os.makedirs(_d, exist_ok=True)


# --- Master ticker list ---
def load_tickers(filename=None):
    """Read the master ticker list, returning a list of stripped non-empty lines.

    Pass an absolute path to override the default location.
    """
    path = filename or TICKERS_FILE
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


# --- Sector / Benchmark universe (used by sector_rotation.py and the dashboard) ---
BENCHMARK = "^NSEI"  # Nifty 50

SECTORS = {
    "Auto":      "^CNXAUTO",
    "Bank":      "^NSEBANK",
    "Energy":    "^CNXENERGY",
    "FMCG":      "^CNXFMCG",
    "IT":        "^CNXIT",
    "Media":     "^CNXMEDIA",
    "Metal":     "^CNXMETAL",
    "Pharma":    "^CNXPHARMA",
    "PSU Bank":  "^CNXPSUBANK",
    "Realty":    "^CNXREALTY",
    "Infra":     "^CNXINFRA",
    "Finance":   "^CNXFIN",
}


# --- Scanner-level defaults (override per-scanner if you need different windows) ---
DEFAULT_RSI_PERIOD = 14
DEFAULT_ADX_PERIOD = 14
DEFAULT_LOOKBACK_WEEKS = 52
DEFAULT_RRG_WINDOW = 14
DEFAULT_RRG_MOMENTUM_WINDOW = 5