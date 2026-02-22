from __future__ import annotations
import argparse
from agent.ingest.single_symbol import fetch_symbol_daily

from dotenv import load_dotenv
load_dotenv()
from agent.pipeline_symbol import compute_signal_for_symbol
from agent.config import Config
from agent.logging_utils import setup_logging
from agent.db import DB
from agent.pipeline import run_daily, run_intraday, train_weekly, run_backtest
from agent.scheduler import run_scheduler
from agent.ingest.single_symbol import fetch_symbol_daily
from agent.ingest.market import to_db_rows
def main():
    parser = argparse.ArgumentParser(description="SPYAgentOpenAIBased")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest-symbol")
    pcs = sub.add_parser("compute-signal")
    pcs.add_argument("--symbol", required=True)
    p.add_argument("--symbol", required=True)
    p.add_argument("--period", default="2y")
    sub.add_parser("init-db")
    sub.add_parser("run-daily")
    sub.add_parser("run-intraday")
    sub.add_parser("train-weekly")
    sub.add_parser("run-scheduler")
    sub.add_parser("run-ui")
    pbt = sub.add_parser("backtest")
    pbt.add_argument("--start", required=True)
    pbt.add_argument("--end", required=True)

    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    cfg = Config.load(args.config).raw
    setup_logging(cfg.get("app", {}).get("log_level", "INFO"))

    if args.cmd == "init-db":
        db = DB(cfg["db"]["path"])
        db.init_schema()
        db.close()
        print(f"Initialized DB at {cfg['db']['path']}")
        return

    if args.cmd == "run-daily":
        run_daily(cfg); return
    if args.cmd == "run-intraday":
        run_intraday(cfg); return
    if args.cmd == "train-weekly":
        train_weekly(cfg); return
    if args.cmd == "run-scheduler":
        run_scheduler(cfg); return
    if args.cmd == "backtest":
        run_backtest(cfg, start=args.start, end=args.end); return
    if args.cmd == "run-ui":
        import subprocess
        subprocess.run(["streamlit", "run", "agent/ui/app.py"], check=True)
        return
    if args.cmd == "ingest-symbol":
        db = DB(cfg["db"]["path"])
        db.init_schema()
        sym = args.symbol.upper().strip()
        bars = fetch_symbol_daily(sym, period=args.period)

        if bars is None or bars.empty:
            print(f"Ingest FAILED for {sym}: 0 rows (Yahoo may be blocked; Stooq may not have the ticker).")
            db.close()
            return

        db.upsert_prices_daily(to_db_rows(bars, source="yahoo_or_stooq_single"))
        db.close()
        print(f"Ingested {sym}: {len(bars)} rows")
        return
    if args.cmd == "compute-signal":
        out = compute_signal_for_symbol(cfg, args.symbol)
        print(out)
        return
if __name__ == "__main__":
    main()
