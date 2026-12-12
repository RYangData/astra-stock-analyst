"""'Why did it move' — online news-driven explanation of a stock's recent move.

Uses the Firecrawl CLI (web search, authenticated separately) to pull fresh
headlines, then summarises them with the LLM into a 1-2 sentence cause. This is
the genuinely-online path (the Bedrock path has no web search). Degrades to the
deterministic move stat if Firecrawl or the LLM is unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

from tools import llm

# Resolve the firecrawl binary even under a minimal launchd PATH (Homebrew dirs).
_FIRECRAWL = (
    shutil.which("firecrawl")
    or next((p for p in ("/opt/homebrew/bin/firecrawl", "/usr/local/bin/firecrawl")
             if os.path.exists(p)), None)
)
# firecrawl is a Node CLI — its subprocess needs `node` on PATH. Under launchd the
# inherited PATH is minimal, so enrich it with the common Homebrew/local dirs.
_ENV = {**os.environ, "PATH": os.pathsep.join([
    "/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "/usr/bin:/bin"),
])}


def _firecrawl_search(query: str, limit: int = 5, timeout: int = 45) -> list[dict]:
    """Run `firecrawl search` and return result dicts (title/url/snippet). Best-effort."""
    if not _FIRECRAWL:
        return []
    try:
        proc = subprocess.run(
            [_FIRECRAWL, "search", query, "--limit", str(limit), "--json", "--tbs", "qdr:w"],
            capture_output=True, text=True, timeout=timeout, env=_ENV,
        )
    except Exception:  # noqa: BLE001 - firecrawl missing / network / timeout
        return []
    out = proc.stdout.strip()
    if not out:
        return []
    # The CLI may emit progress lines; grab the JSON payload.
    start = out.find("{")
    if start < 0:
        start = out.find("[")
    if start < 0:
        return []
    try:
        data = json.loads(out[start:])
    except json.JSONDecodeError:
        return []
    # Firecrawl shape: {"success":true,"data":{"web":[...]}}; tolerate variants.
    items = []
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        d = data.get("data", data)
        if isinstance(d, dict):
            items = d.get("web") or d.get("results") or d.get("news") or []
        elif isinstance(d, list):
            items = d
    results = []
    for it in items[:limit]:
        if not isinstance(it, dict):
            continue
        results.append({
            "title": it.get("title") or it.get("metadata", {}).get("title", ""),
            "url": it.get("url") or it.get("metadata", {}).get("sourceURL", ""),
            "snippet": (it.get("description") or it.get("snippet")
                        or (it.get("markdown") or "")[:300]),
        })
    return results


def why_moved(ticker: str, change_pct: float | None = None, window: str = "today") -> dict:
    """Return {summary, sources} explaining the recent move. Online via Firecrawl."""
    direction = ""
    if change_pct is not None:
        direction = f" (down {abs(change_pct):.1f}%)" if change_pct < 0 else f" (up {change_pct:.1f}%)"
    query = f"{ticker} stock {window} why {'fell' if (change_pct or 0) < 0 else 'rose'} news"

    results = _firecrawl_search(query)
    if not results:
        return {
            "summary": f"No fresh news found for {ticker}{direction}. The move may be "
                       f"sector/market drift rather than a single catalyst.",
            "sources": [],
        }

    headlines = "\n".join(f"- {r['title']} ({r['url']})\n  {r['snippet']}" for r in results)
    prompt = (
        f"The stock {ticker} moved {window}{direction}. Based ONLY on these search results, "
        f"explain in 1-2 sentences the most likely reason for the move. If the results don't "
        f"clearly explain it, say it looks like broader sector/market movement. Do not invent "
        f"numbers or events.\n\nRESULTS:\n{headlines}"
    )
    try:
        summary = llm.complete(prompt, max_tokens=220)
    except llm.LLMError as e:
        summary = f"(Summary unavailable: {e})"
    return {
        "summary": summary,
        "sources": [{"title": r["title"], "url": r["url"]} for r in results if r["url"]][:4],
    }
