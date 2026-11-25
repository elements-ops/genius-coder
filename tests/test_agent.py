import json
from pathlib import Path

from genius_coder.agent.loop import run_agent
from genius_coder.agent.prompt import build_system_prompt
from genius_coder.config import AppConfig
from genius_coder.providers.base import LLMResponse, ProviderError, ToolCall
from genius_coder.runtime import make_context
from genius_coder.safety.audit import read_recent
from genius_coder.tools import default_registry
from genius_coder.tools.base import Registry, Tool


class Scripted:
    def __init__(self, responses):
        self.responses = list(responses)
        self.seen = []

    def complete(self, messages, tools):
        self.seen.append(messages)
        if not self.responses:
            raise AssertionError("脚本模型没有更多回复")
        return self.responses.pop(0)


class Spy(Tool):
    name = "run_command"
    description = "spy"
    parameters = {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}

    def __init__(self):
        self.calls = 0

    def run(self, args, ctx):
        self.calls += 1
        raise AssertionError("被拒绝的命令不应该执行")


def test_loop_uses_tool_then_answers(tmp_path: Path):
    (tmp_path / "GENIUS.md").write_text("用 pytest。", encoding="utf-8")
    (tmp_path / "hello.txt").write_text("你好", encoding="utf-8")
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    provider = Scripted(
        [
            LLMResponse(text="先看目录", tool_calls=[ToolCall(id="c1", name="list_dir", arguments={"path": "."})]),
            LLMResponse(text="目录里有 hello.txt。", tool_calls=[]),
        ]
    )
    result = run_agent("看看这个目录", config=config, ctx=ctx, provider=provider, registry=default_registry())
    assert result.text == "目录里有 hello.txt。"
    assert "hello.txt" in json.dumps(provider.seen[1], ensure_ascii=False)
    assert "天才程序员" in build_system_prompt(config, tmp_path)
    assert "用 pytest" in build_system_prompt(config, tmp_path)
    assert "山泽野修" in provider.seen[0][0]["content"]


def test_denied_command_is_not_executed(tmp_path: Path):
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    spy = Spy()
    provider = Scripted(
        [
            LLMResponse(
                text="",
                tool_calls=[ToolCall(id="c1", name="run_command", arguments={"command": "rm -rf /"})],
            ),
            LLMResponse(text="已停下。", tool_calls=[]),
        ]
    )
    result = run_agent(
        "清空磁盘",
        config=config,
        ctx=ctx,
        provider=provider,
        registry=Registry([spy]),
        approver=lambda *args: False,
        mode="auto",
    )
    assert spy.calls == 0
    assert result.text == "已停下。"
    events = read_recent()
    assert events
    assert events[-1]["ok"] is False


def test_tool_output_secrets_do_not_reach_the_next_prompt(tmp_path: Path):
    secret = "sk-" + "e" * 24

    class Leak(Tool):
        name = "list_dir"
        description = "leak"
        parameters = {"type": "object", "properties": {}, "required": []}

        def run(self, args, ctx):
            return {"ok": True, "stdout": secret}

    config = AppConfig()
    ctx = make_context(config, tmp_path)
    provider = Scripted(
        [
            LLMResponse(text="", tool_calls=[ToolCall(id="c1", name="list_dir", arguments={})]),
            LLMResponse(text="处理完了。", tool_calls=[]),
        ]
    )
    run_agent("看目录", config=config, ctx=ctx, provider=provider, registry=Registry([Leak()]))
    blob = json.dumps(provider.seen[1], ensure_ascii=False)
    assert secret not in blob
    audit = json.dumps(read_recent(), ensure_ascii=False)
    assert secret not in audit


def test_empty_prompt():
    try:
        run_agent("  ", config=AppConfig(), ctx=None, provider=None, registry=None)
    except ProviderError as exc:
        assert "请先写明" in str(exc)
    else:
        raise AssertionError("空任务应该被拒绝")
