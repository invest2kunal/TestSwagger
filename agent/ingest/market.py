from __future__ import annotations

import time
from io import StringIO
from typing import Dict, Any

import pandas as pd
import requests
import yfinance as yf


def _download_yf(tickers: list[str], period: str, interval: str, tries: int = 3) -> pd.DataFrame:
    """Download from yfinance with retries. Returns DataFrame (may be empty)."""
    last_err: Exception | None = None
    for i in range(tries):
        try:
            data = yf.download(
                tickers,
                period=period,
                interval=interval,
                auto_adjust=False,
                progress=False,
                threads=False,
            )
            return data
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (i + 1))
    # If all retries fail, re-raise last error (caller can fallback)
    raise last_err if last_err else RuntimeError("Unknown yfinance error")


def _download_stooq_daily(stooq_symbol: str) -> pd.DataFrame:
    """
    Stooq free daily OHLCV via CSV:
      https://stooq.com/q/d/l/?s=spy.us&i=d
    """
    url = f"https://stooq.com/q/d/l/?s={stooq_symbol}&i=d"
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text))
    if df.empty or "Date" not in df.columns:
        return pd.DataFrame()

    df.rename(
        columns={
            "Date": "date",
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Volume": "volume",
        },
        inplace=True,
    )
    df["date"] = df["date"].astype(str)
    return df[["date", "open", "high", "low", "close", "volume"]]


def fetch_daily_bars(symbol_map: Dict[str, str], period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """
    Returns long-form bars: date, symbol, open, high, low, close, volume
    Primary: yfinance (Yahoo)
    Fallback: Stooq (daily only) for SPY/DIA/QQQ/GLD
    """
    tickers = list(symbol_map.values())

    # ---------- 1) Try yfinance ----------
    data = pd.DataFrame()
    try:
        data = _download_yf(tickers, period=period, interval=interval, tries=3)
    except Exception:
        data = pd.DataFrame()

    out: list[pd.DataFrame] = []

    if isinstance(getattr(data, "columns", None), pd.MultiIndex) and not data.empty:
        for sym in tickers:
            if ("Close", sym) not in data.columns:
                continue

            df = pd.DataFrame(
                {
                    "open": data["Open"][sym],
                    "high": data["High"][sym],
                    "low": data["Low"][sym],
                    "close": data["Close"][sym],
                    "volume": data["Volume"][sym] if ("Volume", sym) in data.columns else None,
                }
            ).dropna(subset=["close"])

            if df.empty:
                continue

            df["symbol"] = sym
            df["date"] = df.index.date.astype(str)
            out.append(df.reset_index(drop=True))

        if out:
            return pd.concat(out, ignore_index=True)

    # ---------- 2) Fallback to Stooq ----------
    # Map common ETFs to stooq tickers
    stooq_map = {
        "SPY": "spy.us",
        "DIA": "dia.us",
        "QQQ": "qqq.us",
        "GLD": "gld.us",
    }

    for _, sym in symbol_map.items():
        if sym in stooq_map:
            df = _download_stooq_daily(stooq_map[sym])
            if df.empty:
                continue
            df["symbol"] = sym
            out.append(df)

    if out:
        return pd.concat(out, ignore_index=True)

    # If everything fails, return an empty dataframe with expected columns
    return pd.DataFrame(columns=["date", "symbol", "open", "high", "low", "close", "volume"])


def to_db_rows(bars: pd.DataFrame, source: str = "yfinance_or_stooq") -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    if bars is None or bars.empty:
        return rows

    for _, r in bars.iterrows():
        rows.append(
            {
                "date": str(r["date"]),
                "symbol": str(r["symbol"]),
                "open": float(r["open"]) if pd.notna(r["open"]) else None,
                "high": float(r["high"]) if pd.notna(r["high"]) else None,
                "low": float(r["low"]) if pd.notna(r["low"]) else None,
                "close": float(r["close"]) if pd.notna(r["close"]) else None,
                "volume": float(r["volume"]) if pd.notna(r["volume"]) else None,
                "source": source,
            }
        )
    return rows