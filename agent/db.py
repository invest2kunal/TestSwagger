from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional, Dict
import json
import datetime as dt

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS prices_daily (
  date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  open REAL,
  high REAL,
  low REAL,
  close REAL,
  volume REAL,
  source TEXT,
  inserted_at TEXT NOT NULL,
  PRIMARY KEY (date, symbol)
);

CREATE TABLE IF NOT EXISTS features_daily (
  date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  feature_json TEXT NOT NULL,
  inserted_at TEXT NOT NULL,
  PRIMARY KEY (date, symbol)
);

CREATE TABLE IF NOT EXISTS news_raw (
  ts TEXT NOT NULL,
  source TEXT,
  title TEXT NOT NULL,
  url TEXT,
  content TEXT,
  inserted_at TEXT NOT NULL,
  PRIMARY KEY (ts, title)
);

CREATE TABLE IF NOT EXISTS news_features (
  date TEXT NOT NULL PRIMARY KEY,
  sentiment REAL,
  topics_json TEXT,
  summary TEXT,
  inserted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS signals (
  date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  regime TEXT NOT NULL,
  action TEXT NOT NULL,
  confidence REAL NOT NULL,
  rationale_json TEXT,
  model_version TEXT,
  inserted_at TEXT NOT NULL,
  PRIMARY KEY (date, symbol)
);

CREATE TABLE IF NOT EXISTS model_artifacts (
  model_version TEXT NOT NULL PRIMARY KEY,
  trained_at TEXT NOT NULL,
  metrics_json TEXT,
  artifact_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backtest_runs (
  run_id TEXT NOT NULL PRIMARY KEY,
  start TEXT NOT NULL,
  end TEXT NOT NULL,
  policy_name TEXT NOT NULL,
  metrics_json TEXT NOT NULL,
  inserted_at TEXT NOT NULL
);
"""

def utcnow_iso() -> str:
    return dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

class DB:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row

    def close(self):
        self.conn.close()

    def init_schema(self):
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def list_symbols(self) -> list[str]:
        cur = self.conn.execute("SELECT DISTINCT symbol FROM prices_daily ORDER BY symbol")
        return [r["symbol"] for r in cur.fetchall()]

    def upsert_prices_daily(self, rows: Iterable[Dict[str, Any]]):
        sql = """INSERT INTO prices_daily(date, symbol, open, high, low, close, volume, source, inserted_at)
                 VALUES(?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(date, symbol) DO UPDATE SET
                   open=excluded.open, high=excluded.high, low=excluded.low,
                   close=excluded.close, volume=excluded.volume, source=excluded.source,
                   inserted_at=excluded.inserted_at
              """
        data = [(r["date"], r["symbol"], r.get("open"), r.get("high"), r.get("low"), r.get("close"),
                 r.get("volume"), r.get("source", "unknown"), utcnow_iso()) for r in rows]
        self.conn.executemany(sql, data)
        self.conn.commit()

    def upsert_features_daily(self, date: str, symbol: str, features: Dict[str, Any]):
        sql = """INSERT INTO features_daily(date, symbol, feature_json, inserted_at)
                 VALUES(?,?,?,?)
                 ON CONFLICT(date, symbol) DO UPDATE SET
                   feature_json=excluded.feature_json,
                   inserted_at=excluded.inserted_at
              """
        self.conn.execute(sql, (date, symbol, json.dumps(features, ensure_ascii=False), utcnow_iso()))
        self.conn.commit()

    def insert_news_raw(self, ts: str, source: str, title: str, url: str | None, content: str | None):
        sql = """INSERT OR IGNORE INTO news_raw(ts, source, title, url, content, inserted_at)
                 VALUES(?,?,?,?,?,?)
              """
        self.conn.execute(sql, (ts, source, title, url, content, utcnow_iso()))
        self.conn.commit()

    def upsert_news_features(self, date: str, sentiment: float | None, topics: Dict[str, Any] | None, summary: str | None):
        sql = """INSERT INTO news_features(date, sentiment, topics_json, summary, inserted_at)
                 VALUES(?,?,?,?,?)
                 ON CONFLICT(date) DO UPDATE SET
                   sentiment=excluded.sentiment,
                   topics_json=excluded.topics_json,
                   summary=excluded.summary,
                   inserted_at=excluded.inserted_at
              """
        self.conn.execute(sql, (date, sentiment, json.dumps(topics or {}, ensure_ascii=False), summary, utcnow_iso()))
        self.conn.commit()

    def upsert_signal(self, date: str, symbol: str, regime: str, action: str, confidence: float,
                      rationale: Dict[str, Any], model_version: str | None):
        sql = """INSERT INTO signals(date, symbol, regime, action, confidence, rationale_json, model_version, inserted_at)
                 VALUES(?,?,?,?,?,?,?,?)
                 ON CONFLICT(date, symbol) DO UPDATE SET
                   regime=excluded.regime, action=excluded.action, confidence=excluded.confidence,
                   rationale_json=excluded.rationale_json, model_version=excluded.model_version,
                   inserted_at=excluded.inserted_at
              """
        self.conn.execute(sql, (date, symbol, regime, action, confidence, json.dumps(rationale, ensure_ascii=False),
                               model_version, utcnow_iso()))
        self.conn.commit()

    def save_model_artifact(self, model_version: str, metrics: Dict[str, Any], artifact: Dict[str, Any]):
        sql = """INSERT INTO model_artifacts(model_version, trained_at, metrics_json, artifact_json)
                 VALUES(?,?,?,?)
                 ON CONFLICT(model_version) DO UPDATE SET
                   trained_at=excluded.trained_at, metrics_json=excluded.metrics_json, artifact_json=excluded.artifact_json
              """
        self.conn.execute(sql, (model_version, utcnow_iso(), json.dumps(metrics), json.dumps(artifact)))
        self.conn.commit()

    def insert_backtest_run(self, run_id: str, start: str, end: str, policy_name: str, metrics: Dict[str, Any]):
        sql = """INSERT OR REPLACE INTO backtest_runs(run_id, start, end, policy_name, metrics_json, inserted_at)
                 VALUES(?,?,?,?,?,?)
              """
        self.conn.execute(sql, (run_id, start, end, policy_name, json.dumps(metrics), utcnow_iso()))
        self.conn.commit()

    # Queries
    def fetch_prices(self, symbol: str):
        cur = self.conn.execute("SELECT * FROM prices_daily WHERE symbol=? ORDER BY date", (symbol,))
        return cur.fetchall()

    def fetch_features(self, symbol: str):
        cur = self.conn.execute("SELECT * FROM features_daily WHERE symbol=? ORDER BY date", (symbol,))
        return cur.fetchall()

    def latest_news_titles_for_date(self, date: str, limit: int = 50):
        cur = self.conn.execute("""
          SELECT title FROM news_raw
          WHERE substr(ts,1,10)=?
          ORDER BY ts DESC
          LIMIT ?
        """, (date, limit))
        return [r["title"] for r in cur.fetchall()]

    def latest_model(self):
        cur = self.conn.execute("SELECT * FROM model_artifacts ORDER BY trained_at DESC LIMIT 1")
        return cur.fetchone()
