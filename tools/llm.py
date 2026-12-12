"""Thin LLM adapter: the only place an SDK client is built.

Provider is chosen by environment variables:

  STOCK_ANALYST_LLM_PROVIDER = anthropic (default) | bedrock

- ``anthropic``: the Anthropic API, authenticated by the SDK's normal
  credential resolution (``ANTHROPIC_API_KEY`` etc.). Supports the server-side
  web search tool.
- ``bedrock``: Claude on Amazon Bedrock through the standard AWS credential
  chain. Set ``AWS_REGION`` (required) and optionally ``AWS_PROFILE``; nothing
  account-specific lives in code. The web search tool is dropped on this path.

``STOCK_ANALYST_MODEL`` overrides the model ID for either provider.

Kept small on purpose: ``messages_create()`` for tool-use loops, ``complete()``
for text, ``complete_json()`` for structured returns.
"""

from __future__ import annotations

import json
import os
from typing import Any

ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5-5"
BEDROCK_DEFAULT_MODEL = "anthropic.claude-sonnet-5-5"
WEB_SEARCH_TYPE = "web_search_20260209"

# Current models think adaptively and thinking tokens count against max_tokens,
# so very small caps can cut a reply off. Prompts set the length; this sets room.
MIN_MAX_TOKENS = 2048

_PROVIDERS = ("anthropic", "bedrock")


class LLMError(RuntimeError):
    """Raised when an LLM call cannot be completed (config, auth, network, API)."""


def provider() -> str:
    """Active provider name; defaults to the Anthropic API."""
    name = (os.getenv("STOCK_ANALYST_LLM_PROVIDER") or "anthropic").strip().lower()
    if name not in _PROVIDERS:
        raise LLMError(f"STOCK_ANALYST_LLM_PROVIDER must be one of {_PROVIDERS}, got {name!r}")
    return name


def default_model() -> str:
    explicit = os.getenv("STOCK_ANALYST_MODEL")
    if explicit:
        return explicit
    return BEDROCK_DEFAULT_MODEL if provider() == "bedrock" else ANTHROPIC_DEFAULT_MODEL


def supports_web_search() -> bool:
    """Only the Anthropic API path offers the server-side web search tool here."""
    return provider() == "anthropic"


_CLIENT: Any = None
_CLIENT_KEY: tuple | None = None


def _build_client() -> Any:
    import anthropic

    if provider() == "bedrock":
        region = os.getenv("AWS_REGION")
        if not region:
            raise LLMError("Bedrock provider needs AWS_REGION (and AWS credentials via the usual chain)")
        # No profile is named here: the default AWS chain reads AWS_PROFILE if set.
        return anthropic.AnthropicBedrockMantle(aws_region=region)
    return anthropic.Anthropic()


def client() -> Any:
    """Cached client; rebuilt if the provider settings change."""
    global _CLIENT, _CLIENT_KEY
    key = (provider(), os.getenv("AWS_REGION"), os.getenv("AWS_PROFILE"))
    if _CLIENT is None or key != _CLIENT_KEY:
        _CLIENT = _build_client()
        _CLIENT_KEY = key
    return _CLIENT


def _strip_unsupported_tools(kwargs: dict[str, Any]) -> None:
    if supports_web_search() or not kwargs.get("tools"):
        return
    kept = [t for t in kwargs["tools"] if t.get("type") != WEB_SEARCH_TYPE]
    if kept:
        kwargs["tools"] = kept
    else:
        kwargs.pop("tools")


def messages_create(**kwargs: Any) -> Any:
    """``client.messages.create`` with SDK errors mapped to ``LLMError``.

    The SDK already retries 429/5xx/connection errors; this only translates the
    final failure into one exception type callers can catch.
    """
    import anthropic

    _strip_unsupported_tools(kwargs)
    try:
        return client().messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise LLMError(f"authentication failed for provider {provider()!r}: {e}") from e
    except anthropic.RateLimitError as e:
        raise LLMError(f"rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError(f"could not reach the model API: {e}") from e
    except anthropic.AnthropicError as e:  # e.g. no credentials configured
        raise LLMError(str(e)) from e
    except TypeError as e:
        # The SDK raises TypeError when it finds no credentials at all.
        if "authentication" in str(e).lower():
            raise LLMError(
                "no model credentials: set ANTHROPIC_API_KEY, or "
                "STOCK_ANALYST_LLM_PROVIDER=bedrock with AWS_REGION and AWS credentials"
            ) from e
        raise


def response_text(resp: Any) -> str:
    """Concatenate the text blocks of a Messages API response."""
    if getattr(resp, "stop_reason", None) == "refusal":
        raise LLMError("the model declined this request")
    return "\n".join(
        b.text for b in resp.content if getattr(b, "type", "") == "text"
    ).strip()


def complete(
    prompt: str,
    *,
    system: str | None = None,
    model: str | None = None,
    max_tokens: int = 4096,
    tools: list[dict] | None = None,
) -> str:
    """Single-turn prompt -> assistant text. Web search is dropped where unsupported."""
    kwargs: dict[str, Any] = {
        "model": model or default_model(),
        "max_tokens": max(max_tokens, MIN_MAX_TOKENS),
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    if tools:
        kwargs["tools"] = tools
    return response_text(messages_create(**kwargs))


def complete_json(
    prompt: str,
    *,
    system: str | None = None,
    model: str | None = None,
    max_tokens: int = 4096,
    tools: list[dict] | None = None,
) -> Any:
    """Like ``complete`` but parses the reply as JSON (tolerates ``` fences)."""
    raw = complete(prompt, system=system, model=model, max_tokens=max_tokens, tools=tools)
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text
        text = text.removeprefix("json").strip()
        if text.endswith("```"):
            text = text[: text.rfind("```")].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Expected JSON, got: {raw[:200]}") from e


def web_search_tool(max_uses: int = 5) -> dict:
    """Anthropic server-side web search tool spec (removed on Bedrock)."""
    return {"type": WEB_SEARCH_TYPE, "name": "web_search", "max_uses": max_uses}
