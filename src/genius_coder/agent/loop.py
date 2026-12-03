"""The agent loop: model, tools, approval, audit."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from genius_coder.agent.prompt import build_system_prompt, memory_preface
from genius_coder.config import AppConfig
from genius_coder.i18n import t
from genius_coder.paths import sessions_dir
from genius_coder.knowledge import context_for
from genius_coder.routing import BudgetExceeded, CostLedger, budget_decision, charge, pick_role
from genius_coder.tasks import load_task, parse_plan, plan_prompt, save_task
from genius_coder.providers.base import LLMResponse, ProviderError
from genius_coder.safety.audit import record
from genius_coder.safety.policy import Risk, classify_tool, needs_confirmation
from genius_coder.safety.redact import redact_obj, redact_text
from genius_coder.textutil import clip
from genius_coder.tools.base import Registry, ToolContext

class Cancelled(Exception):
    """The user stopped the current task."""


Approver = Callable[[str, dict, Risk, str], bool]
Emitter = Callable[[dict], None]


def _complete(active, messages, tools, emitter, should_cancel):
    stream = getattr(active, "stream", None)
    if stream is None:
        if should_cancel and should_cancel():
            raise Cancelled()
        return active.complete(messages, tools)
    response = None
    try:
        for kind, payload in stream(messages, tools):
            if should_cancel and should_cancel():
                raise Cancelled()
            if kind == "token":
                _emit(emitter, {"type": "token", "text": payload})
            elif kind == "done":
                response = payload
    except Cancelled:
        raise
    except ProviderError as exc:
        if getattr(exc, "status_code", None):
            raise
        return _fallback_complete(active, messages, tools, emitter, should_cancel)
    except Exception:
        return _fallback_complete(active, messages, tools, emitter, should_cancel)
    if response is None:
        return _fallback_complete(active, messages, tools, emitter, should_cancel)
    return response


def _fallback_complete(active, messages, tools, emitter, should_cancel):
    if should_cancel and should_cancel():
        raise Cancelled()
    _emit(emitter, {"type": "notice", "text": t("err.stream_fallback")})
    return active.complete(messages, tools)


@dataclass
class AgentResult:
    text: str
    session_id: str
    messages: list[dict] = field(default_factory=list)
    stop_reason: str = "done"


def new_session_id() -> str:
    return "ses_" + uuid.uuid4().hex[:12]


def run_agent(
    prompt: str,
    *,
    config: AppConfig,
    ctx: ToolContext,
    provider: Any,
    registry: Registry,
    approver: Approver | None = None,
    emitter: Emitter | None = None,
    session_id: str | None = None,
    prior_messages: list[dict] | None = None,
    mode: str | None = None,
    resume_from: str | None = None,
    router: Callable[[str], Any] | None = None,
    ledger: CostLedger | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> AgentResult:
    if ledger is None:
        ledger = CostLedger(config.routing)
    if resume_from:
        return _resume(resume_from, config=config, ctx=ctx, provider=provider, registry=registry, approver=approver, emitter=emitter, mode=mode, router=router, ledger=ledger, should_cancel=should_cancel)
    prompt = prompt.strip()
    if not prompt:
        raise ProviderError(t("err.empty_task"))
    session_id = session_id or new_session_id()
    safety_mode = mode or config.safety.mode
    messages: list[dict] = [{"role": "system", "content": build_system_prompt(config, ctx.workspace)}]
    preface = _recall(ctx, prompt)
    if preface:
        messages.append({"role": "system", "content": preface})
    try:
        knowledge = context_for(ctx.workspace, prompt)
    except Exception:
        knowledge = None
    if knowledge:
        messages.append({"role": "system", "content": knowledge})
    if prior_messages:
        for message in prior_messages:
            if message.get("role") == "system":
                continue
            messages.append(message)
    messages.append({"role": "user", "content": prompt})
    task_id = "task_" + session_id.removeprefix("ses_")
    plan: list[dict] = []
    if config.planning.enabled:
        try:
            _guard_budget(config, emitter)
        except BudgetExceeded as exc:
            return AgentResult(text=str(exc), session_id=session_id, messages=messages, stop_reason="budget")
        planner = router("planner") if router else provider
        planned = planner.complete([{"role": "user", "content": plan_prompt(prompt)}], [])
        charge(ledger, "planner", getattr(planner, "model", "") or config.provider.model, prompt, planned, config.provider.preset)
        try:
            plan = parse_plan(planned.text or "")
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderError(t("err.plan", detail=exc)) from exc
        _emit(emitter, {"type": "plan", "steps": plan, "task_id": task_id})
        if config.planning.require_approval:
            _emit(emitter, {"type": "approval_required", "tool": "plan", "args": {"steps": plan}, "risk": "dangerous", "reason": t("plan.confirm_reason")})
            approved = bool(approver("plan", {"steps": plan}, Risk.DANGEROUS, t("plan.confirm_reason"))) if approver else False
            if not approved:
                save_task({"id": task_id, "prompt": prompt, "plan": plan, "status": "paused", "messages": messages, "workspace": str(ctx.workspace), "result": t("plan.rejected_saved")})
                return AgentResult(text=t("plan.rejected"), session_id=session_id, messages=messages, stop_reason="plan_rejected")
    _emit(emitter, {"type": "start", "session_id": session_id, "task_id": task_id})
    return _execute(prompt, messages, plan, task_id=task_id, session_id=session_id, config=config, ctx=ctx, provider=provider, registry=registry, approver=approver, emitter=emitter, mode=mode, router=router, ledger=ledger, start_index=0, should_cancel=should_cancel)


def _resume(task_id, **kwargs):
    saved = load_task(task_id)
    if saved is None:
        raise ProviderError(t("err.no_task", id=task_id))
    if saved.get("status") == "done":
        return AgentResult(text=saved.get("result") or "", session_id=saved["id"], messages=saved.get("messages") or [], stop_reason="done")
    config = kwargs["config"]
    return _execute(
        saved.get("prompt") or "",
        saved.get("messages") or [],
        saved.get("plan") or [],
        task_id=saved["id"],
        session_id=saved["id"],
        start_index=int(saved.get("next_step") or 0),
        **kwargs,
    )


def _execute(prompt, messages, plan, *, task_id, session_id, config, ctx, provider, registry, approver, emitter, mode, router, ledger, start_index, should_cancel=None):
    safety_mode = mode or config.safety.mode
    final = ""
    stop = "done"
    previous_failed = False
    step_index = start_index
    for step in range(config.max_agent_steps):
        if should_cancel and should_cancel():
            final = t("status.cancelled_text")
            stop = "cancelled"
            messages.append({"role": "assistant", "content": final})
            _emit(emitter, {"type": "final", "text": final})
            break
        difficulty = plan[step_index]["difficulty"] if plan and step_index < len(plan) else "simple"
        failed = previous_failed
        previous_failed = False
        local_kind = ""
        if config.local.enabled:
            from genius_coder.localmodels import task_kind

            local_kind = task_kind(prompt)
        if local_kind:
            role = local_kind
            active = router(role) if router else provider
        elif config.routing.enabled:
            role = pick_role(difficulty, failed)
            active = router(role) if router else provider
        else:
            role = "primary"
            active = provider
        _emit(emitter, {"type": "thinking", "step": step + 1, "role": role, "task_id": task_id})
        try:
            _guard_budget(config, emitter)
            response: LLMResponse = _complete(active, messages, registry.specs(), emitter, should_cancel)
        except BudgetExceeded as exc:
            final = str(exc)
            stop = "budget"
            messages.append({"role": "assistant", "content": final})
            _emit(emitter, {"type": "final", "text": final})
            break
        except Cancelled:
            final = t("status.cancelled_text")
            stop = "cancelled"
            messages.append({"role": "assistant", "content": final})
            _emit(emitter, {"type": "final", "text": final})
            break
        charge(ledger, role, getattr(active, "model", "") or config.provider.model, prompt, response, config.provider.preset)
        if not response.tool_calls:
            final = response.text or t("status.empty_model")
            messages.append({"role": "assistant", "content": final})
            _emit(emitter, {"type": "final", "text": final})
            break
        messages.append(
            {
                "role": "assistant",
                "content": response.text or "",
                "tool_calls": [
                    {"id": call.id, "name": call.name, "arguments": call.arguments}
                    for call in response.tool_calls
                ],
            }
        )
        for call in response.tool_calls:
            risk, reason = classify_tool(
                call.name,
                call.arguments,
                workspace=ctx.workspace,
                file_scope=config.safety.file_scope,
            )
            needs = needs_confirmation(risk, safety_mode, config.safety.hard_deny_requires_confirm)
            if call.name == "browser":
                from genius_coder.browser import is_risky

                blob = " ".join(str(call.arguments.get(key) or "") for key in ("action", "url", "selector", "value", "text"))
                if is_risky(str(call.arguments.get("action") or ""), blob):
                    needs = True
            approved: bool | None = None
            if needs:
                _emit(
                    emitter,
                    {
                        "type": "approval_required",
                        "tool": call.name,
                        "args": redact_obj(call.arguments),
                        "risk": risk.value,
                        "reason": reason,
                    },
                )
                approved = bool(approver(call.name, call.arguments, risk, reason)) if approver else False
                if not approved:
                    result = {"ok": False, "error": t("status.denied_text"), "risk": risk.value}
                    _finish_tool(messages, emitter, session_id, call, risk, call.arguments, result, approved)
                    continue
            _emit(emitter, {"type": "tool_start", "tool": call.name, "args": redact_obj(call.arguments), "risk": risk.value})
            result = registry.call(call.name, call.arguments, ctx)
            if not result.get("ok", True):
                previous_failed = True
            _finish_tool(messages, emitter, session_id, call, risk, call.arguments, result, approved)
        step_index += 1
        save_task({"id": task_id, "prompt": prompt, "plan": plan, "status": "running", "next_step": step_index, "messages": messages, "workspace": str(ctx.workspace), "result": final})
        continue
    else:
        stop = "max_steps"
        final = t("status.max_steps_text")
        messages.append({"role": "assistant", "content": final})
        _emit(emitter, {"type": "final", "text": final})

    save_task({"id": task_id, "prompt": prompt, "plan": plan, "status": "done" if stop == "done" else stop, "next_step": step_index, "messages": messages, "workspace": str(ctx.workspace), "result": final})
    save_session(session_id, messages, ctx.workspace, final)
    return AgentResult(text=final, session_id=session_id, messages=messages, stop_reason=stop)


def _finish_tool(messages, emitter, session_id, call, risk: Risk, args, result, approved) -> None:
    safe_result = redact_obj(result)
    summary = json.dumps(safe_result, ensure_ascii=False)
    record(
        session_id=session_id,
        tool=call.name,
        risk=risk.value,
        args=args,
        ok=bool(result.get("ok")),
        summary=summary,
        approved=approved,
    )
    shown, _ = clip(summary, 4000)
    content, _ = clip(summary, 12000)
    messages.append(
        {
            "role": "tool",
            "tool_call_id": call.id,
            "name": call.name,
            "content": content,
        }
    )
    _emit(emitter, {"type": "tool_end", "tool": call.name, "ok": bool(result.get("ok")), "result": shown})


def _recall(ctx: ToolContext, prompt: str) -> str | None:
    snippets: list[str] = []
    for store in (ctx.project_memory, ctx.global_memory):
        try:
            hits = store.search(prompt, limit=3)
        except Exception:
            continue
        for item in hits:
            body, _ = clip(item.body, 500)
            snippets.append(f"[{item.scope}] {item.title}\n{body}")
    return memory_preface(snippets)


def _emit(emitter: Emitter | None, event: dict) -> None:
    if emitter:
        emitter(event)


def _guard_budget(config: AppConfig, emitter) -> None:
    decision = budget_decision(config)
    if decision["warning"]:
        _emit(emitter, {"type": "budget", "text": decision["warning"]})
    if decision["blocked"]:
        raise BudgetExceeded(decision["warning"] or t("budget.stopped"))


def save_session(session_id: str, messages: list[dict], workspace: Path, result: str) -> Path:
    folder = sessions_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{session_id}.json"
    payload = {
        "id": session_id,
        "workspace": str(workspace),
        "result": redact_text(result),
        "messages": redact_obj(messages),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (folder / "latest").write_text(session_id, encoding="utf-8")
    return path


def load_latest_session() -> dict | None:
    pointer = sessions_dir() / "latest"
    if not pointer.exists():
        return None
    session_id = pointer.read_text(encoding="utf-8").strip()
    path = sessions_dir() / f"{session_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
