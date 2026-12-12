"""Provider selection in the LLM adapter (no network, no credentials)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tools import llm


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("STOCK_ANALYST_LLM_PROVIDER", "STOCK_ANALYST_MODEL", "AWS_REGION", "AWS_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(llm, "_CLIENT", None)


def test_defaults_to_anthropic_api():
    assert llm.provider() == "anthropic"
    assert llm.default_model() == "claude-sonnet-5-5"
    assert llm.supports_web_search() is True


def test_bedrock_is_opt_in(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "anything")  # AWS vars alone do not switch provider
    assert llm.provider() == "anthropic"
    monkeypatch.setenv("STOCK_ANALYST_LLM_PROVIDER", "bedrock")
    assert llm.provider() == "bedrock"
    assert llm.default_model() == "anthropic.claude-sonnet-5-5"
    assert llm.supports_web_search() is False


def test_model_override(monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_MODEL", "claude-opus-5-5")
    assert llm.default_model() == "claude-opus-5-5"


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_LLM_PROVIDER", "other")
    with pytest.raises(llm.LLMError):
        llm.provider()


def test_bedrock_requires_region(monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_LLM_PROVIDER", "bedrock")
    with pytest.raises(llm.LLMError, match="AWS_REGION"):
        llm.client()


def test_web_search_dropped_on_bedrock(monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_LLM_PROVIDER", "bedrock")
    seen = {}

    class _Client:
        class messages:  # noqa: N801
            @staticmethod
            def create(**kwargs):
                seen.update(kwargs)
                return SimpleNamespace(stop_reason="end_turn",
                                       content=[SimpleNamespace(type="text", text="ok")])

    monkeypatch.setattr(llm, "client", lambda: _Client)
    out = llm.complete("hi", tools=[llm.web_search_tool()], max_tokens=10)
    assert out == "ok"
    assert "tools" not in seen
    assert seen["max_tokens"] == llm.MIN_MAX_TOKENS


def test_refusal_raises():
    with pytest.raises(llm.LLMError):
        llm.response_text(SimpleNamespace(stop_reason="refusal", content=[]))


def test_missing_credentials_become_llm_error(monkeypatch):
    class _Client:
        class messages:  # noqa: N801
            @staticmethod
            def create(**kwargs):
                raise TypeError('"Could not resolve authentication method. Expected one of api_key"')

    monkeypatch.setattr(llm, "client", lambda: _Client)
    with pytest.raises(llm.LLMError, match="no model credentials"):
        llm.complete("hi")
