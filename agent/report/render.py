from __future__ import annotations
from typing import Dict, Any, Optional
import textwrap

def render_report(date: str,
                  market_snapshot: Dict[str, Any],
                  signal: Dict[str, Any],
                  news_summary: Optional[str],
                  backtest_metrics: Optional[Dict[str, Any]]) -> str:
    lines = []
    lines.append(f"SPYAgentOpenAIBased — Daily Report — {date}")
    lines.append("=" * 72)
    lines.append("Market snapshot:")
    for k, v in market_snapshot.items():
        lines.append(f"  - {k}: {v}")
    lines.append("")
    lines.append("Signal:")
    lines.append(f"  Regime: {signal.get('regime')} | Confidence: {signal.get('confidence'):.2f}")
    lines.append(f"  Action template: {signal.get('action')}")
    lines.append("  Key rationale:")
    r = signal.get("rationale", {})
    for k in ["bullish_score","riskoff_score","above_sma50","dist_sma20","rsi14","rv20","vix_level","vix_chg_5d","tnx_chg_5d","p_up_10d"]:
        if k in r and r[k] is not None:
            lines.append(f"    - {k}: {r[k]}")
    lines.append("")
    if news_summary:
        lines.append("News summary:")
        lines.append(textwrap.indent(str(news_summary).strip(), "  "))
        lines.append("")
    if backtest_metrics:
        lines.append("Backtest (toy exposure harness):")
        for k, v in backtest_metrics.items():
            lines.append(f"  - {k}: {v}")
        lines.append("")
    lines.append("Reminder: Educational only, not investment advice.")
    return "\n".join(lines)
