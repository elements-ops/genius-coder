"""OpenAI-compatible chat completions, including DeepSeek, Qwen, Kimi, GLM, Grok, OpenRouter, Ollama, LM Studio."""

from __future__ import annotations

from typing import Any

import httpx

from genius_coder.branding import APP_ID, VERSION
from genius_coder.providers.base import LLMResponse, ProviderError, ToolCall, ToolSpec, new_tool_id, parse_arguments
from genius_coder.providers.httphelp import raise_for_status
from genius_coder.safety.redact import redact_text


def to_openai_messages(messages: list[dict]) -> list[dict]:
    converted: list[dict] = []
    for message in messages:
        role = message["role"]
        if role == "assistant":
            item: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
            calls = message.get("tool_calls") or []
            if calls:
                item["tool_calls"] = [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": _dump_args(call.get("arguments") or {}),
                        },
                    }
                    for call in calls
                ]
            converted.append(item)
        elif role == "tool":
            converted.append(
                {
                    "role": "tool",
                    "tool_call_id": message.get("tool_call_id"),
                    "content": message.get("content") or "",
                }
            )
        else:
            converted.append({"role": role, "content": message.get("content") or ""})
    return converted


def to_openai_tools(tools: list[ToolSpec]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


def parse_openai_message(message: dict, model: str | None = None) -> LLMResponse:
    content = message.get("content") or ""
    if isinstance(content, list):
        texts = []
        for part in content:
            if isinstance(part, str):
                texts.append(part)
            elif isinstance(part, dict):
                texts.append(str(part.get("text") or ""))
        content = "".join(texts)
    calls: list[ToolCall] = []
    for raw in message.get("tool_calls") or []:
        function = raw.get("function") or {}
        name = function.get("name") or raw.get("name")
        if not name:
            continue
        calls.append(
            ToolCall(
                id=raw.get("id") or new_tool_id(),
                name=name,
                arguments=parse_arguments(function.get("arguments", raw.get("arguments"))),
            )
        )
    return LLMResponse(text=str(content), tool_calls=calls, model=model)


def _dump_args(arguments: dict) -> str:
    import json

    return json.dumps(arguments, ensure_ascii=False)


class OpenAICompatProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout: float = 120,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.transport = transport

    def build_payload(self, messages: list[dict], tools: list[ToolSpec]) -> dict:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": to_openai_messages(messages),
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if tools:
            payload["tools"] = to_openai_tools(tools)
        return payload

    def complete(self, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        payload = self.build_payload(messages, tools)
        headers = {"Content-Type": "application/json", "User-Agent": f"{APP_ID}/{VERSION}"}
        if self.api_key and self.api_key != "local":
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                raise_for_status(response, vendor="模型接口")
                data = response.json()
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接模型接口：{redact_text(str(exc))}") from exc
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("模型响应里没有 choices[0].message。") from exc
        parsed = parse_openai_message(message, model=data.get("model") or self.model)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        if usage:
            parsed.usage = {
                "input_tokens": int(usage.get("prompt_tokens") or 0),
                "output_tokens": int(usage.get("completion_tokens") or 0),
            }
        return parsed

    def stream(self, messages: list[dict], tools: list[ToolSpec]):
        from genius_coder.providers.stream import read_openai_stream

        payload = self.build_payload(messages, tools)
        payload["stream"] = True
        headers = {"Content-Type": "application/json", "User-Agent": f"{APP_ID}/{VERSION}"}
        if self.api_key and self.api_key != "local":
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                with client.stream("POST", f"{self.base_url}/chat/completions", headers=headers, json=payload) as response:
                    raise_for_status(response, vendor="模型接口")
                    yield from read_openai_stream(response.iter_lines())
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接模型接口：{redact_text(str(exc))}") from exc

    def list_models(self) -> list[dict]:
        headers = {"Accept": "application/json", "User-Agent": f"{APP_ID}/{VERSION}"}
        if self.api_key and self.api_key != "local":
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.get(f"{self.base_url}/models", headers=headers)
                raise_for_status(response, vendor="模型接口")
                data = response.json()
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接模型接口：{redact_text(str(exc))}") from exc
        except ValueError as exc:
            raise ProviderError("模型列表不是合法的 JSON。") from exc
        return _model_rows(data)


def _model_rows(data) -> list[dict]:
    rows = data.get("data") if isinstance(data, dict) else None
    if rows is None and isinstance(data, dict):
        rows = data.get("models")
    if rows is None and isinstance(data, list):
        rows = data
    models: list[dict] = []
    seen: set[str] = set()
    for item in rows or []:
        if isinstance(item, str):
            name = item
            owned = ""
        elif isinstance(item, dict):
            name = str(item.get("id") or item.get("name") or "")
            owned = str(item.get("owned_by") or item.get("ownedBy") or "")
        else:
            continue
        name = name.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        models.append({"id": name, "owned_by": owned})
    return models
