"""Toolbox: schema generation, dispatch and the tool-use loop (no network)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agents import toolbox as tb
from agents.toolbox import Toolbox, default_toolbox, run_tool_loop, tool_definition


def _sample(ticker: str, limit: int = 3, tags: list[str] | None = None) -> dict:
    """Look something up.

    Second line of the summary.

    Args:
        ticker: Stock symbol.
        limit: How many rows
            to return.
    """
    return {"ticker": ticker, "limit": limit, "tags": tags}


def test_definition_from_signature_and_docstring():
    d = tool_definition(_sample)
    assert d["name"] == "_sample"
    assert d["description"] == "Look something up. Second line of the summary."
    props = d["input_schema"]["properties"]
    assert props["ticker"] == {"type": "string", "description": "Stock symbol."}
    assert props["limit"] == {"type": "integer", "description": "How many rows to return.", "default": 3}
    assert props["tags"] == {"type": "array", "items": {"type": "string"}, "default": None}
    assert d["input_schema"]["required"] == ["ticker"]


def test_no_args_function_has_no_required_list():
    def ping() -> dict:
        """Ping."""
        return {"ok": True}

    d = tool_definition(ping)
    assert d["input_schema"] == {"type": "object", "properties": {}}


def test_call_success_and_errors():
    box = Toolbox([_sample])
    assert box.call("_sample", {"ticker": "NVDA"}) == {"ticker": "NVDA", "limit": 3, "tags": None}
    assert "unknown tool" in box.call("nope", {})["error"]
    assert "bad arguments" in box.call("_sample", {"wrong": 1})["error"]

    def boom(ticker: str) -> dict:
        """Fails."""
        raise RuntimeError("upstream down")

    box.add(boom)
    out = box.call("boom", {"ticker": "X"})
    assert out == {"error": "boom failed: RuntimeError: upstream down"}


def test_duplicate_names_rejected():
    box = Toolbox([_sample])
    with pytest.raises(ValueError):
        box.add(_sample)


def test_default_toolbox_matches_capabilities():
    from agents.capabilities import CAPABILITIES

    box = default_toolbox()
    assert box.names() == [f.__name__ for f in CAPABILITIES]
    for d in box.definitions():
        assert d["description"]
        assert d["input_schema"]["type"] == "object"
        json.dumps(d)  # must be serialisable for the API
    assert box.definitions()[1]["input_schema"]["required"] == ["ticker"]


class _FakeLLM:
    """Scripted responses standing in for llm.messages_create."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def _text(t):
    return SimpleNamespace(type="text", text=t)


def _use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def test_run_tool_loop_executes_tools_then_answers(monkeypatch):
    fake = _FakeLLM([
        SimpleNamespace(stop_reason="tool_use", content=[
            _use("t1", "_sample", {"ticker": "AMD"}),
            _use("t2", "missing", {}),
        ]),
        SimpleNamespace(stop_reason="end_turn", content=[_text("AMD looks fine.")]),
    ])
    monkeypatch.setattr(tb.llm, "messages_create", fake)
    messages = [{"role": "user", "content": "AMD?"}]
    out = run_tool_loop(system="s", messages=messages, toolbox=Toolbox([_sample]), model="m")

    assert out == "AMD looks fine."
    # user, assistant(tool_use), user(tool_results), assistant(final)
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    results = messages[2]["content"]
    assert len(results) == 2  # both results in one user message
    assert json.loads(results[0]["content"])["ticker"] == "AMD"
    assert "is_error" not in results[0]
    assert results[1]["is_error"] is True
    assert fake.requests[0]["tools"][0]["name"] == "_sample"
    assert fake.requests[0]["model"] == "m"


def test_run_tool_loop_stops_after_max_turns(monkeypatch):
    looping = SimpleNamespace(stop_reason="tool_use", content=[_use("t", "_sample", {"ticker": "X"})])
    monkeypatch.setattr(tb.llm, "messages_create", _FakeLLM([looping] * 3))
    out = run_tool_loop(system="s", messages=[], toolbox=Toolbox([_sample]), model="m", max_turns=3)
    assert "maximum number of tool rounds" in out


def test_run_tool_loop_flags_truncation(monkeypatch):
    monkeypatch.setattr(tb.llm, "messages_create", _FakeLLM([
        SimpleNamespace(stop_reason="max_tokens", content=[_text("partial")]),
    ]))
    out = run_tool_loop(system="s", messages=[], toolbox=Toolbox([_sample]), model="m")
    assert out.startswith("partial") and "cut off" in out
