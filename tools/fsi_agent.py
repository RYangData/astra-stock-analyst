"""Chat with an agent definition from Anthropic's financial-services repo.

The agent definitions are not committed; ``scripts/fetch_fsi_agents.sh`` builds
``fsi_agents/<slug>/bundle.json`` (system prompt + skills) and a manifest from a
local clone of that repo. If they are absent, ``list_agents()`` is empty and the
web UI hides the section.

Each chat composes the agent's prompt and skills into one system prompt and runs
the conversation through the shared tool loop, with this app's market-data tools
standing in for the paid data connectors the upstream agents assume. Model access
goes through ``tools.llm`` (Anthropic API by default, Bedrock optional).
"""

from __future__ import annotations

import json
from pathlib import Path

from tools import llm

ROOT = Path(__file__).resolve().parent.parent
FSI_DIR = ROOT / "fsi_agents"


def list_agents() -> list[dict]:
    mf = FSI_DIR / "manifest.json"
    return json.loads(mf.read_text()) if mf.exists() else []


def load_bundle(slug: str) -> dict | None:
    fp = FSI_DIR / slug / "bundle.json"
    return json.loads(fp.read_text()) if fp.exists() else None


def _compose_system(bundle: dict) -> str:
    """Agent system prompt + an appendix of its skills, adapted for our stack."""
    parts = [bundle["system_prompt"]]
    if bundle.get("skills"):
        parts.append("\n\n## Your skills (apply the relevant ones)\n")
        for s in bundle["skills"]:
            parts.append(f"\n### Skill: {s['name']}\n{s['body']}")
    # Re-ground the agent: it was written for paid MCP connectors it won't have.
    parts.append(
        "\n\n## Operating context (IMPORTANT — read carefully)\n"
        "You run inside the ASTRA app, not on Claude Cowork. The paid "
        "MCP connectors your instructions reference (FactSet, CapIQ, PitchBook, "
        "Morningstar, CRM, Excel, Box/Egnyte, etc.) are NOT available here. Instead you "
        "have the app's own market-data tools (see the tools list): real fundamentals, "
        "scored coverage, peer comps, sector data, and price history via Financial "
        "Modeling Prep + yfinance. Use those tools for any company/market data. When a "
        "step needs a data source or file system you genuinely don't have, say so plainly "
        "and produce the best analysis you can from available data — never fabricate "
        "numbers, filings, transcripts, or CRM/Excel/file contents. Deliver your output as "
        "a clean, well-structured markdown report (you cannot write Excel/PPTX here — "
        "render tables/sections in markdown instead).\n\n"
        "## Explain your work\n"
        "This runs interactively. As you work, EXPLAIN your reasoning in plain English: "
        "why you chose each assumption, what a number means, the trade-offs, and the key "
        "risks — not just the figures. After any model or analysis, add a short "
        "'**What this means**' takeaway in plain language. Define jargon briefly the first "
        "time you use it. The user can reply to your questions and follow-ups — so it's "
        "fine to ask one round of clarifying questions, but if the user says 'just build "
        "it' or 'standard assumptions', proceed with sensible institutional defaults and "
        "state them rather than waiting."
    )
    return "".join(parts)


# In-memory conversation store: session_id -> {slug, messages, system}. The
# messages list holds SDK tool-use/tool-result blocks (not JSON-serializable),
# so state lives server-side; the client only passes a session_id. Bounded so it
# can't grow unboundedly across a long-lived server.
_SESSIONS: dict[str, dict] = {}
_SESSION_ORDER: list[str] = []
_MAX_SESSIONS = 200


def _new_session_id(slug: str) -> str:
    # No uuid in workflow scripts, but this is normal runtime — uuid is fine here.
    import uuid

    sid = f"{slug}-{uuid.uuid4().hex[:12]}"
    _SESSIONS[sid] = {}
    _SESSION_ORDER.append(sid)
    while len(_SESSION_ORDER) > _MAX_SESSIONS:
        old = _SESSION_ORDER.pop(0)
        _SESSIONS.pop(old, None)
    return sid


def chat_agent(slug: str, message: str, session_id: str | None = None) -> dict:
    """Multi-turn chat with an FSI agent. First call (no session_id) starts a new
    conversation; subsequent calls with the returned session_id continue it — so
    you can answer the agent's clarifying questions and it builds on the context."""
    from agents.toolbox import default_toolbox, run_tool_loop

    new = not session_id or session_id not in _SESSIONS
    if new:
        bundle = load_bundle(slug)
        if not bundle:
            return {"ok": False, "reply": f"Unknown agent: {slug}", "agent": slug}
        session_id = _new_session_id(slug)
        _SESSIONS[session_id] = {
            "slug": slug,
            "name": bundle["name"],
            "system": _compose_system(bundle),
            "messages": [],
        }
    sess = _SESSIONS[session_id]
    before = len(sess["messages"])
    sess["messages"].append({"role": "user", "content": message})

    try:
        reply = run_tool_loop(
            system=sess["system"], messages=sess["messages"], toolbox=default_toolbox(),
            max_turns=10,
        )
    except llm.LLMError as e:
        # roll back this whole turn (user message and any partial tool rounds)
        del sess["messages"][before:]
        return {"ok": False, "reply": f"LLM error: {e}", "agent": slug, "session_id": session_id}

    # Persist the readable transcript so this output is browsable later.
    _persist_turn(session_id, slug, sess.get("name", slug), message, reply)

    return {"ok": True, "reply": reply, "agent": slug,
            "name": sess.get("name", slug), "session_id": session_id}


def _persist_turn(conv_id: str, slug: str, name: str, user_msg: str, reply: str) -> None:
    """Save a user→agent exchange to the conversation store (best-effort)."""
    try:
        from datetime import datetime, timezone

        from store.db import connect, init_db
        from store.repositories import AgentConvRepo

        init_db()
        conn = connect()
        try:
            repo = AgentConvRepo(conn)
            now = datetime.now(timezone.utc)
            repo.ensure(conv_id, slug, name, user_msg, now)
            repo.add_message(conv_id, "user", user_msg, now)
            repo.add_message(conv_id, "agent", reply, now)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - persistence must never break the chat
        pass


def run_agent(slug: str, task: str, max_turns: int = 10) -> dict:
    """One-shot convenience (back-compat) — a single chat turn, no session reuse."""
    r = chat_agent(slug, task)
    return {"ok": r["ok"], "output": r.get("reply", ""), "agent": slug, "name": r.get("name", slug)}


if __name__ == "__main__":
    import sys

    slug = sys.argv[1] if len(sys.argv) > 1 else "market-researcher"
    task = " ".join(sys.argv[2:]) or "Give me a primer on the AI semiconductor sector."
    r = run_agent(slug, task)
    print(f"=== {r.get('name', slug)} ===\n{r['output']}")
