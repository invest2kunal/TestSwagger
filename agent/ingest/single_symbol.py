from __future__ import annotations

import time
from io import StringIO
from typing import Optional

import pandas as pd
import requests
import yfinance as yf


def _period_to_cutoff(period: str) -> Optional[pd.Timestamp]:
    """
    Convert a period string like '6mo', '1y', '2y', '5y' to a cutoff timestamp.
    If period is unrecognized, return None (no trimming).
    """
    if not period:
        return None
    p = period.strip().lower()

    # common forms: 6mo, 1y, 2y, 5y
    try:
        if p.endswith("mo"):
            months = int(p[:-2])
            return pd.Timestamp.today().normalize() - pd.DateOffset(months=months)
        if p.endswith("y"):
            years = int(p[:-1])
            return pd.Timestamp.today().normalize() - pd.DateOffset(years=years)
    except Exception:
        return None

    return None


def _fetch_yahoo(symbol: str, period: str = "2y", tries: int = 3) -> pd.DataFrame:
    """
    Fetch daily OHLCV from Yahoo via yfinance.
    Returns empty DataFrame on failure/empty.
    """
    for i in range(tries):
        try:
            data = yf.download(
                symbol,
                period=period,
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=False,
            )
            if data is None or data.empty:
                return pd.DataFrame()

            df = pd.DataFrame(
                {
                    "open": data.get("Open"),
                    "high": data.get("High"),
                    "low": data.get("Low"),
                    "close": data.get("Close"),
                    "volume": data.get("Volume") if "Volume" in data.columns else None,
                }
            ).dropna(subset=["close"])

            if df.empty:
                return pd.DataFrame()

            df["date"] = df.index.date.astype(str)
            df["symbol"] = symbol.upper()
            return df.reset_index(drop=True)

        except Exception:
            time.sleep(1.5 * (i + 1))

    return pd.DataFrame()


def _fetch_stooq(symbol: str, period: str = "2y") -> pd.DataFrame:
    """
    Fetch daily OHLCV from Stooq (CSV).
      https://stooq.com/q/d/l/?s=msft.us&i=d

    Stooq typically returns long history; we trim it to `period`.
    """
    stooq_symbol = f"{symbol.lower()}.us"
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

    # Parse dates + numeric
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["open"] = pd.to_numeric(df["open"], errors="coerce")
    df["high"] = pd.to_numeric(df["high"], errors="coerce")
    df["low"] = pd.to_numeric(df["low"], errors="coerce")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")

    df = df.dropna(subset=["date", "close"])

    # Trim to requested period (important)
    cutoff = _period_to_cutoff(period)
    if cutoff is not None:
        df = df.loc[df["date"] >= cutoff]

    # Sort ascending and finalize columns
    df = df.sort_values("date")

    df["date"] = df["date"].dt.date.astype(str)
    df["symbol"] = symbol.upper()

    df = df[["date", "symbol", "open", "high", "low", "close", "volume"]]
    return df


def fetch_symbol_daily(symbol: str, period: str = "2y") -> pd.DataFrame:
    """
    Try Yahoo via yfinance first; if blocked/empty, fallback to Stooq (daily),
    and trim Stooq output to the same `period`.
    """
    symbol = symbol.upper().strip()

    df = _fetch_yahoo(symbol, period=period, tries=3)
    if df is not None and not df.empty:
        return df

    # Fallback
    try:
        df2 = _fetch_stooq(symbol, period=period)
        return df2 if df2 is not None else pd.DataFrame()
    except Exception:
        return pd.DataFrame()