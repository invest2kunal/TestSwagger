from __future__ import annotations
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from .pipeline import run_daily, run_intraday, train_weekly

def run_scheduler(cfg: dict) -> None:
    sched_cfg = cfg.get("scheduler", {})
    tz = cfg.get("app", {}).get("timezone", "America/Chicago")
    scheduler = BlockingScheduler(timezone=tz)

    intraday_minutes = int(sched_cfg.get("intraday_minutes", 15))
    scheduler.add_job(lambda: run_intraday(cfg), IntervalTrigger(minutes=intraday_minutes), id="intraday")

    daily_time = sched_cfg.get("daily_time_local", "16:45")
    hour, minute = [int(x) for x in daily_time.split(":")]
    scheduler.add_job(lambda: run_daily(cfg), CronTrigger(hour=hour, minute=minute), id="daily")

    day = sched_cfg.get("weekly_train_day", "sat").lower()
    wtime = sched_cfg.get("weekly_train_time_local", "10:00")
    wh, wm = [int(x) for x in wtime.split(":")]
    scheduler.add_job(lambda: train_weekly(cfg), CronTrigger(day_of_week=day, hour=wh, minute=wm), id="weekly_train")

    print(f"Scheduler started (TZ={tz}). Intraday={intraday_minutes}m, Daily={daily_time}, Weekly={day} {wtime}")
    scheduler.start()
