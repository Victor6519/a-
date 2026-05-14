"""
技术指标计算模块 - 纯 pandas/numpy 实现
"""

import pandas as pd
import numpy as np


# ── 趋势 ──────────────────────────────────────

def sma(s, n): return s.rolling(n).mean()
def ema(s, n): return s.ewm(span=n, adjust=False).mean()

def macd(close, fast=12, slow=26, signal=9):
    m = ema(close, fast) - ema(close, slow)
    sig = ema(m, signal)
    return m, sig, m - sig

def bollinger_bands(close, period=20, std_dev=2.0):
    mid = sma(close, period)
    std = close.rolling(period).std()
    return mid + std_dev * std, mid, mid - std_dev * std

def supertrend(high, low, close, period=10, multiplier=3.0):
    """SuperTrend 趋势指标"""
    hl2 = (high + low) / 2
    prev_close = close.shift(1)
    tr = pd.concat([high - low,
                    (high - prev_close).abs(),
                    (low  - prev_close).abs()], axis=1).max(axis=1)
    atr_val = tr.ewm(com=period - 1, adjust=False).mean()
    upper = hl2 + multiplier * atr_val
    lower = hl2 - multiplier * atr_val

    supertrend_val = pd.Series(index=close.index, dtype=float)
    direction = pd.Series(index=close.index, dtype=int)

    for i in range(1, len(close)):
        # 上轨
        u = upper.iloc[i]
        if upper.iloc[i - 1] < supertrend_val.iloc[i - 1] or close.iloc[i - 1] < supertrend_val.iloc[i - 1]:
            u = min(u, upper.iloc[i - 1]) if not pd.isna(supertrend_val.iloc[i - 1]) else u
        # 下轨
        l = lower.iloc[i]
        if lower.iloc[i - 1] > supertrend_val.iloc[i - 1] or close.iloc[i - 1] > supertrend_val.iloc[i - 1]:
            l = max(l, lower.iloc[i - 1]) if not pd.isna(supertrend_val.iloc[i - 1]) else l

        if pd.isna(supertrend_val.iloc[i - 1]):
            supertrend_val.iloc[i] = u
            direction.iloc[i] = -1
        elif supertrend_val.iloc[i - 1] == upper.iloc[i - 1]:
            if close.iloc[i] <= u:
                supertrend_val.iloc[i] = u
                direction.iloc[i] = -1
            else:
                supertrend_val.iloc[i] = l
                direction.iloc[i] = 1
        else:
            if close.iloc[i] >= l:
                supertrend_val.iloc[i] = l
                direction.iloc[i] = 1
            else:
                supertrend_val.iloc[i] = u
                direction.iloc[i] = -1

    return supertrend_val, direction


# ── 动量 ──────────────────────────────────────

def rsi(close, period=14):
    delta = close.diff()
    gain  = delta.clip(lower=0)
    loss  = -delta.clip(upper=0)
    ag = gain.ewm(com=period - 1, adjust=False).mean()
    al = loss.ewm(com=period - 1, adjust=False).mean()
    return 100 - 100 / (1 + ag / al.replace(0, np.nan))

def kdj(high, low, close, n=9, m1=3, m2=3):
    rsv = (close - low.rolling(n).min()) / \
          (high.rolling(n).max() - low.rolling(n).min() + 1e-10) * 100
    K = rsv.ewm(com=m1 - 1, adjust=False).mean()
    D = K.ewm(com=m2 - 1, adjust=False).mean()
    return K, D, 3 * K - 2 * D

def cci(high, low, close, period=20):
    tp  = (high + low + close) / 3
    mad = tp.rolling(period).apply(lambda x: np.mean(np.abs(x - x.mean())))
    return (tp - tp.rolling(period).mean()) / (0.015 * mad)

def williams_r(high, low, close, period=14):
    return -100 * (high.rolling(period).max() - close) / \
           (high.rolling(period).max() - low.rolling(period).min() + 1e-10)

def roc(close, period=12):
    return close.pct_change(period) * 100

def stoch_rsi(close, period=14, smooth_k=3, smooth_d=3):
    """Stochastic RSI"""
    r = rsi(close, period)
    r_min = r.rolling(period).min()
    r_max = r.rolling(period).max()
    k = (r - r_min) / (r_max - r_min + 1e-10) * 100
    k = k.rolling(smooth_k).mean()
    d = k.rolling(smooth_d).mean()
    return k, d


# ── 波动率 ─────────────────────────────────────

def atr(high, low, close, period=14):
    prev = close.shift(1)
    tr = pd.concat([high - low,
                    (high - prev).abs(),
                    (low  - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(com=period - 1, adjust=False).mean()

def historical_volatility(close, period=20):
    return np.log(close / close.shift(1)).rolling(period).std() * np.sqrt(252)

def donchian_channel(high, low, period=20):
    return high.rolling(period).max(), low.rolling(period).min()


# ── 成交量 ─────────────────────────────────────

def obv(close, volume):
    return (np.sign(close.diff()) * volume).cumsum()

def volume_ratio(volume, period=5):
    return volume / volume.rolling(period).mean()

def mfi(high, low, close, volume, period=14):
    """资金流量指标 MFI"""
    tp  = (high + low + close) / 3
    mf  = tp * volume
    pos = mf.where(tp > tp.shift(1), 0)
    neg = mf.where(tp < tp.shift(1), 0)
    mr  = pos.rolling(period).sum() / (neg.rolling(period).sum() + 1e-10)
    return 100 - 100 / (1 + mr)


# ── 一键计算全部指标 ───────────────────────────

def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]

    for p in [5, 10, 20, 60, 120, 250]:
        df[f"ma{p}"]  = sma(c, p)
        df[f"ema{p}"] = ema(c, p)

    df["macd"], df["macd_signal"], df["macd_hist"] = macd(c)
    df["bb_upper"], df["bb_mid"], df["bb_lower"] = bollinger_bands(c)
    df["bb_pct"] = (c - df["bb_lower"]) / (df["bb_upper"] - df["bb_lower"] + 1e-10)

    df["rsi6"]  = rsi(c, 6)
    df["rsi14"] = rsi(c, 14)
    df["K"], df["D"], df["J"] = kdj(h, l, c)
    df["stoch_k"], df["stoch_d"] = stoch_rsi(c)
    df["cci"]   = cci(h, l, c)
    df["wr"]    = williams_r(h, l, c)
    df["roc"]   = roc(c)
    df["mfi"]   = mfi(h, l, c, v)

    df["atr"]   = atr(h, l, c)
    df["hvol"]  = historical_volatility(c)
    df["dc_up"], df["dc_dn"] = donchian_channel(h, l)

    df["obv"]   = obv(c, v)
    df["vr"]    = volume_ratio(v)

    df["ret1"]  = c.pct_change(1)
    df["ret5"]  = c.pct_change(5)
    df["ret20"] = c.pct_change(20)

    return df
