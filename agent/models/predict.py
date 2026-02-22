from __future__ import annotations
import numpy as np
from typing import Dict, Any
from .train import FEATURE_COLS

def predict_proba(artifact: Dict[str, Any], features: Dict[str, Any]) -> float:
    coef = np.array(artifact["coef"])[0]
    intercept = float(np.array(artifact["intercept"])[0])
    x = np.array([float(features.get(c, 0.0) or 0.0) for c in FEATURE_COLS], dtype=float)
    z = intercept + float(np.dot(coef, x))
    return float(1.0 / (1.0 + np.exp(-z)))
