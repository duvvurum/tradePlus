"""Streamlit dashboard for TradePulse.

Multi-page explorer over the dated CSV/XLSX outputs in Outputs/:
    - Today's Swing Watchlist  (filtered by Gate=True, sorted by Score)
    - Master Screen            (cross-strategy ranked)
    - Sector Rotation          (HTML report embed)
    - Fundamentals             (Piotroski / Magic Formula leaderboard)
    - Advanced Strategies      (4-sheet Excel viewer)
    - Historical Browser       (pick any past dated report)

Run from project root:
    streamlit run src/ui/dashboard.py
"""

import glob
import os
import sys
from datetime import datetime

import pandas as pd
import streamlit as st

# Ensure the project root (parent of `src/`) is on sys.path. `streamlit run`
# adds only the *script's* directory (src/ui) to sys.path, so `import src.*`
# would otherwise fail with ModuleNotFoundError when launched this way.
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.core.config import PROJECT_ROOT
from src.core.outputs_helper import OUTPUT_DIR


# --- Page setup ---

st.set_page_config(
    page_title="TradePulse Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --- Helpers ---

def _latest(pattern):
    files = sorted(glob.glob(pattern), reverse=True)
    return files[0] if files else None


def _list(pattern):
    return sorted(glob.glob(pattern), reverse=True)


@st.cache_data(show_spinner=False)
def load_csv(path):
    return pd.read_csv(path)


@st.cache_data(show_spinner=False)
def load_excel_all(path):
    return pd.read_excel(path, sheet_name=None)


def tradingview_link(symbol):
    symbol = symbol.replace(".NS", "")
    return f"https://www.tradingview.com/chart/?symbol=NSE:{symbol}"


# --- Sidebar navigation ---

PAGES = [
    "🏠 Overview",
    "📈 Today's Swing Watchlist",
    "🎯 Master Screen",
    "🔄 Sector Rotation",
    "💼 Fundamentals",
    "⚙️ Advanced Strategies",
    "🗂️ Historical Browser",
]

page = st.sidebar.radio("Navigate", PAGES)


# --- Page: Overview ---

if page == "🏠 Overview":
    st.title("📊 TradePulse Dashboard")
    st.caption(f"Project root: `{PROJECT_ROOT}`")

    today = datetime.now().strftime("%Y-%m-%d")

    col1, col2, col3, col4 = st.columns(4)

    swing_path = _latest(os.path.join(OUTPUT_DIR, "swing_trading_results_*.csv"))
    master_path = _latest(os.path.join(OUTPUT_DIR, "master_screen_*.csv"))
    fund_path = _latest(os.path.join(OUTPUT_DIR, "*_Fundamental_Screen.csv"))
    sector_path = _latest(os.path.join(OUTPUT_DIR, "sector_rotation_stocks_*.xlsx"))

    with col1:
        st.metric("Swing report", os.path.basename(swing_path) if swing_path else "—")
    with col2:
        st.metric("Master screen", os.path.basename(master_path) if master_path else "—")
    with col3:
        st.metric("Fundamentals", os.path.basename(fund_path) if fund_path else "—")
    with col4:
        st.metric("Sector rotation", os.path.basename(sector_path) if sector_path else "—")

    st.divider()

    if swing_path:
        df = load_csv(swing_path)
        if "Gate" in df.columns:
            watch = df[df["Gate"] == True].head(10)
            st.subheader("Today's Top 10 Watchlist (Gate = True)")
            if watch.empty:
                st.info("No tickers cleared all gates today. Try the swing scanner to refresh.")
            else:
                show = watch[["Ticker", "Score", "RSI", "ADX", "R:R",
                              "Entry", "Stop", "Target"]].copy()
                show["Chart"] = show["Ticker"].apply(tradingview_link)
                st.dataframe(
                    show, use_container_width=True, hide_index=True,
                    column_config={"Chart": st.column_config.LinkColumn("Chart", display_text="Open ↗")},
                )

    st.divider()
    st.markdown(
        """
        ### What is this?
        TradePulse scans NSE tickers every day for high-confidence weekly swing setups.
        Pages on the left let you drill into:
        - the swing watchlist,
        - the cross-strategy *master* screen (technical + fundamental + sector),
        - sector rotation quadrants,
        - fundamentals (Piotroski / Magic Formula),
        - and the four-strategy Excel report.

        ### How to refresh
        From the project root, run:
        ```
        python scripts/run_all.py --mode full
        ```
        """
    )


# --- Page: Today's Swing Watchlist ---

elif page == "📈 Today's Swing Watchlist":
    st.title("📈 Today's Swing Watchlist")

    swing_path = _latest(os.path.join(OUTPUT_DIR, "swing_trading_results_*.csv"))
    if not swing_path:
        st.warning("No swing report found. Run `python scripts/run_all.py --mode swing` first.")
        st.stop()

    st.caption(f"Source: `{os.path.basename(swing_path)}`")
    df = load_csv(swing_path)

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        gate_only = st.checkbox("Show only Gate = True", value=True)
    with col2:
        min_score = st.slider("Min Score", 0, 100, 0)
    with col3:
        min_rr = st.slider("Min R:R", 0.0, 10.0, 0.0, 0.5)
    with col4:
        wk_trend = st.multiselect("Weekly Trend", ["Upward", "Downward"], default=["Upward"])

    view = df.copy()
    if gate_only and "Gate" in view.columns:
        view = view[view["Gate"] == True]
    if "Score" in view.columns:
        view = view[view["Score"] >= min_score]
    if "R:R" in view.columns:
        view = view[view["R:R"].fillna(0) >= min_rr]
    if wk_trend and "Wk Trend" in view.columns:
        view = view[view["Wk Trend"].isin(wk_trend)]

    show_cols = [c for c in [
        "Ticker", "Price", "ADX", "RSI", "Wk Trend", "Range %",
        "Score", "Vol Ratio", "Upside %", "R:R", "Entry", "Stop", "Target", "Chart",
    ] if c in view.columns]
    view = view[show_cols].copy()
    view["Chart"] = view["Ticker"].apply(tradingview_link)

    st.dataframe(
        view, use_container_width=True, hide_index=True,
        column_config={"Chart": st.column_config.LinkColumn("Chart", display_text="Open ↗")},
    )
    st.caption(f"{len(view)} rows shown.")


# --- Page: Master Screen ---

elif page == "🎯 Master Screen":
    st.title("🎯 Master Screen")
    st.caption("Cross-strategy ranking: swing + fundamentals + sector quadrant.")

    master_path = _latest(os.path.join(OUTPUT_DIR, "master_screen_*.csv"))
    if not master_path:
        st.warning("No master screen found. Run `python scripts/run_all.py --mode full` first.")
        st.stop()

    st.caption(f"Source: `{os.path.basename(master_path)}`")
    df = load_csv(master_path)

    col1, col2, col3 = st.columns(3)
    with col1:
        only_gate = st.checkbox("Master Gate only (all 3 lenses)", value=True)
    with col2:
        min_ms = st.slider("Min Master Score", 0, 100, 0)
    with col3:
        quadrant = st.multiselect(
            "Sector quadrant", ["Leading", "Improving", "Weakening", "Lagging"],
            default=["Leading", "Improving"],
        )

    view = df.copy()
    if only_gate and "Master Gate" in view.columns:
        view = view[view["Master Gate"] == True]
    if "Master Score" in view.columns:
        view = view[view["Master Score"] >= min_ms]
    if quadrant and "Sector_Quadrant" in view.columns:
        view = view[view["Sector_Quadrant"].isin(quadrant)]

    show_cols = [c for c in [
        "Ticker", "Master Score", "Master Gate",
        "Score", "Swing_Trend", "Wk Trend", "Range %",
        "Piotroski Score", "ROCE %", "Earnings Yield %", "PEG", "D/E Ratio",
        "Sector_Quadrant", "RS_Ratio", "RS_Momentum",
        "R:R", "Entry", "Stop", "Target",
    ] if c in view.columns]
    st.dataframe(view[show_cols], use_container_width=True, hide_index=True)
    st.caption(f"{len(view)} rows shown.")


# --- Page: Sector Rotation ---

elif page == "🔄 Sector Rotation":
    st.title("🔄 Sector Rotation")

    html_path = _latest(os.path.join(OUTPUT_DIR, "sector_rotation_report_*.html"))
    if not html_path:
        st.warning("No sector rotation report found. Run `python scripts/run_all.py --mode sector` first.")
        st.stop()

    st.caption(f"Source: `{os.path.basename(html_path)}`")
    with open(html_path, "r", encoding="utf-8") as f:
        html = f.read()
    st.components.v1.html(html, height=1400, scrolling=True)


# --- Page: Fundamentals ---

elif page == "💼 Fundamentals":
    st.title("💼 Fundamentals")

    fund_path = _latest(os.path.join(OUTPUT_DIR, "*_Fundamental_Screen.csv"))
    if not fund_path:
        st.warning("No fundamental report found. Run `python scripts/run_all.py --mode fundamental` first.")
        st.stop()

    st.caption(f"Source: `{os.path.basename(fund_path)}`")
    df = load_csv(fund_path)

    col1, col2 = st.columns(2)
    with col1:
        min_piotroski = st.slider("Min Piotroski Score", 0, 9, 7)
    with col2:
        sort_by = st.selectbox("Sort by", ["Piotroski Score", "ROCE %", "Earnings Yield %", "Earn Growth %"])

    view = df.copy()
    if "Piotroski Score" in view.columns:
        view = view[view["Piotroski Score"] >= min_piotroski]
    if sort_by in view.columns:
        view = view.sort_values(by=sort_by, ascending=False)

    st.dataframe(view, use_container_width=True, hide_index=True)
    st.caption(f"{len(view)} rows shown.")


# --- Page: Advanced Strategies ---

elif page == "⚙️ Advanced Strategies":
    st.title("⚙️ Advanced Strategies (4 strategies in one Excel)")

    xlsx_path = _latest(os.path.join(OUTPUT_DIR, "Strategy_Screen_Results_*.xlsx"))
    if not xlsx_path:
        st.warning("No advanced report found. Run `python scripts/run_all.py --mode advanced` first.")
        st.stop()

    st.caption(f"Source: `{os.path.basename(xlsx_path)}`")
    sheets = load_excel_all(xlsx_path)
    tabs = st.tabs(list(sheets.keys()))
    for tab, (name, df) in zip(tabs, sheets.items()):
        with tab:
            st.dataframe(df, use_container_width=True, hide_index=True)


# --- Page: Historical Browser ---

elif page == "🗂️ Historical Browser":
    st.title("🗂️ Historical Browser")

    kind = st.selectbox("Report type", [
        "Swing Trading Results (CSV)",
        "EMA Crossover (XLSX)",
        "Advanced Strategy (XLSX)",
        "Fundamental Screen (CSV)",
        "Master Screen (CSV)",
    ])

    if kind == "Swing Trading Results (CSV)":
        files = _list(os.path.join(OUTPUT_DIR, "swing_trading_results_*.csv"))
    elif kind == "EMA Crossover (XLSX)":
        files = _list(os.path.join(OUTPUT_DIR, "EMA_Crossover_Results_*.xlsx"))
    elif kind == "Advanced Strategy (XLSX)":
        files = _list(os.path.join(OUTPUT_DIR, "Strategy_Screen_Results_*.xlsx"))
    elif kind == "Fundamental Screen (CSV)":
        files = _list(os.path.join(OUTPUT_DIR, "*_Fundamental_Screen.csv"))
    else:
        files = _list(os.path.join(OUTPUT_DIR, "master_screen_*.csv"))

    if not files:
        st.info("No files found for this report type.")
        st.stop()

    pick = st.selectbox("Select a file", [os.path.basename(f) for f in files])
    path = next(f for f in files if os.path.basename(f) == pick)

    if path.endswith(".csv"):
        df = load_csv(path)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        sheets = load_excel_all(path)
        tabs = st.tabs(list(sheets.keys()))
        for tab, (name, df) in zip(tabs, sheets.items()):
            with tab:
                st.dataframe(df, use_container_width=True, hide_index=True)


# --- Footer ---

st.sidebar.divider()
st.sidebar.caption(f"TradePulse · {datetime.now().strftime('%Y-%m-%d %H:%M')}")