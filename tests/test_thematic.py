"""Thematic scan parsing — mock the LLM so no network/keys are needed."""

from __future__ import annotations

from tools import thematic


def test_scan_theme_parses_candidates(monkeypatch):
    fake = {
        "summary": "AI infra is hot on power/cooling.",
        "candidates": [
            {
                "ticker": "vrt",
                "sector": "Industrials",
                "thesis": "liquid cooling demand",
                "catalyst": "hyperscaler capex",
                "confidence": "high",
                "sources": ["https://example.com/a"],
            },
            {"ticker": "SMCI", "sector": "Tech", "thesis": "GB200 ramp"},  # partial
        ],
    }
    monkeypatch.setattr(thematic.llm, "complete_json", lambda *a, **k: fake)

    res = thematic.scan_theme("AI infrastructure")
    assert res.theme == "AI infrastructure"
    assert [c.ticker for c in res.candidates] == ["VRT", "SMCI"]  # uppercased
    assert res.candidates[0].confidence == "high"
    assert res.candidates[1].confidence == "medium"  # default fill
    assert "power" in res.summary.lower()


def test_scan_theme_handles_llm_error(monkeypatch):
    def boom(*a, **k):
        raise thematic.llm.LLMError("no key")

    monkeypatch.setattr(thematic.llm, "complete_json", boom)
    res = thematic.scan_theme("space")
    assert res.candidates == []
    assert "unavailable" in res.summary.lower()


def test_scan_respects_max(monkeypatch):
    cands = [{"ticker": f"T{i}", "sector": "x", "thesis": "y"} for i in range(10)]
    monkeypatch.setattr(
        thematic.llm, "complete_json", lambda *a, **k: {"summary": "", "candidates": cands}
    )
    res = thematic.scan_theme("tech", max_candidates=3)
    assert len(res.candidates) == 3
