"""Google Gemini generateContent."""

from __future__ import annotations

from typing import Any

import httpx

from genius_coder.branding import APP_ID, VERSION
from genius_coder.providers.base import LLMResponse, ProviderError, ToolCall, ToolSpec, new_tool_id, parse_arguments
from genius_coder.safety.redact import redact_text


def to_gemini(messages: list[dict]) -> tuple[str, list[dict]]:
    system_parts: list[str] = []
    contents: list[dict] = []
    for message in messages:
        role = message["role"]
        if role == "system":
            system_parts.append(message.get("content") or "")
            continue
        if role == "assistant":
            parts: list[dict] = []
            if message.get("content"):
                parts.append({"text": message["content"]})
            for call in message.get("tool_calls") or []:
                parts.append({"functionCall": {"name": call["name"], "args": call.get("arguments") or {}}})
            if not parts:
                parts.append({"text": ""})
            contents.append({"role": "model", "parts": parts})
            continue
        if role == "tool":
            part = {
                "functionResponse": {
                    "name": message.get("name") or "tool",
                    "response": {"result": message.get("content") or ""},
                }
            }
            if contents and contents[-1]["role"] == "user" and "functionResponse" in contents[-1]["parts"][0]:
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
            continue
        contents.append({"role": "user", "parts": [{"text": message.get("content") or ""}]})
    return "\n\n".join(part for part in system_parts if part), contents


def to_gemini_tools(tools: list[ToolSpec]) -> list[dict]:
    return [
        {
            "functionDeclarations": [
                {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
                for tool in tools
            ]
        }
    ]


def parse_gemini(data: dict) -> LLMResponse:
    texts: list[str] = []
    calls: list[ToolCall] = []
    candidates = data.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") if candidates else None) or []
    for part in parts:
        if "text" in part:
            texts.append(part.get("text") or "")
        if "functionCall" in part:
            call = part["functionCall"]
            calls.append(
                ToolCall(
                    id=new_tool_id(),
                    name=call.get("name") or "",
                    arguments=parse_arguments(call.get("args")),
                )
            )
    return LLMResponse(text="".join(texts), tool_calls=calls, model=data.get("modelVersion"))


class GeminiProvider:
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

    def build_payload(self, messages: list[dict], tools: list[ToolSpec]) -> dict[str, Any]:
        system, contents = to_gemini(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = to_gemini_tools(tools)
        return payload

    def complete(self, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        payload = self.build_payload(messages, tools)
        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        headers = {"Content-Type": "application/json", "User-Agent": f"{APP_ID}/{VERSION}"}
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(url, headers=headers, params={"key": self.api_key}, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Gemini 返回 {exc.response.status_code}：{redact_text(exc.response.text[:500])}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接 Gemini：{redact_text(str(exc))}") from exc
        if data.get("error"):
            raise ProviderError(redact_text(str(data["error"])))
        return parse_gemini(data)

    def stream(self, messages: list[dict], tools: list[ToolSpec]):
        from genius_coder.providers.stream import read_gemini_stream

        payload = self.build_payload(messages, tools)
        url = f"{self.base_url}/v1beta/models/{self.model}:streamGenerateContent"
        headers = {"Content-Type": "application/json", "User-Agent": f"{APP_ID}/{VERSION}"}
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                with client.stream("POST", url, headers=headers, params={"key": self.api_key, "alt": "sse"}, json=payload) as response:
                    response.raise_for_status()
                    yield from read_gemini_stream(response.iter_lines())
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Gemini 返回 {exc.response.status_code}：{redact_text(exc.response.text[:500])}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"无法连接 Gemini：{redact_text(str(exc))}") from exc
