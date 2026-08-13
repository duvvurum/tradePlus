"""Shared technical indicators and scoring logic.

Centralizes the math that used to live inside each scanner. Importing
from here keeps the implementations consistent (and lets us fix a
bug once, not five times).

Contents:
    - calculate_ema / calculate_sma
    - calculate_rsi
    - calculate_adx
    - calculate_zigzag
    - calculate_weekly_trend
    - is_dow_uptrend
    - compute_swing_score  (the 0-100 scoring model + gate)
"""

import numpy as np
import pandas as pd


# --- Moving averages ---

def calculate_ema(series, period):
    """Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()


def calculate_sma(series, period):
    """Simple Moving Average."""
    return series.rolling(window=period).mean()


# --- Oscillators ---

def calculate_rsi(series, period=14):
    """Relative Strength Index (Wilder smoothing via simple rolling mean)."""
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).fillna(0)
    loss = (-delta.where(delta < 0, 0)).fillna(0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


# --- Trend strength ---

def calculate_adx(df, period=14):
    """Average Directional Index (trend strength; ignores direction)."""
    df = df.copy()
    df["H-L"] = df["High"] - df["Low"]
    df["H-PC"] = abs(df["High"] - df["Close"].shift(1))
    df["L-PC"] = abs(df["Low"] - df["Close"].shift(1))
    df["TR"] = df[["H-L", "H-PC", "L-PC"]].max(axis=1)

    df["DMplus"] = np.where(
        (df["High"] - df["High"].shift(1)) > (df["Low"].shift(1) - df["Low"]),
        np.maximum(df["High"] - df["High"].shift(1), 0),
        0,
    )
    df["DMminus"] = np.where(
        (df["Low"].shift(1) - df["Low"]) > (df["High"] - df["High"].shift(1)),
        np.maximum(df["Low"].shift(1) - df["Low"], 0),
        0,
    )

    df["TRn"] = df["TR"].rolling(window=period).sum()
    df["DMplusN"] = df["DMplus"].rolling(window=period).sum()
    df["DMminusN"] = df["DMminus"].rolling(window=period).sum()

    df["DIplus"] = 100 * (df["DMplusN"] / df["TRn"])
    df["DIminus"] = 100 * (df["DMminusN"] / df["TRn"])

    df["DX"] = 100 * abs(df["DIplus"] - df["DIminus"]) / (df["DIplus"] + df["DIminus"])
    df["ADX"] = df["DX"].rolling(window=period).mean()

    return df["ADX"]


# --- Pivots ---

def calculate_zigzag(df, threshold=0.03):
    """Calculate ZigZag pivots.

    Returns a list of dicts: {'Date': date, 'Value': price, 'Type': 'High'/'Low'}
    """
    pivots = []
    dates = df.index
    highs = df["High"].values
    lows = df["Low"].values

    if len(dates) < 2:
        return []

    trend = None
    last_pivot_val = None
    last_pivot_idx = 0

    for i in range(1, len(dates)):
        if highs[i] >= lows[last_pivot_idx] * (1 + threshold):
            min_idx = int(np.argmin(lows[: i + 1]))
            last_pivot_idx = min_idx
            last_pivot_val = lows[min_idx]
            pivots.append({"Date": dates[min_idx], "Value": float(last_pivot_val), "Type": "Low"})
            trend = 1
            break
        elif lows[i] <= highs[last_pivot_idx] * (1 - threshold):
            max_idx = int(np.argmax(highs[: i + 1]))
            last_pivot_idx = max_idx
            last_pivot_val = highs[max_idx]
            pivots.append({"Date": dates[max_idx], "Value": float(last_pivot_val), "Type": "High"})
            trend = -1
            break

    if trend is None:
        return []

    for i in range(last_pivot_idx + 1, len(dates)):
        if trend == 1:  # Uptrend
            if highs[i] > last_pivot_val:
                last_pivot_val = highs[i]
                last_pivot_idx = i
            elif lows[i] <= last_pivot_val * (1 - threshold):
                pivots.append({"Date": dates[last_pivot_idx], "Value": float(last_pivot_val), "Type": "High"})
                trend = -1
                last_pivot_val = lows[i]
                last_pivot_idx = i
        else:  # Downtrend
            if lows[i] < last_pivot_val:
                last_pivot_val = lows[i]
                last_pivot_idx = i
            elif highs[i] >= last_pivot_val * (1 + threshold):
                pivots.append({"Date": dates[last_pivot_idx], "Value": float(last_pivot_val), "Type": "Low"})
                trend = 1
                last_pivot_val = highs[i]
                last_pivot_idx = i

    if trend == 1:
        pivots.append({"Date": dates[last_pivot_idx], "Value": float(last_pivot_val), "Type": "High"})
    else:
        pivots.append({"Date": dates[last_pivot_idx], "Value": float(last_pivot_val), "Type": "Low"})

    return pivots


def calculate_weekly_trend(df, period=20):
    """Resamples daily data to weekly and compares Close to SMA-20.

    Returns 'Upward' / 'Downward' / 'Unknown'.
    """
    weekly_df = df["Close"].resample("W-FRI").last()

    if len(weekly_df) < period:
        return "Unknown"

    weekly_sma = weekly_df.rolling(window=period).mean()

    current_close = weekly_df.iloc[-1]
    current_sma = weekly_sma.iloc[-1]

    if np.isnan(current_sma):
        return "Unknown"

    return "Upward" if current_close > current_sma else "Downward"


def is_dow_uptrend(pivots, min_diff_percent=0.0):
    """Check if the pivots form a Dow Theory uptrend (Higher Highs, Higher Lows).

    Requires at least 2 Highs and 2 Lows. min_diff_percent is the minimum
    percentage margin to count as 'Higher'.
    """
    highs = [p["Value"] for p in pivots if p["Type"] == "High"]
    lows = [p["Value"] for p in pivots if p["Type"] == "Low"]

    if len(highs) < 2 or len(lows) < 2:
        return False

    hh = highs[-1] > (highs[-2] * (1 + min_diff_percent))
    hl = lows[-1] > (lows[-2] * (1 + min_diff_percent))
    return hh and hl


# --- Composite scoring ---

def compute_swing_score(row):
    """Compute the 0-100 SwingScore combining Trend, RSI, Volume, S/R proximity.

    Designed for weekly positional swing trades targeting a 1:3 Risk:Reward.
    Returns a dict with: score, gate (bool), vol_ratio, upside_pct, entry,
    stop, target, rr. All numeric outputs are rounded. Returns None if the
    input row is missing required fields.
    """
    try:
        price       = float(row["Price"])
        adx         = float(row["ADX"])
        rsi         = float(row["RSI"])
        swing_low   = float(row["Swing Low"])
        swing_high  = float(row["Swing High"])
        volume      = float(row["Volume"])
        avg_vol     = float(row["Avg Vol"])
        wk_trend    = row["Wk Trend"]
        status      = row.get("Status", "")
    except (KeyError, TypeError, ValueError):
        return None

    if not np.isfinite(price) or not np.isfinite(adx) or not np.isfinite(rsi):
        return {
            "Score": 0.0,
            "Gate": False,
            "Vol Ratio": np.nan,
            "Upside %": np.nan,
            "Entry": np.nan,
            "Stop": np.nan,
            "Target": np.nan,
            "R:R": np.nan,
        }

    if price <= 0 or swing_low <= 0 or swing_high <= 0 or avg_vol <= 0:
        return {
            "Score": 0.0,
            "Gate": False,
            "Vol Ratio": np.nan,
            "Upside %": np.nan,
            "Entry": np.nan,
            "Stop": np.nan,
            "Target": np.nan,
            "R:R": np.nan,
        }

    vol_ratio = volume / avg_vol
    dist_to_low_pct = ((price - swing_low) / swing_low * 100)
    upside_pct = ((swing_high - price) / price * 100)

    # --- Hard gates (all must pass) ---
    gate_trend      = (wk_trend == "Upward") and (20 <= adx <= 60)
    gate_rsi        = (45 <= rsi <= 75)
    gate_vol        = vol_ratio >= 1.2
    gate_proximity  = price <= swing_low * 1.07
    gate_rr         = upside_pct >= 12.0

    gate = gate_trend and gate_rsi and gate_vol and gate_proximity and gate_rr

    # --- TrendScore ---
    ts = 60
    if 25 <= adx <= 40:
        ts += 25
    elif 20 <= adx < 25 or 40 < adx <= 50:
        ts += 15
    elif 50 < adx <= 60:
        ts += 10
    if "Dow Uptrend" in status:
        ts += 15

    # --- RSIScore ---
    if 50 <= rsi <= 60:
        rs = 100
    elif 60 < rsi <= 70:
        rs = 70
    elif 45 <= rsi < 50:
        rs = 60
    elif 70 < rsi <= 75:
        rs = 30
    else:
        rs = 0

    # --- VolumeScore ---
    if vol_ratio >= 2.0:
        vs = 100
    elif vol_ratio >= 1.5:
        vs = 75
    elif vol_ratio >= 1.2:
        vs = 50
    else:
        vs = 0

    # --- SR_Score ---
    srs = 0
    if abs(dist_to_low_pct) <= 2:
        srs = 60
    elif 2 < dist_to_low_pct <= 5:
        srs = 45
    elif 5 < dist_to_low_pct <= 7:
        srs = 35
    elif 7 < dist_to_low_pct <= 10:
        srs = 25
    if upside_pct >= 15:
        srs += 40
    elif upside_pct >= 12:
        srs += 25

    swing_score = round(0.30 * ts + 0.25 * rs + 0.25 * vs + 0.20 * srs, 1)

    # --- Trade levels ---
    entry  = round(swing_low * 1.01, 2)
    stop   = round(swing_low * 0.97, 2)
    target = round(swing_high, 2)
    risk   = entry - stop
    reward = target - entry
    rr = round(reward / risk, 2) if risk > 0 else 0.0

    return {
        "Score":     swing_score,
        "Gate":      gate,
        "Vol Ratio": round(vol_ratio, 2),
        "Upside %":  round(upside_pct, 1),
        "Entry":     entry,
        "Stop":      stop,
        "Target":    target,
        "R:R":       rr,
    }