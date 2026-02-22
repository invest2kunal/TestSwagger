from __future__ import annotations

def baseline_signal_to_exposure(action: str) -> float:
    # Toy mapping only (not options PnL):
    if action.startswith("PREFER_CSP"):
        return 1.0
    if action.startswith("PREFER_CC"):
        return 0.5
    if action.startswith("NONE"):
        return 0.0
    return 0.0
