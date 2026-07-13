# news-to-podcast-pipeline

**A zero-server pipeline that turns tech news into a personal daily digest — text on Telegram, audio as a private podcast feed. Runs entirely on GitHub Actions. Costs almost nothing.**

I wanted a curated tech briefing for my commute, in my priorities, without another SaaS subscription. So the infrastructure bill is the point: **no server, no database, no queue** — just scheduled workflows, an LLM used surgically, and static files.

> GitHub Actions + Python + Claude (Haiku tier) + TTS + FFmpeg.

---

## Architecture

```mermaid
flowchart LR
    subgraph sources
      R[RSS feeds] 
      H[Hacker News API]
      D[Reddit API]
      N[NewsAPI]
    end
    sources --> F[fetch & dedupe]
    F --> S[hotness scoring<br/>pure Python, no LLM]
    S --> K[Claude Haiku:<br/>summarize top-N only]
    K --> T[Telegram digest]
    K --> A[TTS → FFmpeg concat<br/>→ MP3 episode]
    A --> P[podcast RSS<br/>on GitHub Pages]
```

Everything runs inside scheduled GitHub Actions. State between runs (seen-item IDs, feed history) lives in committed JSON files — the repo *is* the database.

## The design decisions that matter

**1. The LLM is the last step, not the first.**
Fetching, deduplication, and ranking are plain Python. The LLM only sees the top-N items that survived scoring. This one decision cuts LLM cost by ~90% versus "throw everything at the model and let it pick" — and makes the pipeline's behavior predictable.

**2. Hotness scoring without an LLM.**
Score = weighted mix of source authority, cross-source repetition (the same story on HN *and* Reddit *and* RSS is a signal), recency decay, and keyword boosts for my interests (.NET, banking tech, AI engineering). Boring, transparent, tunable — exactly what a ranking function should be.

**3. Haiku-tier model on purpose.**
Summarizing a news item is a small-model job. Using the cheapest capable tier means the whole daily run costs <!-- TODO: real daily cost --> — cheap enough to never think about, which is what keeps a personal tool alive.

**4. Audio as a real podcast feed, not an attachment.**
The MP3 episodes publish to a static RSS feed on GitHub Pages, so any podcast app subscribes to it like a normal show. TTS renders per-section, FFmpeg concatenates with short pauses. My commute now starts with my own briefing.

**5. Specs written as agent-executable handoffs.**
Every feature of this pipeline was specified with explicit inputs, outputs, and Definition-of-Done before implementation — the format works equally well for delegating to a human, an AI coding agent, or future-me. The spec style is half the reason the project survived being a side project.

## Sample digest

See [`examples/sample-digest.md`](examples/sample-digest.md) and [`examples/sample-episode-notes.md`](examples/sample-episode-notes.md).

<!-- TODO: drop in one redacted real digest + one episode note -->

## Quickstart

```bash
git clone https://github.com/<you>/news-to-podcast-pipeline
# 1. Set repo secrets: ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, NEWSAPI_KEY
# 2. Edit config/sources.yml (your feeds) and config/interests.yml (your keyword boosts)
# 3. Enable GitHub Pages on /docs for the podcast feed
# 4. The scheduled workflow does the rest (see .github/workflows/daily.yml)
```

No server to deploy. Fork it, set secrets, own your news.

## What I learned

- **Constraints are a feature.** "No server allowed" forced every design toward simplicity: files as state, static hosting, schedulers instead of daemons. The result is a system with effectively zero ops burden — it has run unattended since launch.
- **Cost engineering is an architecture skill now.** Where the LLM sits in the pipeline changed the bill by an order of magnitude. In 2026, "which model, at which step, seeing how much context" is a design decision on par with choosing a database.
- **Committed-JSON state has limits.** It's perfect at personal scale; it would be wrong past a few thousand items per day or with concurrent writers. Knowing where a pattern breaks is half of owning it.
- **The 14-years-in-banking reflex helped:** idempotent runs (re-running a day must not double-send), explicit dedupe keys, and DoD-first specs — habits from payment systems, transplanted to a hobby pipeline.

## Roadmap

- [ ] Weekly "what mattered" retrospective episode
- [ ] Vietnamese-language digest track
- [ ] Per-source quality feedback loop (my thumbs-up/down tunes source weights)

## License

MIT
