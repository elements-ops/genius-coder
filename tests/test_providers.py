import json
from pathlib import Path

import httpx

from genius_coder.providers.anthropic import parse_anthropic, to_anthropic
from genius_coder.providers.base import ToolSpec
from genius_coder.providers.gemini import parse_gemini, to_gemini
from genius_coder.providers.openai_compat import OpenAICompatProvider, parse_openai_message, to_openai_messages
from genius_coder.providers.registry import missing_key_message, resolve_api_key
from genius_coder.config import AppConfig, apply_preset
from genius_coder.secrets import provider_account, store_secret


def _tool() -> ToolSpec:
    return ToolSpec(
        name="list_dir",
        description="列出目录",
        parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": []},
    )


def test_openai_payload_and_parse():
    messages = [
        {"role": "system", "content": "你是天才程序员"},
        {"role": "user", "content": "看一下目录"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "call_1", "name": "list_dir", "arguments": {"path": "."}}],
        },
        {"role": "tool", "tool_call_id": "call_1", "name": "list_dir", "content": "{\"ok\": true}"},
    ]
    converted = to_openai_messages(messages)
    assert converted[0]["role"] == "system"
    assert converted[2]["tool_calls"][0]["function"]["name"] == "list_dir"
    assert converted[3]["role"] == "tool"
    parsed = parse_openai_message(
        {
            "content": "看完了",
            "tool_calls": [
                {"id": "call_9", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\": \"a.py\"}"}}
            ],
        }
    )
    assert parsed.text == "看完了"
    assert parsed.tool_calls[0].arguments["path"] == "a.py"

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization", "")
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"model": "deepseek-chat", "choices": [{"message": {"role": "assistant", "content": "好"}}]})

    provider = OpenAICompatProvider(
        base_url="https://api.deepseek.com/v1",
        api_key="sk-" + "c" * 24,
        model="deepseek-chat",
        transport=httpx.MockTransport(handler),
    )
    result = provider.complete(messages, [_tool()])
    assert result.text == "好"
    assert seen["body"]["tools"][0]["function"]["name"] == "list_dir"
    assert seen["auth"].endswith("c" * 24)


def test_openai_error_redacts_key():
    secret = "sk-" + "d" * 24

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text=f"bad {secret}")

    provider = OpenAICompatProvider(
        base_url="https://api.deepseek.com/v1",
        api_key=secret,
        model="deepseek-chat",
        transport=httpx.MockTransport(handler),
    )
    try:
        provider.complete([{"role": "user", "content": "hi"}], [])
    except Exception as exc:
        assert secret not in str(exc)
        assert "401" in str(exc)
    else:
        raise AssertionError("应该抛出错误")


def test_anthropic_and_gemini_conversion():
    messages = [
        {"role": "system", "content": "系统"},
        {"role": "user", "content": "读文件"},
        {"role": "assistant", "content": "我来读", "tool_calls": [{"id": "t1", "name": "read_file", "arguments": {"path": "a.py"}}]},
        {"role": "tool", "tool_call_id": "t1", "name": "read_file", "content": "print(1)"},
    ]
    system, anthropic_messages = to_anthropic(messages)
    assert system == "系统"
    assert anthropic_messages[1]["content"][1]["type"] == "tool_use"
    assert anthropic_messages[2]["content"][0]["type"] == "tool_result"
    parsed = parse_anthropic({"model": "claude", "content": [{"type": "text", "text": "完成"}, {"type": "tool_use", "id": "t2", "name": "git", "input": {"action": "status"}}]})
    assert parsed.tool_calls[0].name == "git"

    gemini_system, contents = to_gemini(messages)
    assert gemini_system == "系统"
    assert contents[1]["role"] == "model"
    assert "functionCall" in contents[1]["parts"][1]
    assert "functionResponse" in contents[2]["parts"][0]
    parsed_g = parse_gemini(
        {"candidates": [{"content": {"parts": [{"text": "好"}, {"functionCall": {"name": "list_dir", "args": {"path": "."}}}]}}]}
    )
    assert parsed_g.tool_calls[0].arguments["path"] == "."


def test_key_resolution_order(monkeypatch):
    config = apply_preset(AppConfig(), "deepseek")
    assert resolve_api_key(config.provider) is None
    assert "DEEPSEEK_API_KEY" in missing_key_message(config.provider)
    store_secret(provider_account("deepseek"), "stored-key")
    assert resolve_api_key(config.provider) == "stored-key"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-key")
    assert resolve_api_key(config.provider) == "env-key"
    ollama = apply_preset(AppConfig(), "ollama")
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    assert resolve_api_key(ollama.provider) == "local"
