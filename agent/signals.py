from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Any, Optional

@dataclass
class Signal:
    regime: str
    action: str
    confidence: float
    rationale: Dict[str, Any]
    model_version: Optional[str] = None

def baseline_policy(features: Dict[str, Any], knobs: Dict[str, Any]) -> Signal:
    vix_riskoff_change_5d = float(knobs.get("vix_riskoff_change_5d", 0.10))
    vix_riskoff_level = float(knobs.get("vix_riskoff_level", 22))
    dist_sma20_riskoff = float(knobs.get("dist_sma20_riskoff", -0.02))

    bullish_score, riskoff_score = 0, 0
    above_sma50 = int(features.get("above_sma50", 0) or 0)
    dist_sma20 = float(features.get("dist_sma20", 0.0) or 0.0)

    if above_sma50 == 1 and dist_sma20 > -0.01:
        bullish_score += 1
    if features.get("qqq_spy_rs_20d") is not None and float(features["qqq_spy_rs_20d"]) > 0:
        bullish_score += 1

    vix_level = features.get("vix_level")
    vix_chg_5d = features.get("vix_chg_5d")
    if vix_level is not None and vix_chg_5d is not None:
        if float(vix_chg_5d) < 0 and float(vix_level) < 20:
            bullish_score += 1
        if float(vix_chg_5d) > vix_riskoff_change_5d:
            riskoff_score += 1
        if float(vix_level) >= vix_riskoff_level:
            riskoff_score += 1

    if dist_sma20 < dist_sma20_riskoff:
        riskoff_score += 1

    gld_rs = features.get("gld_spy_rs_20d")
    if gld_rs is not None and float(gld_rs) > 0:
        riskoff_score += 1

    if riskoff_score >= 2:
        regime = "risk_off_high_vol"
        action = "NONE_or_SMALL_SIZE"
        confidence = min(0.95, 0.55 + 0.15 * riskoff_score)
    elif bullish_score >= 2:
        regime = "bullish_or_neutral"
        action = "PREFER_CSP_if_seeking_entry_ELSE_CC_if_already_long"
        confidence = min(0.95, 0.55 + 0.12 * bullish_score)
    else:
        regime = "sideways_uncertain"
        action = "PREFER_CC_or_WAIT"
        confidence = 0.60

    rationale = {
        "bullish_score": bullish_score,
        "riskoff_score": riskoff_score,
        "above_sma50": above_sma50,
        "dist_sma20": dist_sma20,
        "rsi14": features.get("rsi14"),
        "rv20": features.get("rv20"),
        "vix_level": vix_level,
        "vix_chg_5d": vix_chg_5d,
        "tnx_chg_5d": features.get("tnx_chg_5d"),
        "qqq_spy_rs_20d": features.get("qqq_spy_rs_20d"),
        "dia_spy_rs_20d": features.get("dia_spy_rs_20d"),
        "gld_spy_rs_20d": gld_rs,
    }
    return Signal(regime=regime, action=action, confidence=float(confidence), rationale=rationale)
