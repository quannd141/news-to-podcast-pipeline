"""Hotness scoring + dedupe — plain Python, no LLM.

This is the pipeline's editorial judgment, kept deliberately boring:
    score = source_authority
          + cross_source_bonus   (same story on HN *and* Reddit *and* RSS = signal)
          + recency_decay        (exponential, half-life via TAU_HOURS)
          + keyword_boosts       (my interests, from config/interests.yml)

Transparent and tunable — exactly what a ranking function should be.
The LLM never sees anything that didn't survive this ranking (that ordering
decision cuts LLM cost by ~90% vs "send everything to the model").
"""

from __future__ import annotations

import math
import re
import time

TAU_HOURS = 18.0          # recency half-life-ish constant
CROSS_SOURCE_BONUS = 2.5  # per extra source carrying the same story
RECENCY_WEIGHT = 3.0

_norm_re = re.compile(r"[^a-z0-9\s]+")


def normalize_title(title: str) -> str:
    """Lowercase, strip punctuation/noise — the dedupe key space."""
    t = _norm_re.sub(" ", (title or "").lower())
    return " ".join(t.split())


def title_tokens(title: str) -> set[str]:
    stop = {"the", "a", "an", "of", "to", "in", "for", "and", "on", "is", "with", "at", "by"}
    return {w for w in normalize_title(title).split() if w not in stop and len(w) > 2}


def similar(a: str, b: str, threshold: float = 0.6) -> bool:
    """Token-overlap similarity (Jaccard). Cheap, good enough for headlines."""
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb:
        return False
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union >= threshold


def dedupe(items: list[dict]) -> list[dict]:
    """Merge near-duplicate stories across sources.

    Keeps the first occurrence as canonical; every merged duplicate increments
    cross_sources (which the scorer rewards) and contributes its link.
    """
    kept: list[dict] = []
    for it in items:
        merged = False
        for k in kept:
            if similar(it.get("title", ""), k.get("title", "")):
                k["cross_sources"] = k.get("cross_sources", 1) + 1
                k.setdefault("alt_links", []).append(it.get("link", ""))
                merged = True
                break
        if not merged:
            it.setdefault("cross_sources", 1)
            kept.append(it)
    return kept


def score(item: dict, source_weights: dict[str, float],
          keyword_boosts: dict[str, float], now: float | None = None) -> float:
    now = now or time.time()
    s = float(source_weights.get(item.get("source", ""), 1.0))

    s += CROSS_SOURCE_BONUS * (item.get("cross_sources", 1) - 1)

    age_hours = max(0.0, (now - float(item.get("published_ts", now))) / 3600.0)
    s += RECENCY_WEIGHT * math.exp(-age_hours / TAU_HOURS)

    # Normalize keywords through the same pipe as the haystack (".net" -> "net"),
    # then word-boundary match so "net" does not fire on "network".
    haystack = " " + normalize_title(item.get("title", "") + " " + item.get("summary", "")) + " "
    for kw, boost in keyword_boosts.items():
        nk = normalize_title(kw)
        if nk and f" {nk} " in haystack:
            s += float(boost)
    return round(s, 3)


def rank(items: list[dict], source_weights: dict[str, float],
         keyword_boosts: dict[str, float], top_n: int = 8,
         seen_ids: set[str] | None = None, now: float | None = None) -> list[dict]:
    """Dedupe -> drop already-seen -> score -> top N."""
    seen_ids = seen_ids or set()
    fresh = [i for i in dedupe(items) if i.get("id") not in seen_ids]
    for i in fresh:
        i["score"] = score(i, source_weights, keyword_boosts, now)
    fresh.sort(key=lambda i: i["score"], reverse=True)
    return fresh[:top_n]
