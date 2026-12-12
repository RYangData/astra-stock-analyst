"""Orchestrator: the analyst agent behind the dashboard Chat view and the CLI.

A Claude tool-use loop over every capability in ``agents.capabilities``. The
specialised behaviour lives in the tools; this agent decides which to call.

Usage:
    from agents.orchestrator import Orchestrator
    Orchestrator().ask("compare NVDA and AMD on forward P/E and guidance")
"""

from __future__ import annotations

from agents.priming import opening_turn
from agents.toolbox import Toolbox, default_toolbox, run_tool_loop
from tools import llm

SYSTEM = (
    "You are a fundamental equity analyst. Answer questions about stocks by calling "
    "tools, never by guessing numbers. The metrics that matter here: P/E, forward P/E "
    "(compression is bullish), PEG, revenue growth YoY, operating margin, backlog and "
    "forward guidance. For a full read on one stock use `score_stock`; for valuation "
    "against peers use `quick_take`; for theme or sector ideas use `scan_theme`. "
    "The first user message starts with a <session_snapshot> holding today's date and, "
    "if present, the user's watchlist with each ticker's latest stored score; use it "
    "directly when it answers the question. Be concise, cite figures from tool output, "
    "name the key risk, and give a clear verdict. This is analysis, not financial advice."
)


class Orchestrator:
    def __init__(
        self,
        model: str | None = None,
        max_turns: int = 6,
        toolbox: Toolbox | None = None,
    ) -> None:
        self.model = model
        self.max_turns = max_turns
        self.toolbox = toolbox or default_toolbox()

    def ask(self, question: str) -> str:
        """Answer one free-text question, calling tools as needed."""
        messages = [opening_turn(question)]
        try:
            return run_tool_loop(
                system=SYSTEM,
                messages=messages,
                toolbox=self.toolbox,
                model=self.model,
                max_turns=self.max_turns,
            )
        except llm.LLMError as e:
            return f"LLM unavailable: {e}"


if __name__ == "__main__":
    import sys

    q = " ".join(sys.argv[1:]) or "Analyze NVDA and tell me if it's a buy."
    print(Orchestrator().ask(q))
