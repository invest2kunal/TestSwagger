from __future__ import annotations
import feedparser
import datetime as dt
from typing import Dict, Any, List

def fetch_rss_headlines(rss_urls: List[str], max_items_total: int = 150) -> list[Dict[str, Any]]:
    items: list[Dict[str, Any]] = []
    for url in rss_urls:
        feed = feedparser.parse(url)
        source = feed.feed.get("title", url)
        for entry in feed.entries[:50]:
            title = (entry.get("title") or "").strip()
            link = entry.get("link")
            ts = None
            try:
                if entry.get("published_parsed"):
                    ts = dt.datetime(*entry.published_parsed[:6]).isoformat()
                elif entry.get("updated_parsed"):
                    ts = dt.datetime(*entry.updated_parsed[:6]).isoformat()
            except Exception:
                ts = None
            if ts is None:
                ts = dt.datetime.utcnow().replace(microsecond=0).isoformat()
            if title:
                items.append({"ts": ts, "source": source, "title": title, "url": link, "content": None})
            if len(items) >= max_items_total:
                return items
    return items
