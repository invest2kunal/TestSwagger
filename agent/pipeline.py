from __future__ import annotations
import json
import uuid
from typing import Dict, Any, Optional
from .db import DB
from .ingest.market import fetch_daily_bars, to_db_rows
from .ingest.news import fetch_rss_headlines
from .features.build_features import compute_feature_row, compute_cross_asset_features
from .signals import baseline_policy
from .models.predict import predict_proba
from .models.train import build_training_frame, train_model, serialize_model, model_version
from .backtest.engine import simple_backtest
from .report.render import render_report
from .report.slack import send_slack
from .report.email import send_email

def run_daily(cfg: Dict[str, Any]) -> str:
    db = DB(cfg["db"]["path"])
    try:
        db.init_schema()

        sym_map = cfg["ingest"]["market"]["symbols"]
        period = cfg["ingest"]["market"].get("period", "2y")
        interval = cfg["ingest"]["market"].get("interval", "1d")

        # 1) Market ingest
        bars = fetch_daily_bars(sym_map, period=period, interval=interval)
        db.upsert_prices_daily(to_db_rows(bars))

        # 2) Close matrix
        df_close = bars.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()

        if df_close.empty:
            raise RuntimeError(
                "Market ingest returned no rows (df_close is empty). "
                "Yahoo/yfinance likely blocked the request or network failed. "
                "Try again, disable VPN, or rely on the Stooq fallback for SPY/DIA/QQQ/GLD."
            )

        date = str(df_close.index[-1])
        spy_sym = sym_map["SPY"]

        # 3) Features
        feat = compute_feature_row(df_close[spy_sym])
        feat.update(compute_cross_asset_features(
            df_close=df_close,
            col_spy=spy_sym,
            col_qqq=sym_map.get("NASDAQ",""),
            col_dia=sym_map.get("DOW",""),
            col_gld=sym_map.get("GOLD",""),
            col_vix=sym_map.get("VIX"),
            col_tnx=sym_map.get("TNX"),
        ))
        db.upsert_features_daily(date=date, symbol=spy_sym, features=feat)

        # 4) News ingest
        headlines = []
        if cfg["ingest"]["news"].get("enabled", True):
            rss = cfg["ingest"]["news"].get("rss_feeds", [])
            items = fetch_rss_headlines(rss, max_items_total=200)
            for it in items:
                db.insert_news_raw(it["ts"], it["source"], it["title"], it.get("url"), it.get("content"))
            headlines = db.latest_news_titles_for_date(date, limit=int(cfg.get("openai",{}).get("max_headlines_per_day", 30)))

        # 5) OpenAI enrich (optional)
        news_summary = None
        if cfg.get("openai", {}).get("enabled", False) and headlines:
            from .openai.news_enrich import enrich_headlines
            obj = enrich_headlines(headlines, model=cfg["openai"].get("model","gpt-4.1-mini"))
            news_summary = obj.get("summary")
            sentiment = obj.get("sentiment")
            topics = obj.get("topics")

            # SQLite needs a string for summary; model may return a list of bullets
            if isinstance(news_summary, list):
                news_summary = "\n".join([str(x) for x in news_summary])
            elif news_summary is not None:
                news_summary = str(news_summary)

            db.upsert_news_features(date=date, sentiment=sentiment, topics=topics, summary=news_summary)
            if sentiment is not None:
                feat["news_sentiment"] = float(sentiment)

        # 6) Predict with latest model (optional)
        latest_model_row = db.latest_model()
        if latest_model_row is not None:
            artifact = json.loads(latest_model_row["artifact_json"])
            p_up = predict_proba(artifact, feat)
            feat["p_up_10d"] = float(p_up)

        # 7) Signal baseline
        sig = baseline_policy(feat, knobs=cfg.get("signals", {}))
        if "p_up_10d" in feat:
            # modestly nudge confidence
            sig.confidence = float(min(0.99, max(sig.confidence, 0.50 + 0.40*abs(feat["p_up_10d"]-0.5))))
            sig.rationale["p_up_10d"] = feat["p_up_10d"]
            sig.model_version = latest_model_row["model_version"] if latest_model_row is not None else None

        db.upsert_signal(date=date, symbol=spy_sym, regime=sig.regime, action=sig.action, confidence=sig.confidence,
                         rationale=sig.rationale, model_version=sig.model_version)

        # 8) Backtest harness
        spy_prices = db.fetch_prices(spy_sym)
        spy_signals = db.conn.execute("SELECT date, action FROM signals WHERE symbol=? ORDER BY date", (spy_sym,)).fetchall()
        action_map = {r["date"]: r["action"] for r in spy_signals}
        dates = [r["date"] for r in spy_prices]
        closes = [float(r["close"]) for r in spy_prices]
        actions = [action_map.get(d, "NONE_or_SMALL_SIZE") for d in dates]
        bt = simple_backtest(dates, closes, actions)
        db.insert_backtest_run(str(uuid.uuid4()), start=dates[0], end=dates[-1], policy_name="baseline_policy", metrics=bt)

        # 9) Report
        snap = {
            "SPY_close": float(df_close[spy_sym].iloc[-1]),
            "DIA_close": float(df_close[sym_map["DOW"]].iloc[-1]) if sym_map.get("DOW") in df_close.columns else None,
            "QQQ_close": float(df_close[sym_map["NASDAQ"]].iloc[-1]) if sym_map.get("NASDAQ") in df_close.columns else None,
            "GLD_close": float(df_close[sym_map["GOLD"]].iloc[-1]) if sym_map.get("GOLD") in df_close.columns else None,
            "VIX": float(df_close[sym_map["VIX"]].iloc[-1]) if sym_map.get("VIX") in df_close.columns else None,
            "TNX": float(df_close[sym_map["TNX"]].iloc[-1]) if sym_map.get("TNX") in df_close.columns else None,
        }
        report_text = render_report(date, snap, {
            "regime": sig.regime, "action": sig.action, "confidence": sig.confidence, "rationale": sig.rationale
        }, news_summary=news_summary, backtest_metrics=bt)

        if cfg.get("reporting", {}).get("console", True):
            print(report_text)

        slack_cfg = cfg.get("reporting", {}).get("slack", {})
        if slack_cfg.get("enabled", False):
            send_slack(slack_cfg.get("webhook_url", ""), report_text)

        email_cfg = cfg.get("reporting", {}).get("email", {})
        if email_cfg.get("enabled", False):
            subject = f"{email_cfg.get('subject_prefix','[Agent]')} {date} — {sig.regime}"
            send_email(
                smtp_host=email_cfg["smtp_host"],
                smtp_port=int(email_cfg["smtp_port"]),
                smtp_user=email_cfg["smtp_user"],
                to_addr=email_cfg["to"],
                from_addr=email_cfg["from"],
                subject=subject,
                body=report_text
            )

        return report_text
    finally:
        db.close()

