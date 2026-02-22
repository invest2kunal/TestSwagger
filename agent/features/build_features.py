from __future__ import annotations
import pandas as pd
import numpy as np
from ta.momentum import RSIIndicator
from ta.trend import SMAIndicator, MACD

def compute_feature_row(close: pd.Series) -> dict:
    s = close.dropna()
    if len(s) < 220:
        return {}
    ret_1d = s.pct_change(1)
    feat = {
        "ret_1d": float(ret_1d.iloc[-1]),
        "ret_5d": float(s.pct_change(5).iloc[-1]),
        "ret_20d": float(s.pct_change(20).iloc[-1]),
    }
    sma20 = SMAIndicator(s, window=20).sma_indicator()
    sma50 = SMAIndicator(s, window=50).sma_indicator()
    sma200 = SMAIndicator(s, window=200).sma_indicator()
    feat.update({
        "sma20": float(sma20.iloc[-1]),
        "sma50": float(sma50.iloc[-1]),
        "sma200": float(sma200.iloc[-1]),
        "above_sma50": int(s.iloc[-1] > sma50.iloc[-1]),
        "dist_sma20": float(s.iloc[-1] / sma20.iloc[-1] - 1.0),
        "rsi14": float(RSIIndicator(s, window=14).rsi().iloc[-1]),
    })
    macd = MACD(s)
    feat["macd"] = float(macd.macd().iloc[-1])
    feat["macd_diff"] = float(macd.macd_diff().iloc[-1])
    feat["rv20"] = float(ret_1d.rolling(20).std().iloc[-1] * np.sqrt(252))
    return feat

def compute_cross_asset_features(df_close: pd.DataFrame, col_spy: str, col_qqq: str, col_dia: str, col_gld: str,
                                 col_vix: str | None, col_tnx: str | None) -> dict:
    out = {}
    def rs(a, b, window=20):
        return float((a / b).pct_change(window).iloc[-1])

    if col_qqq in df_close.columns:
        out["qqq_spy_rs_20d"] = rs(df_close[col_qqq], df_close[col_spy], 20)
    if col_dia in df_close.columns:
        out["dia_spy_rs_20d"] = rs(df_close[col_dia], df_close[col_spy], 20)
    if col_gld in df_close.columns:
        out["gld_spy_rs_20d"] = rs(df_close[col_gld], df_close[col_spy], 20)
    if col_vix and col_vix in df_close.columns:
        v = df_close[col_vix].dropna()
        if len(v) > 10:
            out["vix_level"] = float(v.iloc[-1])
            out["vix_chg_5d"] = float(v.pct_change(5).iloc[-1])
    if col_tnx and col_tnx in df_close.columns:
        t = df_close[col_tnx].dropna()
        if len(t) > 10:
            out["tnx_chg_5d"] = float(t.pct_change(5).iloc[-1])
    return out
