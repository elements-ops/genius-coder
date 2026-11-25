"""Coder, tester, and reviewer pass a task along in that order."""

from __future__ import annotations

ROLES = (
    ("coder", "你是编码代理。用简体中文完成实现，并说明改了哪些文件。"),
    ("tester", "你是测试代理。根据编码结果设计或运行检查，指出失败和没覆盖的地方。"),
    ("reviewer", "你是审查代理。阅读编码和测试结果，给出是否通过、剩余问题和下一步。"),
)


def role_prompt(role: str, task: str, notes: list[str]) -> str:
    instruction = dict(ROLES)[role]
    previous = "\n\n".join(notes) if notes else "还没有其他角色的结果。"
    return f"{instruction}\n任务：{task}\n\n前面的结果：\n{previous}"


def run_team(task: str, *, runners: dict, emitter=None) -> dict:
    notes: list[str] = []
    transcript = []
    for role, _instruction in ROLES:
        if emitter:
            emitter({"type": "team", "role": role, "status": "running"})
        runner = runners[role]
        text = runner(role_prompt(role, task, notes))
        notes.append(f"[{role}]\n{text}")
        transcript.append({"role": role, "text": text})
        if emitter:
            emitter({"type": "team", "role": role, "status": "done", "text": text})
    return {"ok": True, "transcript": transcript, "result": transcript[-1]["text"]}
