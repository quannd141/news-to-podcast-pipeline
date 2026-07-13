"""Source fetchers. Every fetcher returns the same shape:

    {"id", "title", "link", "summary", "source", "published_ts"}

so the rest of the pipeline never cares where a story came from.
All network errors degrade gracefully (a dead feed must not kill the digest).
"""

from __future__ import annotations

import time

import requests

UA = {"User-Agent": "news-to-podcast-pipeline/1.0 (personal digest bot)"}
TIMEOUT = 20


def fetch_rss(feeds: list[dict]) -> list[dict]:
    import feedparser  # lazy: dry-run has no network deps
    items = []
    for feed in feeds:
        try:
            parsed = feedparser.parse(feed["url"])
            for e in parsed.entries[:20]:
                ts = time.mktime(e.published_parsed) if getattr(e, "published_parsed", None) else time.time()
                items.append({
                    "id": f"rss:{e.get('id', e.get('link', ''))}",
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "summary": e.get("summary", "")[:500],
                    "source": feed.get("name", "rss"),
                    "published_ts": ts,
                })
        except Exception as ex:  # noqa: BLE001 — one dead feed must not kill the run
            print(f"  [rss] {feed.get('name')}: skipped ({ex.__class__.__name__})")
    return items


def fetch_hackernews(limit: int = 25) -> list[dict]:
    try:
        ids = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json",
                           headers=UA, timeout=TIMEOUT).json()[:limit]
        items = []
        for i in ids:
            it = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json",
                              headers=UA, timeout=TIMEOUT).json() or {}
            if it.get("type") != "story" or not it.get("title"):
                continue
            items.append({
                "id": f"hn:{i}",
                "title": it["title"],
                "link": it.get("url", f"https://news.ycombinator.com/item?id={i}"),
                "summary": "",
                "source": "hackernews",
                "published_ts": float(it.get("time", time.time())),
            })
        return items
    except Exception as ex:  # noqa: BLE001
        print(f"  [hn] skipped ({ex.__class__.__name__})")
        return []


def fetch_reddit(subreddits: list[str], limit: int = 15) -> list[dict]:
    items = []
    for sub in subreddits:
        try:
            data = requests.get(
                f"https://www.reddit.com/r/{sub}/top.json?t=day&limit={limit}",
                headers=UA, timeout=TIMEOUT).json()
            for child in data.get("data", {}).get("children", []):
                p = child.get("data", {})
                items.append({
                    "id": f"reddit:{p.get('id')}",
                    "title": p.get("title", ""),
                    "link": "https://www.reddit.com" + p.get("permalink", ""),
                    "summary": (p.get("selftext") or "")[:500],
                    "source": f"reddit/{sub}",
                    "published_ts": float(p.get("created_utc", time.time())),
                })
        except Exception as ex:  # noqa: BLE001
            print(f"  [reddit/{sub}] skipped ({ex.__class__.__name__})")
    return items


def fetch_newsapi(api_key: str | None, query: str, limit: int = 20) -> list[dict]:
    if not api_key:
        return []
    try:
        data = requests.get(
            "https://newsapi.org/v2/everything",
            params={"q": query, "sortBy": "publishedAt", "pageSize": limit, "language": "en"},
            headers={**UA, "X-Api-Key": api_key}, timeout=TIMEOUT).json()
        items = []
        for a in data.get("articles", []):
            ts = time.time()
            if a.get("publishedAt"):
                try:
                    ts = time.mktime(time.strptime(a["publishedAt"], "%Y-%m-%dT%H:%M:%SZ"))
                except ValueError:
                    pass
            items.append({
                "id": f"newsapi:{a.get('url')}",
                "title": a.get("title", ""),
                "link": a.get("url", ""),
                "summary": (a.get("description") or "")[:500],
                "source": "newsapi",
                "published_ts": ts,
            })
        return items
    except Exception as ex:  # noqa: BLE001
        print(f"  [newsapi] skipped ({ex.__class__.__name__})")
        return []
