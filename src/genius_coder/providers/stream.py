"""Parse provider streaming events into tokens and a final response."""

from __future__ import annotations

import json
from typing import Any, Iterator

from genius_coder.providers.base import LLMResponse, ToolCall, new_tool_id, parse_arguments


def parse_openai_sse(lines: list[str]) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    text: list[str] = []
    tools: dict[int, dict[str, str]] = {}
    model = None
    usage = None
    for line in lines:
        data = _data(line)
        if data is None:
            continue
        if data == "[DONE]":
            break
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        model = payload.get("model") or model
        if isinstance(payload.get("usage"), dict):
            usage = payload["usage"]
        choices = payload.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        piece = delta.get("content") or ""
        if piece:
            text.append(piece)
            events.append(("token", piece))
        for call in delta.get("tool_calls") or []:
            slot = tools.setdefault(int(call.get("index") or 0), {"id": "", "name": "", "arguments": ""})
            if call.get("id"):
                slot["id"] = call["id"]
            function = call.get("function") or {}
            slot["name"] += function.get("name") or ""
            slot["arguments"] += function.get("arguments") or ""
    events.append(("done", _response("".join(text), tools, model, usage, "prompt_tokens", "completion_tokens")))
    return events


def parse_anthropic_sse(lines: list[str]) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    text: list[str] = []
    blocks: dict[int, dict[str, str]] = {}
    model = None
    usage = None
    for line in lines:
        data = _data(line)
        if not data or data == "[DONE]":
            continue
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        kind = payload.get("type")
        if payload.get("message", {}).get("model"):
            model = payload["message"]["model"]
        if payload.get("usage"):
            usage = payload["usage"]
        if kind == "content_block_start":
            block = payload.get("content_block") or {}
            index = int(payload.get("index") or 0)
            if block.get("type") == "tool_use":
                blocks[index] = {"id": block.get("id") or "", "name": block.get("name") or "", "arguments": ""}
        elif kind == "content_block_delta":
            delta = payload.get("delta") or {}
            index = int(payload.get("index") or 0)
            if delta.get("type") == "text_delta" and delta.get("text"):
                text.append(delta["text"])
                events.append(("token", delta["text"]))
            elif delta.get("type") == "input_json_delta":
                blocks.setdefault(index, {"id": "", "name": "", "arguments": ""})
                blocks[index]["arguments"] += delta.get("partial_json") or ""
    response = _response("".join(text), blocks, model, usage, "input_tokens", "output_tokens")
    events.append(("done", response))
    return events


def parse_gemini_sse(lines: list[str]) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    text: list[str] = []
    calls: list[ToolCall] = []
    model = None
    for line in lines:
        data = _data(line)
        if not data:
            continue
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        model = payload.get("modelVersion") or model
        candidates = payload.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") if candidates else None) or []
        for part in parts:
            if part.get("text"):
                text.append(part["text"])
                events.append(("token", part["text"]))
            if part.get("functionCall"):
                call = part["functionCall"]
                calls.append(ToolCall(id=new_tool_id(), name=call.get("name") or "", arguments=parse_arguments(call.get("args"))))
    response = LLMResponse(text="".join(text), tool_calls=calls, model=model)
    events.append(("done", response))
    return events


def iter_events(lines: Iterator[str], parser) -> Iterator[tuple[str, Any]]:
    yield from parser(list(lines))


def _data(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith(":"):
        return None
    if stripped.startswith("data:"):
        return stripped[5:].strip()
    return None


def _response(text: str, tools: dict[int, dict[str, str]], model, usage, input_key: str, output_key: str) -> LLMResponse:
    calls = []
    for index in sorted(tools):
        slot = tools[index]
        if not slot.get("name"):
            continue
        calls.append(ToolCall(id=slot["id"] or new_tool_id(), name=slot["name"], arguments=parse_arguments(slot["arguments"])))
    response = LLMResponse(text=text, tool_calls=calls, model=model)
    if isinstance(usage, dict):
        response.usage = {
            "input_tokens": int(usage.get(input_key) or 0),
            "output_tokens": int(usage.get(output_key) or 0),
        }
    return response


def read_openai_stream(lines) -> Iterator[tuple[str, Any]]:
    yield from _live(lines, parse_openai_sse)


def read_anthropic_stream(lines) -> Iterator[tuple[str, Any]]:
    yield from _live(lines, parse_anthropic_sse)


def read_gemini_stream(lines) -> Iterator[tuple[str, Any]]:
    yield from _live(lines, parse_gemini_sse)


def _live(lines, parser) -> Iterator[tuple[str, Any]]:
    collected = []
    for line in lines:
        collected.append(line)
        data = _data(line)
        if not data or data == "[DONE]":
            continue
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        for event in parser([line]):
            if event[0] == "token":
                yield event
    done = [event for event in parser(collected) if event[0] == "done"]
    if done:
        yield done[-1]

