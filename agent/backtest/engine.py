from __future__ import annotations
import pandas as pd
from typing import Dict, Any
from .policies import baseline_signal_to_exposure

def simple_backtest(dates: list[str], closes: list[float], actions: list[str]) -> Dict[str, Any]:
    df = pd.DataFrame({"date": dates, "close": closes, "action": actions})
    df["ret_1d"] = df["close"].pct_change(1).fillna(0.0)
    df["exposure"] = df["action"].apply(baseline_signal_to_exposure).astype(float)
    df["pnl"] = df["ret_1d"] * df["exposure"]
    df["equity"] = (1.0 + df["pnl"]).cumprod()

    total_return = float(df["equity"].iloc[-1] - 1.0)
    max_dd = float((df["equity"] / df["equity"].cummax() - 1.0).min())
    hit_rate = float((df["pnl"] > 0).mean())

    return {"total_return": total_return, "max_drawdown": max_dd, "hit_rate": hit_rate, "n_days": int(len(df))}