def run_intraday(cfg: Dict[str, Any]) -> None:
    print("Intraday run placeholder (extend with intraday table + 5m bars).")

def train_weekly(cfg: Dict[str, Any], horizon_days: int = 10) -> Dict[str, Any]:
    db = DB(cfg["db"]["path"])
    try:
        db.init_schema()
        sym_map = cfg["ingest"]["market"]["symbols"]
        spy_sym = sym_map["SPY"]

        price_rows = db.fetch_prices(spy_sym)
        feat_rows = db.fetch_features(spy_sym)
        feat_by_date = {r["date"]: json.loads(r["feature_json"]) for r in feat_rows}

        dates = [r["date"] for r in price_rows]
        closes = [float(r["close"]) for r in price_rows]
        aligned_feats = [feat_by_date.get(d, {}) for d in dates]

        df = build_training_frame(aligned_feats, closes, horizon_days=horizon_days)
        model, metrics = train_model(df)
        artifact = serialize_model(model)
        ver = model_version()
        db.save_model_artifact(ver, metrics=metrics, artifact=artifact)
        print(f"Trained model {ver}: {metrics}")
        return {"model_version": ver, "metrics": metrics}
    finally:
        db.close()

def run_backtest(cfg: Dict[str, Any], start: str, end: str) -> Dict[str, Any]:
    db = DB(cfg["db"]["path"])
    try:
        sym_map = cfg["ingest"]["market"]["symbols"]
        spy_sym = sym_map["SPY"]
        prices = db.conn.execute(
            "SELECT date, close FROM prices_daily WHERE symbol=? AND date>=? AND date<=? ORDER BY date",
            (spy_sym, start, end)
        ).fetchall()
        signals = db.conn.execute(
            "SELECT date, action FROM signals WHERE symbol=? AND date>=? AND date<=? ORDER BY date",
            (spy_sym, start, end)
        ).fetchall()
        action_map = {r["date"]: r["action"] for r in signals}
        dates = [r["date"] for r in prices]
        closes = [float(r["close"]) for r in prices]
        actions = [action_map.get(d, "NONE_or_SMALL_SIZE") for d in dates]
        bt = simple_backtest(dates, closes, actions)
        print(bt)
        return bt
    finally:
        db.close()
