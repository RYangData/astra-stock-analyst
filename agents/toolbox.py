"""Turn plain Python functions into Claude tools, and run the tool-use loop.

A ``Toolbox`` holds named entries. Each entry keeps the function and the
tool definition derived from it, so the schema the model sees is generated
from the code that runs:

- name: the function name (or an explicit override);
- description: the docstring text above ``Args:``;
- input_schema: built from the signature's type hints, with parameters that
  have no default listed as required and per-argument text from ``Args:``.

``Toolbox.call`` never raises: an unknown tool, bad arguments or a failing
capability come back as ``{"error": ...}`` so the model can correct itself.
"""

from __future__ import annotations

import inspect
import json
import re
import types
import typing
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from tools import llm

_JSON_TYPES: dict[Any, str] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    dict: "object",
    list: "array",
}


def _json_type(annotation: Any) -> dict:
    """Map a type hint to a JSON-schema fragment (Optional[X] -> X)."""
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        return _json_type(args[0]) if len(args) == 1 else {}
    if origin in (list, tuple):
        inner = typing.get_args(annotation)
        frag: dict = {"type": "array"}
        if inner:
            item = _json_type(inner[0])
            if item:
                frag["items"] = item
        return frag
    if origin is dict:
        return {"type": "object"}
    kind = _JSON_TYPES.get(annotation)
    return {"type": kind} if kind else {}


def _split_docstring(doc: str) -> tuple[str, dict[str, str]]:
    """Return (description, {arg: text}) from a Google-style docstring."""
    doc = inspect.cleandoc(doc or "")
    head, _, args_block = doc.partition("\nArgs:")
    arg_text: dict[str, str] = {}
    current = None
    for line in args_block.splitlines():
        m = re.match(r"^\s{2,}(\w+)\s*(?:\([^)]*\))?:\s*(.*)$", line)
        if m:
            current = m.group(1)
            arg_text[current] = m.group(2).strip()
        elif current and line.strip():
            arg_text[current] += " " + line.strip()
    return " ".join(head.split()), arg_text


def tool_definition(fn: Callable[..., Any], name: str | None = None) -> dict:
    """Build a Messages API tool definition from a function."""
    description, arg_text = _split_docstring(fn.__doc__ or "")
    hints = typing.get_type_hints(fn)
    properties: dict[str, dict] = {}
    required: list[str] = []
    for pname, param in inspect.signature(fn).parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        prop = _json_type(hints.get(pname, Any))
        if pname in arg_text:
            prop["description"] = arg_text[pname]
        if param.default is inspect.Parameter.empty:
            required.append(pname)
        else:
            prop["default"] = param.default
        properties[pname] = prop
    schema: dict = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return {
        "name": name or fn.__name__,
        "description": description or (name or fn.__name__),
        "input_schema": schema,
    }


@dataclass(frozen=True)
class _Entry:
    fn: Callable[..., Any]
    definition: dict


class Toolbox:
    """Named tools: definitions for the model, callables for execution."""

    def __init__(self, functions: Iterable[Callable[..., Any]] = ()) -> None:
        self._entries: dict[str, _Entry] = {}
        for fn in functions:
            self.add(fn)

    def add(self, fn: Callable[..., Any], *, name: str | None = None) -> Callable[..., Any]:
        definition = tool_definition(fn, name)
        if definition["name"] in self._entries:
            raise ValueError(f"duplicate tool name: {definition['name']}")
        self._entries[definition["name"]] = _Entry(fn, definition)
        return fn

    def __contains__(self, name: str) -> bool:
        return name in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def names(self) -> list[str]:
        return list(self._entries)

    def definitions(self) -> list[dict]:
        """Tool definitions in registration order (stable, so prompt caching holds)."""
        return [e.definition for e in self._entries.values()]

    def call(self, name: str, arguments: dict | None) -> Any:
        entry = self._entries.get(name)
        if entry is None:
            return {"error": f"unknown tool {name!r}; available: {', '.join(self._entries)}"}
        args = dict(arguments or {})
        try:
            inspect.signature(entry.fn).bind(**args)
        except TypeError as e:
            return {"error": f"bad arguments for {name}: {e}"}
        try:
            return entry.fn(**args)
        except Exception as e:  # noqa: BLE001 - surfaced to the model, not raised
            return {"error": f"{name} failed: {type(e).__name__}: {e}"}


def default_toolbox() -> Toolbox:
    from agents.capabilities import CAPABILITIES

    return Toolbox(CAPABILITIES)


def _tool_result(block: Any, toolbox: Toolbox) -> dict:
    output = toolbox.call(block.name, block.input)
    is_error = isinstance(output, dict) and set(output) == {"error"}
    result = {
        "type": "tool_result",
        "tool_use_id": block.id,
        "content": json.dumps(output, default=str),
    }
    if is_error:
        result["is_error"] = True
    return result


def run_tool_loop(
    *,
    system: str,
    messages: list[dict],
    toolbox: Toolbox,
    model: str | None = None,
    max_turns: int = 8,
    max_tokens: int = 8192,
) -> str:
    """Drive request -> tool calls -> results until the model answers.

    ``messages`` is extended in place with every assistant turn and tool-result
    turn, so a caller can keep it for a multi-turn conversation. Assistant
    content is appended exactly as returned (thinking blocks included).
    """
    tools = toolbox.definitions()
    for _ in range(max_turns):
        resp = llm.messages_create(
            model=model or llm.default_model(),
            max_tokens=max_tokens,
            system=system,
            tools=tools,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            if resp.stop_reason == "max_tokens":
                return llm.response_text(resp) + "\n\n[reply cut off at the token limit]"
            return llm.response_text(resp)
        calls = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
        # All results for one assistant turn go back in a single user message.
        messages.append({"role": "user", "content": [_tool_result(b, toolbox) for b in calls]})
    return "Stopped after the maximum number of tool rounds; ask me to continue."
