from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from typing import Dict, Any, Tuple
import datetime as dt

FEATURE_COLS = [
    "ret_1d","ret_5d","ret_20d","dist_sma20","above_sma50","rsi14","macd","macd_diff","rv20",
    "qqq_spy_rs_20d","dia_spy_rs_20d","gld_spy_rs_20d","vix_level","vix_chg_5d","tnx_chg_5d"
]

def build_training_frame(features_rows: list[dict], closes: list[float], horizon_days: int = 10) -> pd.DataFrame:
    df = pd.DataFrame(features_rows)
    df["close"] = closes
    df["fwd_ret"] = df["close"].shift(-horizon_days) / df["close"] - 1.0
    df["y_up"] = (df["fwd_ret"] > 0).astype(int)
    df = df.dropna(subset=["y_up"])
    # ensure columns exist
    for c in FEATURE_COLS:
        if c not in df.columns:
            df[c] = 0.0
    return df

def train_model(df: pd.DataFrame) -> Tuple[LogisticRegression, Dict[str, Any]]:
    X = df[FEATURE_COLS].astype(float).fillna(0.0)
    y = df["y_up"].astype(int)

    model = LogisticRegression(max_iter=2000, n_jobs=1)
    tscv = TimeSeriesSplit(n_splits=5)
    aucs = []
    for tr, te in tscv.split(X):
        model.fit(X.iloc[tr], y.iloc[tr])
        p = model.predict_proba(X.iloc[te])[:,1]
        aucs.append(float(roc_auc_score(y.iloc[te], p)))
    model.fit(X, y)

    metrics = {"cv_auc_mean": float(np.mean(aucs)), "cv_auc_std": float(np.std(aucs)), "n": int(len(df))}
    return model, metrics

def serialize_model(model: LogisticRegression) -> Dict[str, Any]:
    return {
        "type": "logistic_regression",
        "coef": model.coef_.tolist(),
        "intercept": model.intercept_.tolist(),
        "feature_cols": FEATURE_COLS,
    }

def model_version() -> str:
    return dt.datetime.utcnow().strftime("lr_%Y%m%dT%H%M%SZ")
