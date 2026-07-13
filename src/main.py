#!/usr/bin/env python3
"""news-to-podcast-pipeline — main entry.

    python -m src.main                 # full daily run (needs keys)
    python -m src.main --skip-audio    # text digest only
    python -m src.main --dry-run       # fixtures, no network, no keys — CI smoke test

State between runs lives in committed JSON (state/seen.json): the repo IS the database.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from . import scoring

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "seen.json"
DOCS = ROOT / "docs" / "podcast"

FIXTURE_ITEMS = [
    {"id": "hn:1", "title": "Kubernetes 1.34 released with sidecar improvements",
     "link": "https://example.com/k8s", "summary": "", "source": "hackernews",
     "published_ts": time.time() - 3600},
    {"id": "rss:2", "title": "Kubernetes 1.34 is out: sidecars, finally",
     "link": "https://example.com/k8s2", "summary": "Release notes overview",
     "source": "devblog", "published_ts": time.time() - 7200},
    {"id": "reddit:3", "title": ".NET 10 preview improves container memory limits handling",
     "link": "https://example.com/dotnet", "summary": "GC now reads cgroup v2 better",
     "source": "reddit/dotnet", "published_ts": time.time() - 5400},
    {"id": "newsapi:4", "title": "Major bank announces open banking API platform",
     "link": "https://example.com/bank", "summary": "Fintech partners get sandbox access",
     "source": "newsapi", "published_ts": time.time() - 86400},
    {"id": "hn:5", "title": "Show HN: I built a multi-agent research pipeline",
     "link": "https://example.com/agents", "summary": "Anthropic SDK, adversarial critique",
     "source": "hackernews", "published_ts": time.time() - 1800},
]


def load_config():
    import yaml
    sources = yaml.safe_load((ROOT / "config" / "sources.yml").read_text(encoding="utf-8"))
    interests = yaml.safe_load((ROOT / "config" / "interests.yml").read_text(encoding="utf-8"))
    return sources, interests


def load_seen() -> set[str]:
    if STATE.exists():
        return set(json.loads(STATE.read_text(encoding="utf-8")).get("ids", []))
    return set()


def save_seen(seen: set[str], new_ids: list[str], keep: int = 5000) -> None:
    ids = (list(seen) + new_ids)[-keep:]
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"ids": ids, "updated": dt.datetime.now(dt.timezone.utc).isoformat()},
                                indent=2), encoding="utf-8")


def collect(sources: dict, dry_run: bool) -> list[dict]:
    if dry_run:
        return list(FIXTURE_ITEMS)
    import os
    from . import fetchers
    items = []
    items += fetchers.fetch_rss(sources.get("rss", []))
    items += fetchers.fetch_hackernews(sources.get("hackernews_limit", 25))
    items += fetchers.fetch_reddit(sources.get("reddit_subs", []))
    items += fetchers.fetch_newsapi(os.getenv("NEWSAPI_KEY"), sources.get("newsapi_query", "technology"))
    return items


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="fixtures, no network/API")
    ap.add_argument("--skip-audio", action="store_true")
    ap.add_argument("--top", type=int, default=None, help="override top-N")
    args = ap.parse_args()

    sources, interests = load_config()
    top_n = args.top or int(interests.get("top_n", 8))
    date_str = dt.date.today().isoformat()

    print(f"[1/5] fetch ({'fixtures' if args.dry_run else 'live'})")
    items = collect(sources, args.dry_run)
    print(f"      {len(items)} raw items")

    print("[2/5] rank (dedupe -> seen-filter -> score)")
    seen = load_seen() if not args.dry_run else set()
    top = scoring.rank(items, interests.get("source_weights", {}),
                       interests.get("keyword_boosts", {}), top_n=top_n, seen_ids=seen)
    for it in top:
        print(f"      {it['score']:>6}  [{it['source']}] {it['title'][:70]}")
    if not top:
        print("      nothing new today — done"); return 0

    print("[3/5] summarize (one batched cheap-model call)")
    if args.dry_run:
        for it in top:
            it["ai_summary"] = "(dry-run) Two-sentence summary would appear here."
            it["why_it_matters"] = "(dry-run) practical angle for a .NET lead."
    else:
        from .delivery import summarize
        summarize(top)

    print("[4/5] deliver digest")
    from .delivery import format_digest, send_digest
    digest = format_digest(top, date_str)
    if args.dry_run:
        print("----- digest preview -----")
        print(digest[:800])
        print("--------------------------")
    else:
        send_digest(digest)
        save_seen(seen, [i["id"] for i in top])

    print("[5/5] audio episode")
    if args.skip_audio or args.dry_run:
        print("      skipped")
    else:
        from .delivery import build_episode, write_podcast_rss, utc_now_rfc2822
        ep = build_episode(top, DOCS, date_str)
        if ep:
            episodes_idx = DOCS / "episodes.json"
            eps = json.loads(episodes_idx.read_text(encoding="utf-8")) if episodes_idx.exists() else []
            eps.insert(0, {"title": f"Tech digest {date_str}", "file": ep.name,
                           "pub_date": utc_now_rfc2822()})
            episodes_idx.write_text(json.dumps(eps, indent=2), encoding="utf-8")
            base = sources.get("pages_base_url", "https://example.github.io/news-to-podcast-pipeline/podcast")
            write_podcast_rss(DOCS, eps, base)
            print(f"      episode: {ep.name}, feed updated")

    print("done ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
