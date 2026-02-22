from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import sys
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # .../SPYAgentOpenAIBased
# -------------------------
# Helpers
# -------------------------

def get_db_path() -> str:
    """
    Load db.path from config.yaml in PROJECT_ROOT.
    If relative, resolve relative to PROJECT_ROOT.
    """
    import yaml

    cfg_path = PROJECT_ROOT / "config.yaml"
    if cfg_path.exists():
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        db_path = cfg.get("db", {}).get("path", "./data/agent.sqlite")
    else:
        db_path = "./data/agent.sqlite"

    p = Path(db_path)
    if not p.is_absolute():
        p = (PROJECT_ROOT / p).resolve()
    return str(p)

def read_sql(db_path: str, query: str, params: tuple = ()) -> pd.DataFrame:
    if not Path(db_path).exists():
        return pd.DataFrame()
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query(query, conn, params=params)


def list_symbols(db_path: str) -> list[str]:
    if not Path(db_path).exists():
        return []
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT DISTINCT symbol FROM prices_daily ORDER BY symbol").fetchall()
    return [r[0] for r in rows]


def latest_row(df: pd.DataFrame) -> Optional[pd.Series]:
    if df is None or df.empty:
        return None
    return df.iloc[0]


def clean_price_history(hist: pd.DataFrame) -> pd.DataFrame:
    """
    Clean history to avoid Streamlit chart dataset errors:
    - date -> datetime
    - close -> numeric
    - drop NaNs
    - drop duplicate dates
    - sort ascending by date
    """
    if hist is None or hist.empty:
        return pd.DataFrame(columns=["date", "close"])
    out = hist.copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out["close"] = pd.to_numeric(out["close"], errors="coerce")
    out = (
        out.dropna(subset=["date", "close"])
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
    )
    return out


# -------------------------
# Streamlit UI
# -------------------------

st.set_page_config(page_title="SPY Agent Dashboard", layout="wide")
st.title("SPYAgentOpenAIBased — Live Dashboard")

db_path = get_db_path()

# Always define selected_symbol before any queries use it
selected_symbol = "SPY"

with st.sidebar:
    st.header("Controls")

    refresh_sec = st.number_input(
        "Auto-refresh (seconds)",
        min_value=5,
        max_value=600,
        value=30,
        step=5,
    )
    st.caption(f"DB: {db_path}")

    st_autorefresh(interval=int(refresh_sec * 1000), key="auto_refresh")

    symbols = list_symbols(db_path)
    if not symbols:
        st.warning("No symbols in DB yet. Run daily pipeline or ingest a symbol below.")
        selected_symbol = "SPY"
    else:
        default_index = symbols.index("SPY") if "SPY" in symbols else 0
        selected_symbol = st.selectbox("Symbol", symbols, index=default_index)

    st.divider()

    st.subheader("Add / Update symbol")
    new_symbol = st.text_input("Ticker (e.g., AAPL)", value="")
    period = st.selectbox("History period", ["6mo", "1y", "2y", "5y"], index=2)
    #import sys  # ensure sys is imported at top
