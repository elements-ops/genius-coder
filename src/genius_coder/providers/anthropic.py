"""Anthropic Messages API."""

from __future__ import annotations

from typing import Any

import httpx

from genius_coder.branding import APP_ID, VERSION
from genius_coder.providers.base import LLMResponse, ProviderError, ToolCall, ToolSpec, parse_arguments
from genius_coder.safety.redact import redact_text


def to_anthropic(messages: list[dict]) -> tuple[str, list[dict]]:
    system_parts: list[str] = []
    converted: list[dict] = []
    for message in messages:
        role = message["role"]
        if role == "system":
            system_parts.append(message.get("content") or "")
            continue
        if role == "assistant":
            blocks: list[dict] = []
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls") or []:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["name"],
                        "input": call.get("arguments") or {},
                    }
                )
            if not blocks:
                blocks.append({"type": "text", "text": ""})
            converted.append({"role": "assistant", "content": blocks})
            continue
        if role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": message.get("tool_call_id"),
                "content": message.get("content") or "",
            }
            if (
                converted
                and converted[-1]["role"] == "user"
                and isinstance(converted[-1]["content"], list)
                and converted[-1]["content"]
                and converted[-1]["content"][0].get("type") == "tool_result"
            ):
                converted[-1]["content"].append(block)
            else:
                converted.append({"role": "user", "content": [block]})
            continue
        converted.append({"role": "user", "content": message.get("content") or ""})
    return "\n\n".join(part for part in system_parts if part), converted


def to_anthropic_tools(tools: list[ToolSpec]) -> list[dict]:
    return [
        {"name": tool.name, "description": tool.description, "input_schema": tool.parameters}
        for tool in tools
    ]


def parse_anthropic(data: dict) -> LLMResponse:
    texts: list[str] = []
    calls: list[ToolCall] = []
    for block in data.get("content") or []:
        if block.get("type") == "text":
            texts.append(block.get("text") or "")
        elif block.get("type") == "tool_use":
            calls.append(
                ToolCall(
                    id=block.get("id") or "",
                    name=block.get("name") or "",
                    arguments=parse_arguments(block.get("input")),
                )
            )
    return LLMResponse(text="".join(texts), tool_calls=calls, model=data.get("model"))


class AnthropicProvider:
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
        system, converted = to_anthropic(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": converted,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = to_anthropic_tools(tools)
        return payload

    def complete(self, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        payload = self.build_payload(messages, tools)
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "User-Agent": f"{APP_ID}/{VERSION}",
        }
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(f"{self.base_url}/v1/messages", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Anthropic 返回 {exc.response.status_code}：{redact_text(exc.response.text[:500])}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接 Anthropic：{redact_text(str(exc))}") from exc
        return parse_anthropic(data)

    def stream(self, messages: list[dict], tools: list[ToolSpec]):
        from genius_coder.providers.stream import read_anthropic_stream

        payload = self.build_payload(messages, tools)
        payload["stream"] = True
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "User-Agent": f"{APP_ID}/{VERSION}",
        }
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                with client.stream("POST", f"{self.base_url}/v1/messages", headers=headers, json=payload) as response:
                    response.raise_for_status()
                    yield from read_anthropic_stream(response.iter_lines())
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Anthropic 返回 {exc.response.status_code}：{redact_text(exc.response.text[:500])}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接 Anthropic：{redact_text(str(exc))}") from exc
