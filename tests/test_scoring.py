"""Unit tests for the pipeline's editorial judgment (pure logic, no network)."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import scoring

def test_dedupe_merges_same_story():
    items = [
        {"id": "a", "title": "Kubernetes 1.34 released with sidecar improvements", "source": "hn"},
        {"id": "b", "title": "Kubernetes 1.34 is released: sidecar improvements", "source": "rss"},
        {"id": "c", "title": "Completely different story about databases", "source": "hn"},
    ]
    out = scoring.dedupe(items)
    assert len(out) == 2, f"expected merge to 2, got {len(out)}"
    assert out[0]["cross_sources"] == 2

def test_cross_source_beats_single_source():
    now = time.time()
    weights, boosts = {"hn": 1.0}, {}
    single = {"id": "s", "title": "story one", "source": "hn", "published_ts": now, "cross_sources": 1}
    double = {"id": "d", "title": "story two", "source": "hn", "published_ts": now, "cross_sources": 2}
    assert scoring.score(double, weights, boosts, now) > scoring.score(single, weights, boosts, now)

def test_recency_decays():
    weights, boosts = {}, {}
    now = time.time()
    fresh = {"id": "f", "title": "x", "source": "s", "published_ts": now}
    old = {"id": "o", "title": "x", "source": "s", "published_ts": now - 48 * 3600}
    assert scoring.score(fresh, weights, boosts, now) > scoring.score(old, weights, boosts, now)

def test_keyword_boost_applies():
    now = time.time()
    it = {"id": "k", "title": "New .NET release", "source": "s", "published_ts": now}
    base = scoring.score(it, {}, {}, now)
    boosted = scoring.score(it, {}, {".net": 2.0}, now)
    assert abs(boosted - base - 2.0) < 0.001

def test_seen_filter_and_topn():
    now = time.time()
    a = ["kubernetes", "postgres", "react", "terraform", "kafka",
         "redis", "blazor", "grafana", "envoy", "fastapi"]
    b = ["scaling", "indexes", "hooks", "modules", "streams",
         "caching", "components", "dashboards", "proxies", "routing"]
    items = [{"id": f"i{n}", "title": f"{a[n]} {b[n]} guide",
              "source": "s", "published_ts": now} for n in range(10)]
    top = scoring.rank(items, {}, {}, top_n=3, seen_ids={"i0", "i1"}, now=now)
    assert len(top) == 3
    assert all(t["id"] not in {"i0", "i1"} for t in top)

if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn(); print(f"  ✓ {fn.__name__}")
    print(f"ALL {len(fns)} TESTS PASSED")
