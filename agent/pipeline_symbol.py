from __future__ import annotations

import json
from typing import Dict, Any, Optional

import pandas as pd

from .db import DB
from .features.build_features import compute_feature_row
from .signals import baseline_policy
from .models.predict import predict_proba


def compute_signal_for_symbol(cfg: Dict[str, Any], symbol: str) -> Dict[str, Any]:
    """
    Compute features + baseline signal for an arbitrary symbol already in prices_daily.
    Stores:
      - features_daily(date, symbol)
      - signals(date, symbol)
    """
    symbol = symbol.upper().strip()
    db = DB(cfg["db"]["path"])
    try:
        db.init_schema()

        rows = db.conn.execute(
            "SELECT date, close FROM prices_daily WHERE symbol=? ORDER BY date",
            (symbol,),
        ).fetchall()

        if not rows:
            raise RuntimeError(f"No prices found in DB for {symbol}. Ingest it first.")

        df = pd.DataFrame(rows, columns=["date", "close"])
        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        df = df.dropna(subset=["close"])

        if df.empty or len(df) < 220:
            raise RuntimeError(f"Not enough history for {symbol} to compute features (need ~220 days).")

        close_series = pd.Series(df["close"].values, index=pd.to_datetime(df["date"]))
        feat = compute_feature_row(close_series)

        if not feat:
            raise RuntimeError(f"Feature computation returned empty for {symbol} (insufficient clean history).")

        # Optional: add market regime context if those symbols exist in DB
        # VIX
        vix_sym = cfg.get("ingest", {}).get("market", {}).get("symbols", {}).get("VIX", "^VIX")
        vix_rows = db.conn.execute(
            "SELECT date, close FROM prices_daily WHERE symbol=? ORDER BY date",
            (vix_sym,),
        ).fetchall()
        if vix_rows:
            vix_df = pd.DataFrame(vix_rows, columns=["date", "close"])
            vix_df["close"] = pd.to_numeric(vix_df["close"], errors="coerce")
            vix_df = vix_df.dropna(subset=["close"])
            if len(vix_df) > 10:
                vix = pd.Series(vix_df["close"].values, index=pd.to_datetime(vix_df["date"]))
                feat["vix_level"] = float(vix.iloc[-1])
                if len(vix) > 6:
                    feat["vix_chg_5d"] = float(vix.pct_change(5).iloc[-1])

        # TNX (yield proxy)
        tnx_sym = cfg.get("ingest", {}).get("market", {}).get("symbols", {}).get("TNX", "^TNX")
        tnx_rows = db.conn.execute(
            "SELECT date, close FROM prices_daily WHERE symbol=? ORDER BY date",
            (tnx_sym,),
        ).fetchall()
        if tnx_rows:
            tnx_df = pd.DataFrame(tnx_rows, columns=["date", "close"])
            tnx_df["close"] = pd.to_numeric(tnx_df["close"], errors="coerce")
            tnx_df = tnx_df.dropna(subset=["close"])
            if len(tnx_df) > 10:
                tnx = pd.Series(tnx_df["close"].values, index=pd.to_datetime(tnx_df["date"]))
                if len(tnx) > 6:
                    feat["tnx_chg_5d"] = float(tnx.pct_change(5).iloc[-1])

        # Predict with latest trained model if it exists
        latest_model_row = db.latest_model()
        if latest_model_row is not None:
            artifact = json.loads(latest_model_row["artifact_json"])
            p_up = predict_proba(artifact, feat)
            feat["p_up_10d"] = float(p_up)

        # Latest date for the symbol
        date = str(df["date"].iloc[-1])

        # Store features
        db.upsert_features_daily(date=date, symbol=symbol, features=feat)

        # Baseline policy signal
        sig = baseline_policy(feat, knobs=cfg.get("signals", {}))

        # Slight confidence nudge if ML prob exists
        if "p_up_10d" in feat:
            sig.confidence = float(min(0.99, max(sig.confidence, 0.50 + 0.40 * abs(feat["p_up_10d"] - 0.5))))
            sig.rationale["p_up_10d"] = feat["p_up_10d"]

        db.upsert_signal(
            date=date,
            symbol=symbol,
            regime=sig.regime,
            action=sig.action,
            confidence=sig.confidence,
            rationale=sig.rationale,
            model_version=(latest_model_row["model_version"] if latest_model_row is not None else None),
        )

        return {
            "date": date,
            "symbol": symbol,
            "regime": sig.regime,
            "action": sig.action,
            "confidence": sig.confidence,
        }
    finally:
        db.close()