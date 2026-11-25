from pathlib import Path

import httpx

from genius_coder.agent.loop import run_agent
from genius_coder.channels import WECHAT_NOTE, inbound
from genius_coder.config import AppConfig, SandboxConfig
from genius_coder.debug import cdb_argv, x64dbg_script
from genius_coder.providers.base import LLMResponse, ToolCall
from genius_coder.providers.openai_compat import OpenAICompatProvider
from genius_coder.providers.stream import parse_anthropic_sse, parse_gemini_sse, parse_openai_sse
from genius_coder.runtime import make_context
from genius_coder.sandbox import docker_argv, prepare_execution
from genius_coder.skills import apply_template, list_skills, write_skill
from genius_coder.team import ROLES, run_team
from genius_coder.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]


def test_re_image_is_the_default_and_documented():
    dockerfile = (ROOT / "docker" / "re-sandbox" / "Dockerfile").read_text(encoding="utf-8")
    for name in ("radare2", "rizin", "ghidra", "binwalk", "yara", "lief", "capstone", "pefile", "openjdk"):
        assert name in dockerfile.lower()
    assert "1.5" in dockerfile
    script = (ROOT / "scripts" / "build_re_sandbox.ps1").read_text(encoding="utf-8")
    assert "genius-coder-re:0.4.0" in script
    assert AppConfig().sandbox.image == "genius-coder-re:0.4.0"
    argv = docker_argv(SandboxConfig().image, "r2 -v", ROOT)
    assert "genius-coder-re:0.4.0" in argv
    assert "none" in argv
    decision = prepare_execution(SandboxConfig(), ["r2", "sample.bin"], ROOT, system="Linux", has_docker=True, has_wsb=False, for_reverse=True)
    assert decision["mode"] == "docker"


def test_stream_parsers_and_openai_transport():
    events = parse_openai_sse([
        'data: {"choices":[{"delta":{"content":"你"}}]}',
        'data: {"choices":[{"delta":{"content":"好"}}]}',
        "data: [DONE]",
    ])
    assert [item[1] for item in events if item[0] == "token"] == ["你", "好"]
    assert events[-1][1].text == "你好"
    anthropic = parse_anthropic_sse([
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"甲"}}',
    ])
    assert anthropic[0] == ("token", "甲")
    gemini = parse_gemini_sse(['data: {"candidates":[{"content":{"parts":[{"text":"乙"}]}}]}'])
    assert gemini[0] == ("token", "乙")

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read()
        assert b'"stream": true' in body or b'"stream":true' in body
        text = "\n".join([
            'data: {"choices":[{"delta":{"content":"流"}}]}',
            'data: {"choices":[{"delta":{"content":"式"}}]}',
            "data: [DONE]",
            "",
        ])
        return httpx.Response(200, text=text)

    provider = OpenAICompatProvider(base_url="http://llm.test/v1", api_key="local-key", model="demo", transport=httpx.MockTransport(handler))
    streamed = list(provider.stream([{"role": "user", "content": "hi"}], []))
    assert [item[1] for item in streamed if item[0] == "token"] == ["流", "式"]
    assert streamed[-1][1].text == "流式"


def test_cancel_stops_the_next_step(tmp_path: Path):
    state = {"n": 0}

    class Scripted:
        def complete(self, messages, tools):
            state["n"] += 1
            return LLMResponse(text="", tool_calls=[ToolCall(id="c", name="list_dir", arguments={"path": "."})])

    config = AppConfig()
    ctx = make_context(config, tmp_path)
    result = run_agent(
        "一直列目录",
        config=config,
        ctx=ctx,
        provider=Scripted(),
        registry=default_registry(),
        should_cancel=lambda: state["n"] >= 1,
    )
    assert result.stop_reason == "cancelled"
    assert state["n"] == 1


def test_channels_allowlist_and_wechat_limit():
    assert "个人微信" in WECHAT_NOTE
    denied = inbound("telegram", {"message": {"text": "你好", "from": {"id": 7}, "chat": {"id": 7}}}, ["8"])
    assert denied["ok"] is False
    allowed = inbound("telegram", {"message": {"text": "写一个测试", "from": {"id": 8}, "chat": {"id": 8}}}, ["8"])
    assert allowed["kind"] == "task"
    approval = inbound("qq", {"post_type": "message", "message_type": "private", "user_id": 3, "raw_message": "允许"}, ["3"])
    assert approval["approved"] is True
    wecom = inbound("wecom", {"msgtype": "text", "from": {"userid": "alice"}, "text": {"content": "看一下磁盘"}}, ["alice"])
    assert wecom["kind"] == "task"


def test_skill_template_and_edit(tmp_path, monkeypatch):
    monkeypatch.setenv("GENIUS_CODER_HOME", str(tmp_path / "home"))
    names = {item["name"] for item in list_skills()}
    assert {"vue-fastapi", "nginx-https"} <= names
    written = apply_template("vue-fastapi", tmp_path / "demo")
    assert "backend/main.py" in written
    assert "FastAPI" in (tmp_path / "demo" / "backend" / "main.py").read_text(encoding="utf-8")
    path = write_skill("vue-fastapi", "# 我的说明\n\n改过的技能。\n")
    assert "改过的技能" in path.read_text(encoding="utf-8")
    assert read_user_summary() == "我的说明"


def read_user_summary():
    from genius_coder.skills import list_skills as listed

    return next(item["summary"] for item in listed() if item["name"] == "vue-fastapi")


def test_debugger_requires_rights_and_builds_commands(tmp_path: Path):
    argv = cdb_argv(str(tmp_path / "app.exe"), ["bp app!main", "r"], str(tmp_path / "cdb.log"))
    assert argv[0] == "cdb"
    assert "bp app!main" in argv[4]
    assert "q" in argv[4]
    script = x64dbg_script(["bp 401000", "sti", "r"])
    assert "sti" in script
    try:
        x64dbg_script(["format c:"])
        raised = False
    except ValueError:
        raised = True
    assert raised
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    target = tmp_path / "app.exe"
    target.write_bytes(b"MZ")
    refused = default_registry().call("debug_tool", {"action": "cdb", "target": str(target), "commands": ["r"]}, ctx)
    assert refused["ok"] is False
    assert "authorized" in refused["error"]


def test_team_runs_coder_then_tester_then_reviewer():
    order = []

    def runner(role):
        def run(prompt: str) -> str:
            order.append(role)
            assert "任务" in prompt
            return f"{role}完成"

        return run

    result = run_team("做这个任务", runners={role: runner(role) for role, _text in ROLES})
    assert order == ["coder", "tester", "reviewer"]
    assert result["result"] == "reviewer完成"
    assert len(result["transcript"]) == 3