# ... inside sidebar, after selected_symbol is chosen:

    if st.button("Compute signal for selected symbol"):
        st.info(f"Computing signal for {selected_symbol} ...")
        result = subprocess.run(
            [sys.executable, "run_pipeline.py", "compute-signal", "--symbol", selected_symbol],
            cwd=str(PROJECT_ROOT) if "PROJECT_ROOT" in globals() else None,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            st.error("Compute-signal failed. Details:")
            st.code(result.stdout or "", language="text")
            st.code(result.stderr or "", language="text")
        else:
            st.success("Signal computed. Refreshing…")
            st.code(result.stdout or "", language="text")
    if st.button("Ingest symbol into DB"):
        new_sym = new_symbol.upper().strip()
        if not new_sym:
            st.error("Enter a ticker symbol first.")
        else:
            st.info(f"Ingesting {new_sym} ...")
            try:
                result = subprocess.run(
                    [sys.executable, "run_pipeline.py", "ingest-symbol", "--symbol", new_sym, "--period", period],
                    cwd=str(PROJECT_ROOT),
                    capture_output=True,
                    text=True,
                )

                if result.returncode != 0:
                    st.error("Ingest failed. Details:")
                    st.code(result.stdout or "", language="text")
                    st.code(result.stderr or "", language="text")
                else:
                    st.success(f"Ingested {new_sym}. Refreshing symbol list...")
            except subprocess.CalledProcessError as e:
                st.error(f"Ingest failed: {e}")

    st.divider()

    if st.button("Run daily pipeline now"):
        st.info("Running daily pipeline...")
        try:
            result = subprocess.run(
                [sys.executable, "run_pipeline.py", "run-daily"],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                st.error("Pipeline failed. Details:")
                st.code(result.stdout or "", language="text")
                st.code(result.stderr or "", language="text")
            else:
                st.success("Daily pipeline completed.")
        except subprocess.CalledProcessError as e:
            st.error(f"Pipeline failed: {e}")

sym = selected_symbol

# ---- Latest signal for selected symbol ----
sig = read_sql(
    db_path,
    """
    SELECT date, symbol, regime, action, confidence, rationale_json, model_version
    FROM signals
    WHERE symbol=?
    ORDER BY date DESC
        LIMIT 1
    """,
    params=(sym,),
)
sig_row = latest_row(sig)

# ---- Latest prices snapshot (last available date, all symbols) ----
prices = read_sql(
    db_path,
    """
    SELECT date, symbol, close
    FROM prices_daily
    WHERE date = (SELECT MAX(date) FROM prices_daily)
    ORDER BY symbol
    """,
)

# ---- Latest news features ----
news = read_sql(
    db_path,
    """
    SELECT date, sentiment, topics_json, summary
    FROM news_features
    ORDER BY date DESC
        LIMIT 1
    """,
)
news_row = latest_row(news)

# ---- Backtest most recent ----
bt = read_sql(
    db_path,
    """
    SELECT inserted_at, start, end, policy_name, metrics_json
    FROM backtest_runs
    ORDER BY inserted_at DESC
        LIMIT 1
    """,
)
bt_row = latest_row(bt)

# ---- Recent signals ----
recent = read_sql(
    db_path,
    """
    SELECT date, symbol, regime, action, confidence, model_version
    FROM signals
    ORDER BY date DESC
        LIMIT 30
    """,
)

# ---- Price history for selected symbol ----
hist = read_sql(
    db_path,
    """
    SELECT date, close
    FROM prices_daily
    WHERE symbol=?
    ORDER BY date
    """,
    params=(sym,),
)
hist_plot = clean_price_history(hist)

# Layout
col1, col2 = st.columns([1, 1])

with col1:
    st.subheader("Latest market snapshot")
    if prices.empty:
        st.warning("No prices found yet. Run the daily pipeline.")
    else:
        st.dataframe(prices, use_container_width=True, hide_index=True)

    st.subheader(f"{sym} price (daily close)")
    if hist_plot.empty:
        st.warning(f"No valid history for {sym}. Ingest it first (or check data source).")
    else:
        chart = (
            alt.Chart(hist_plot)
            .mark_line()
            .encode(
                x=alt.X("date:T", title="Date"),
                y=alt.Y("close:Q", title="Close"),
                tooltip=[alt.Tooltip("date:T"), alt.Tooltip("close:Q")],
            )
            .properties(height=260)
        )
        st.altair_chart(chart, use_container_width=True)

with col2:
    st.subheader("Latest signal")
    if sig_row is None:
        st.warning(
            f"No signals found yet for {sym}. "
            "Signals/features are currently computed by the daily pipeline (default: SPY)."
        )
    else:
        st.metric("Regime", sig_row["regime"])
        st.metric("Action", sig_row["action"])
        st.metric("Confidence", float(sig_row["confidence"]))

        rationale = {}
        try:
            rationale = json.loads(sig_row["rationale_json"]) if sig_row["rationale_json"] else {}
        except Exception:
            rationale = {"raw_rationale": sig_row["rationale_json"]}

        with st.expander("Rationale (raw JSON)", expanded=False):
            st.json(rationale)

    st.subheader("News enrichment")
    if news_row is None:
        st.info("No news_features row yet (OpenAI enrichment may be disabled).")
    else:
        st.write(f"Date: {news_row['date']}")
        st.write(f"Sentiment: {news_row['sentiment']}")

        topics = {}
        try:
            topics = json.loads(news_row["topics_json"]) if news_row["topics_json"] else {}
        except Exception:
            topics = {"raw_topics": news_row["topics_json"]}

        st.caption("Topics")
        st.json(topics)

        st.caption("Summary")
        st.text(news_row["summary"] or "")

st.divider()

st.subheader("Recent signals (last 30)")
if recent.empty:
    st.info("No signal history yet.")
else:
    st.dataframe(recent, use_container_width=True, hide_index=True)

st.subheader("Latest backtest run")
if bt_row is None:
    st.info("No backtest runs recorded yet.")
else:
    metrics = {}
    try:
        metrics = json.loads(bt_row["metrics_json"]) if bt_row["metrics_json"] else {}
    except Exception:
        metrics = {"raw_metrics": bt_row["metrics_json"]}

    st.write(
        f"Policy: {bt_row['policy_name']} | Window: {bt_row['start']} → {bt_row['end']} | Run at: {bt_row['inserted_at']}"
    )
    st.json(metrics)