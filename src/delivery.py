"""Summarize (Haiku, ONE batched call), Telegram digest, audio episode, podcast RSS.

Cost design: the model is the LAST step, sees only the top-N survivors, and the
cheapest capable tier does the job — summarizing a headline is a small-model task.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import subprocess
from pathlib import Path

MODEL_CHEAP = os.getenv("MODEL_CHEAP", "claude-haiku-4-5-20251001")


# ---------------- summarize ----------------

def summarize(items: list[dict]) -> list[dict]:
    """One batched call: top-N items in, [{title, summary, why_it_matters}] out."""
    if not items:
        return []
    import anthropic

    payload = [{"n": i + 1, "title": it["title"], "snippet": it.get("summary", "")[:300]}
               for i, it in enumerate(items)]
    prompt = (
        "Summarize each tech news item for a senior .NET engineer's morning digest.\n"
        "For every item return: 2-sentence summary + one line why_it_matters "
        "(practical angle: architecture, .NET, banking tech, AI engineering).\n"
        "Reply with ONLY a JSON array like "
        '[{"n": 1, "summary": "...", "why_it_matters": "..."}].\n\n'
        + json.dumps(payload, ensure_ascii=False)
    )
    client = anthropic.Anthropic()
    resp = client.messages.create(model=MODEL_CHEAP, max_tokens=3000,
                                  messages=[{"role": "user", "content": prompt}])
    raw = "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    start, end = raw.find("["), raw.rfind("]")
    parsed = json.loads(raw[start:end + 1])
    by_n = {p["n"]: p for p in parsed}
    for i, it in enumerate(items):
        p = by_n.get(i + 1, {})
        it["ai_summary"] = p.get("summary", it.get("summary", ""))
        it["why_it_matters"] = p.get("why_it_matters", "")
    return items


# ---------------- telegram digest ----------------

def format_digest(items: list[dict], date_str: str) -> str:
    lines = [f"📰 <b>Daily tech digest — {date_str}</b>", ""]
    for i, it in enumerate(items, 1):
        title = html.escape(it["title"])
        lines.append(f"<b>{i}. <a href=\"{it['link']}\">{title}</a></b>  ·  score {it.get('score', '?')}")
        if it.get("ai_summary"):
            lines.append(html.escape(it["ai_summary"]))
        if it.get("why_it_matters"):
            lines.append(f"💡 {html.escape(it['why_it_matters'])}")
        lines.append("")
    return "\n".join(lines).strip()


def send_digest(text: str) -> None:
    import requests
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                            "disable_web_page_preview": True},
                      timeout=15)
    r.raise_for_status()


# ---------------- audio episode ----------------

def build_episode(items: list[dict], out_dir: Path, date_str: str,
                  voice: str = "en-US-GuyNeural") -> Path | None:
    """TTS per section -> ffmpeg concat -> one MP3. Skips gracefully if tools missing."""
    try:
        import edge_tts  # noqa: F401
    except ImportError:
        print("  [audio] edge-tts not installed — skipping episode (pip install edge-tts)")
        return None
    if subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0:
        print("  [audio] ffmpeg not found — skipping episode")
        return None

    import asyncio
    import edge_tts

    out_dir.mkdir(parents=True, exist_ok=True)
    parts: list[Path] = []

    async def tts(text: str, path: Path) -> None:
        await edge_tts.Communicate(text, voice).save(str(path))

    script_parts = [f"Your tech digest for {date_str}."]
    for i, it in enumerate(items, 1):
        script_parts.append(
            f"Story {i}. {it['title']}. {it.get('ai_summary', '')} "
            f"Why it matters: {it.get('why_it_matters', '')}"
        )
    script_parts.append("That is all for today. Links are in the text digest.")

    for i, chunk in enumerate(script_parts):
        p = out_dir / f"part_{i:02d}.mp3"
        asyncio.run(tts(chunk, p))
        parts.append(p)

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.name}'" for p in parts), encoding="utf-8")
    episode = out_dir / f"episode-{date_str}.mp3"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(concat_list), "-c", "copy", str(episode)],
                   cwd=out_dir, capture_output=True, check=True)
    for p in parts:
        p.unlink(missing_ok=True)
    concat_list.unlink(missing_ok=True)
    return episode


# ---------------- podcast RSS ----------------

def write_podcast_rss(docs_dir: Path, episodes: list[dict],
                      base_url: str, title: str = "My Daily Tech Digest") -> Path:
    """Minimal valid podcast RSS into docs/podcast/feed.xml (GitHub Pages serves it)."""
    items_xml = []
    for ep in episodes[:30]:
        items_xml.append(
            "<item>"
            f"<title>{html.escape(ep['title'])}</title>"
            f"<pubDate>{ep['pub_date']}</pubDate>"
            f"<enclosure url=\"{base_url}/{ep['file']}\" type=\"audio/mpeg\"/>"
            f"<guid>{base_url}/{ep['file']}</guid>"
            "</item>"
        )
    rss = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
        "<rss version=\"2.0\"><channel>"
        f"<title>{html.escape(title)}</title>"
        f"<link>{base_url}</link>"
        "<description>Personal daily tech digest, generated by news-to-podcast-pipeline.</description>"
        + "".join(items_xml) +
        "</channel></rss>"
    )
    docs_dir.mkdir(parents=True, exist_ok=True)
    feed = docs_dir / "feed.xml"
    feed.write_text(rss, encoding="utf-8")
    return feed


def utc_now_rfc2822() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
