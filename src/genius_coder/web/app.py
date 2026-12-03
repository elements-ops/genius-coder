"""Local web console. It binds to loopback unless the user says otherwise."""

from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from genius_coder.agent.loop import run_agent
from genius_coder.branding import WINDOW_TITLE, about_dict
from genius_coder.resources import ASSET_NAMES, asset_path
from genius_coder.catalogs import PRESETS
from genius_coder.config import (
    ConfigError,
    ServerConfig,
    apply_preset,
    load_config,
    remove_server,
    save_config,
    upsert_server,
    validate_server_name,
)
from genius_coder.doctor import doctor_report
from genius_coder.memory.embed import make_embedder
from genius_coder.memory.store import open_store
from genius_coder.paths import global_memory_dir, project_memory_dir
from genius_coder.providers.base import ProviderError
from genius_coder.providers.registry import build_provider
from genius_coder.runtime import load_runtime, resolve_workspace
from genius_coder.safety.audit import read_recent
from genius_coder.safety.redact import redact_obj
from genius_coder.secrets import delete_secret, provider_account, ssh_account, store_secret
from genius_coder.tools import default_registry
from genius_coder.tools.dev import scan_re_tools, scan_toolchain

STATIC = Path(__file__).resolve().parent / "static"


class TaskRecord:
    def __init__(self, prompt: str, conversation_id: str | None = None):
        self.id = "task_" + uuid.uuid4().hex[:12]
        self.prompt = prompt
        self.conversation_id = conversation_id
        self.status = "running"
        self.events: list[dict] = []
        self.result = ""
        self.error = ""
        self.pending: dict | None = None
        self.approved: bool | None = None
        self.approval = threading.Event()
        self.cancel = threading.Event()
        self.lock = threading.Lock()

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "id": self.id,
                "status": self.status,
                "events": list(self.events),
                "result": self.result,
                "error": self.error,
                "pending": self.pending,
            }


class Hub:
    def __init__(self):
        self.tasks: dict[str, TaskRecord] = {}
        self.lock = threading.Lock()


class TaskIn(BaseModel):
    prompt: str
    workspace: str | None = None
    mode: str | None = None
    conversation_id: str | None = None
    attachments: list[str] = Field(default_factory=list)


class DecisionIn(BaseModel):
    approved: bool


class MemoryIn(BaseModel):
    title: str
    body: str
    tags: str = ""
    scope: str = "global"
    workspace: str | None = None


class MemoryUpdate(BaseModel):
    title: str | None = None
    body: str | None = None
    tags: str | None = None
    scope: str = "global"
    workspace: str | None = None


class ServerIn(BaseModel):
    name: str
    host: str
    user: str = "root"
    port: int = 22
    auth: str = "key"
    key_path: str | None = None
    notes: str = ""


class PasswordIn(BaseModel):
    password: str


class SettingsIn(BaseModel):
    preset: str | None = None
    model: str | None = None
    base_url: str | None = None
    safety_mode: str | None = None
    file_scope: str | None = None
    sandbox_backend: str | None = None
    planning_enabled: bool | None = None
    planning_approval: bool | None = None
    routing_enabled: bool | None = None
    cheap_model: str | None = None
    strong_model: str | None = None
    update_url: str | None = None
    github_repo: str | None = None
    watch_enabled: bool | None = None
    watch_webhook: str | None = None
    language: str | None = None
    theme: str | None = None
    local_enabled: bool | None = None
    local_coding_model: str | None = None
    local_reverse_model: str | None = None
    local_pentest_model: str | None = None


class MaintainIn(BaseModel):
    action: str
    scope: str = "global"
    workspace: str | None = None
    keep_id: str | None = None
    drop_id: str | None = None
    ids: list[str] = Field(default_factory=list)
    backup: str | None = None


class LanguageIn(BaseModel):
    language: str


class LocalSetupIn(BaseModel):
    confirmed: bool = False
    include_reasoning: bool = False
    include_security: bool = False


class PluginInstall(BaseModel):
    git: str = ""
    index_url: str = ""
    name: str = ""
    confirmed: bool = False


class PlaybookIn(BaseModel):
    name: str
    server: str = ""
    service: str = ""
    confirmed: bool = False


class BudgetIn(BaseModel):
    monthly_limit: float = 0
    warn_ratio: float = 0.8
    hard_stop: bool = True


class SkillWrite(BaseModel):
    markdown: str


class TemplateIn(BaseModel):
    destination: str


class KeyIn(BaseModel):
    api_key: str
    preset: str | None = None


class DeployIn(BaseModel):
    app: str
    server: str
    workspace: str | None = None
    domain: str = ""
    email: str = ""
    port: int | None = None
    confirmed: bool = False


class ScheduleIn(BaseModel):
    name: str
    kind: str
    cron: str
    server: str = ""
    remote_path: str = "/var/lib/genius-coder"
    workspace: str = ""
    prompt: str = ""
    channels: list[str] = Field(default_factory=lambda: ["gui", "tray"])


class ReviewIn(BaseModel):
    workspace: str | None = None
    use_model: bool = True
    confirmed: bool = False


class ConfirmIn(BaseModel):
    confirmed: bool = False


class ConversationIn(BaseModel):
    title: str = ""


class ConversationPatch(BaseModel):
    title: str = ""


def create_app(provider_factory=None) -> FastAPI:
    app = FastAPI(title=WINDOW_TITLE)
    app.state.hub = Hub()
    app.state.provider_factory = provider_factory or build_provider
    app.state.local_sources = None
    app.state.local_runners = None
    app.state.local_jobs = {}
    if STATIC.exists():
        app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/assets/{name}")
    def packaged_asset(name: str):
        if name not in ASSET_NAMES:
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.not_found"))
        path = asset_path(name)
        if not path.is_file():
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.logo_missing"))
        return FileResponse(path)

    @app.get("/api/health")
    @app.get("/api/meta")
    def meta():
        data = about_dict()
        data["ok"] = True
        return data

    @app.get("/api/providers")
    def providers():
        from genius_coder.i18n import t

        rows = []
        for key, item in PRESETS.items():
            hint_key = f"provider.{key}.hint"
            label_key = f"provider.{key}.label"
            hint = t(hint_key)
            label = t(label_key)
            rows.append(
                {
                    "id": key,
                    "label": item["label"] if label == label_key else label,
                    "hint": item["hint"] if hint == hint_key else hint,
                    "model": item["model"],
                    "base_url": item["base_url"],
                    "api_key_env": item["api_key_env"],
                    "api_key_optional": item["api_key_optional"],
                    "kind": item["kind"],
                }
            )
        return {"providers": rows}

    @app.get("/api/models")
    def live_models():
        config = load_config()
        try:
            provider = app.state.provider_factory(config)
        except ProviderError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        lister = getattr(provider, "list_models", None)
        if lister is None:
            return {"models": [{"id": config.provider.model, "owned_by": ""}], "source": "config"}
        try:
            models = lister()
        except ProviderError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        return {"models": models, "source": "live", "base_url": config.provider.base_url}

    @app.get("/api/conversations")
    def conversation_list(q: str = ""):
        from genius_coder.conversations import list_conversations

        return {"conversations": list_conversations(q)}

    @app.post("/api/conversations")
    def conversation_create(body: ConversationIn):
        from genius_coder.conversations import create_conversation

        return create_conversation(body.title)

    @app.get("/api/conversations/{conversation_id}")
    def conversation_get(conversation_id: str):
        from genius_coder.conversations import get_conversation
        from genius_coder.i18n import t

        item = get_conversation(conversation_id)
        if item is None:
            raise HTTPException(status_code=404, detail=t("err.not_found"))
        return item

    @app.patch("/api/conversations/{conversation_id}")
    def conversation_rename(conversation_id: str, body: ConversationPatch):
        from genius_coder.conversations import rename_conversation
        from genius_coder.i18n import t

        item = rename_conversation(conversation_id, body.title)
        if item is None:
            raise HTTPException(status_code=404, detail=t("err.not_found"))
        return item

    @app.delete("/api/conversations/{conversation_id}")
    def conversation_delete(conversation_id: str):
        from genius_coder.conversations import delete_conversation
        from genius_coder.i18n import t

        if not delete_conversation(conversation_id):
            raise HTTPException(status_code=404, detail=t("err.not_found"))
        return {"ok": True}

    @app.get("/api/config")
    def get_config():
        return load_config().model_dump()

    @app.put("/api/config")
    def put_config(body: SettingsIn):
        config = load_config()
        try:
            if body.preset:
                apply_preset(config, body.preset)
            if body.model:
                config.provider.model = body.model
            if body.base_url:
                config.provider.base_url = body.base_url
            if body.safety_mode:
                if body.safety_mode not in {"confirm", "auto"}:
                    from genius_coder.i18n import t

                    raise ConfigError(t("err.safety_mode"))
                config.safety.mode = body.safety_mode
            if body.file_scope:
                if body.file_scope not in {"workspace", "machine"}:
                    from genius_coder.i18n import t

                    raise ConfigError(t("err.file_scope"))
                config.safety.file_scope = body.file_scope
            if body.sandbox_backend:
                if body.sandbox_backend not in {"auto", "none", "docker", "windows-sandbox"}:
                    from genius_coder.i18n import t

                    raise ConfigError(t("err.sandbox"))
                config.sandbox.backend = body.sandbox_backend
            if body.planning_enabled is not None:
                config.planning.enabled = body.planning_enabled
            if body.planning_approval is not None:
                config.planning.require_approval = body.planning_approval
            if body.routing_enabled is not None:
                config.routing.enabled = body.routing_enabled
            if body.cheap_model is not None:
                config.routing.cheap.model = body.cheap_model
            if body.strong_model is not None:
                config.routing.strong.model = body.strong_model
                config.routing.planner.model = body.strong_model
            if body.update_url is not None:
                config.update.manifest_url = body.update_url
            if body.github_repo is not None:
                config.update.github_repo = body.github_repo
            if body.watch_enabled is not None:
                config.watch.enabled = body.watch_enabled
            if body.watch_webhook is not None:
                config.watch.webhook_url = body.watch_webhook
            if body.local_enabled is not None:
                config.local.enabled = body.local_enabled
            if body.local_coding_model is not None:
                config.local.coding_model = body.local_coding_model
            if body.local_reverse_model is not None:
                config.local.reverse_model = body.local_reverse_model
            if body.local_pentest_model is not None:
                config.local.pentest_model = body.local_pentest_model
            if body.language:
                from genius_coder.i18n import coerce_language, notify

                try:
                    config.language = coerce_language(body.language)
                except ValueError as exc:
                    raise ConfigError(str(exc)) from exc
                notify(config.language)
            if body.theme:
                if body.theme not in {"dark", "light"}:
                    from genius_coder.i18n import t

                    raise ConfigError(t("err.theme"))
                config.theme = body.theme
        except ConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        save_config(config)
        return config.model_dump()

    @app.post("/api/config/key")
    def put_key(body: KeyIn):
        if not body.api_key.strip():
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.empty_key"))
        config = load_config()
        preset = body.preset or config.provider.preset
        where = store_secret(provider_account(preset), body.api_key.strip())
        return {"ok": True, "stored": where, "preset": preset}

    @app.get("/api/memories")
    def list_memories(scope: str = "global", q: str = "", workspace: str | None = None):
        store = _memory(scope, workspace)
        items = store.search(q, limit=50) if q else store.list_all(50)
        return {"memories": [item.to_dict() for item in items]}

    @app.post("/api/memories")
    def add_memory(body: MemoryIn):
        store = _memory(body.scope, body.workspace)
        try:
            item = store.add(body.title, body.body, body.tags)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return item.to_dict()

    @app.put("/api/memories/{memory_id}")
    def update_memory(memory_id: str, body: MemoryUpdate):
        store = _memory(body.scope, body.workspace)
        try:
            item = store.update(memory_id, title=body.title, body=body.body, tags=body.tags)
        except KeyError as exc:
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_memory")) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return item.to_dict()

    @app.delete("/api/memories/{memory_id}")
    def delete_memory(memory_id: str, scope: str = "global", workspace: str | None = None):
        store = _memory(scope, workspace)
        if not store.delete(memory_id):
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_memory"))
        return {"ok": True}

    @app.get("/api/servers")
    def servers():
        config = load_config()
        return {"servers": [server.model_dump() for server in config.servers]}

    @app.post("/api/servers")
    def add_server(body: ServerIn):
        if body.auth not in {"key", "password"}:
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.auth"))
        try:
            validate_server_name(body.name)
        except ConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not body.host.strip():
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.empty_host"))
        config = load_config()
        upsert_server(config, ServerConfig(**body.model_dump()))
        save_config(config)
        return {"ok": True}

    @app.delete("/api/servers/{name}")
    def delete_server(name: str):
        config = load_config()
        if not remove_server(config, name):
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_server"))
        save_config(config)
        delete_secret(ssh_account(name))
        return {"ok": True}

    @app.post("/api/servers/{name}/password")
    def server_password(name: str, body: PasswordIn):
        config = load_config()
        if not any(server.name == name for server in config.servers):
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_server"))
        if not body.password:
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.empty_password"))
        where = store_secret(ssh_account(name), body.password)
        return {"ok": True, "stored": where}

    @app.get("/api/audit")
    def audit(limit: int = 50):
        return {"events": read_recent(limit)}

    @app.get("/api/toolchain")
    def toolchain():
        from genius_coder.i18n import t

        def localized(rows, prefix):
            copied = []
            for row in rows:
                item = dict(row)
                key = f"{prefix}.{row.get('id')}"
                label = t(key)
                if label != key:
                    item["label"] = label
                copied.append(item)
            return copied

        return {"tools": localized(scan_toolchain(), "tool"), "re_tools": localized(scan_re_tools(), "re")}

    @app.get("/api/doctor")
    def doctor():
        return {"checks": doctor_report()}

    @app.post("/api/tasks")
    def create_task(body: TaskIn):
        if not body.prompt.strip():
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.empty_task"))
        if body.mode and body.mode not in {"confirm", "auto"}:
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.mode"))
        conversation_id = (body.conversation_id or "").strip() or None
        if conversation_id:
            from genius_coder.conversations import append_message, get_conversation
            from genius_coder.i18n import t

            if get_conversation(conversation_id) is None:
                raise HTTPException(status_code=404, detail=t("err.not_found"))
            append_message(
                conversation_id,
                {"role": "user", "content": body.prompt.strip(), "attachments": body.attachments},
            )
        record = TaskRecord(body.prompt.strip(), conversation_id)
        with app.state.hub.lock:
            app.state.hub.tasks[record.id] = record
        thread = threading.Thread(
            target=_run_task,
            args=(app, record, body.workspace, body.mode),
            daemon=True,
        )
        thread.start()
        return {"id": record.id, "status": record.status}

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str):
        record = _task(app, task_id)
        return record.snapshot()

    @app.post("/api/tasks/{task_id}/decision")
    def decide(task_id: str, body: DecisionIn):
        record = _task(app, task_id)
        with record.lock:
            record.approved = body.approved
            record.pending = None
            record.status = "running"
            record.events.append({"type": "approval_decision", "approved": body.approved})
        record.approval.set()
        return {"ok": True}

    @app.post("/api/tasks/{task_id}/cancel")
    def cancel_task(task_id: str):
        record = _task(app, task_id)
        record.cancel.set()
        with record.lock:
            record.status = "cancelled"
            record.events.append({"type": "final", "text": "已取消。"})
        return {"ok": True}

    @app.get("/api/checkpoints")
    def saved_tasks():
        from genius_coder.tasks import list_tasks

        return {"tasks": list_tasks()}

    @app.post("/api/checkpoints/{task_id}/resume")
    def resume_saved(task_id: str):
        from genius_coder.tasks import load_task

        saved = load_task(task_id)
        if saved is None:
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_task_web"))
        record = TaskRecord(saved.get("prompt") or "继续任务")
        with app.state.hub.lock:
            app.state.hub.tasks[record.id] = record

        def runner():
            _run_task(app, record, saved.get("workspace"), None, resume_from=task_id)

        threading.Thread(target=runner, daemon=True).start()
        return {"id": record.id, "status": record.status}

    @app.get("/api/local/status")
    def local_status():
        from genius_coder.localmodels import INSTALLER_URL, detect_hardware, install_argv, ollama_installed, recommend

        error = ""
        try:
            hardware = detect_hardware(app.state.local_sources)
        except Exception as exc:  # noqa: BLE001 — the page must still render
            hardware = {"gpus": [], "source": "none", "vram_mb": 0, "vram_gb": 0.0, "ram_gb": 0.0, "disk_free_gb": 0.0}
            error = f"读取本机硬件信息失败：{exc}"
        try:
            plan = recommend(hardware)
            installed = ollama_installed((app.state.local_runners or {}).get("which"))
            argv = install_argv("nt")
            local = load_config().local.model_dump()
        except Exception as exc:  # noqa: BLE001
            if not error:
                error = f"读取本机硬件信息失败：{exc}"
            plan = {"items": []}
            installed = False
            argv = []
            local = {"enabled": False, "coding_model": "", "reverse_model": "", "pentest_model": ""}
        return {
            "hardware": hardware,
            "ollama": installed,
            "installer_argv": argv,
            "installer_url": INSTALLER_URL,
            "plan": plan,
            "local": local,
            "error": error,
        }

    @app.post("/api/local/setup")
    def local_setup(body: LocalSetupIn):
        import threading
        import uuid

        from genius_coder.localmodels import run_setup

        job_id = "local_" + uuid.uuid4().hex[:10]
        job = {"id": job_id, "status": "running", "events": [], "error": "", "result": None}
        app.state.local_jobs[job_id] = job

        def progress(event: dict) -> None:
            job["events"].append(event)
            job["events"][:] = job["events"][-40:]

        def worker() -> None:
            config = load_config()
            try:
                result = run_setup(
                    config,
                    confirmed=body.confirmed,
                    include_reasoning=body.include_reasoning,
                    include_security=body.include_security,
                    sources=app.state.local_sources,
                    runners=app.state.local_runners,
                    progress=progress,
                )
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc)}
            job["result"] = result
            job["status"] = "done" if result.get("ok") else "error"
            job["error"] = result.get("error") or ""

        threading.Thread(target=worker, daemon=True).start()
        return {"id": job_id}

    @app.get("/api/local/jobs/{job_id}")
    def local_job(job_id: str):
        job = app.state.local_jobs.get(job_id)
        if job is None:
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.not_found"))
        return job

    @app.get("/api/plugins")
    def plugin_list():
        from genius_coder.plugins import list_plugins

        return {"plugins": list_plugins()}

    @app.post("/api/plugins/install")
    def plugin_install(body: PluginInstall):
        from genius_coder.plugins import install_from_index, install_git

        getter = getattr(app.state, "plugin_index", None)
        runner = getattr(app.state, "plugin_runner", None)
        try:
            if body.index_url:
                if getter is None:
                    import json
                    import urllib.request

                    index = json.loads(urllib.request.urlopen(body.index_url, timeout=20).read().decode())
                else:
                    index = getter(body.index_url)
                record = install_from_index(index, body.name, confirmed=body.confirmed, runner=runner)
            elif body.git:
                record = install_git(body.git, confirmed=body.confirmed, runner=runner)
            else:
                from genius_coder.i18n import t

                raise HTTPException(status_code=400, detail=t("plugin.need_source"))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return record

    @app.post("/api/plugins/{name}/enable")
    def plugin_enable(name: str):
        from genius_coder.plugins import set_enabled

        try:
            return set_enabled(name, True)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/plugins/{name}/disable")
    def plugin_disable(name: str):
        from genius_coder.plugins import set_enabled

        try:
            return set_enabled(name, False)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/plugins/{name}/update")
    def plugin_update(name: str):
        from genius_coder.plugins import install_git, list_plugins

        current = next((item for item in list_plugins() if item["name"] == name), None)
        if current is None or not str(current.get("source") or "").startswith(("http://", "https://", "git@")):
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("plugin.no_update"))
        try:
            return install_git(current["source"], confirmed=bool(current.get("enabled")), runner=getattr(app.state, "plugin_runner", None))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/plugins/{name}")
    def plugin_remove(name: str):
        from genius_coder.plugins import uninstall

        if not uninstall(name):
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("plugin.missing"))
        return {"ok": True}

    @app.get("/api/monitor")
    def monitor_view(server: str | None = None):
        from genius_coder.monitor import history

        config = load_config()
        return {"history": history(server), "monitor": config.monitor.model_dump(), "servers": [item.model_dump() for item in config.servers]}

    @app.post("/api/monitor/collect")
    def monitor_collect():
        from genius_coder.monitor import collect, deliver, probe_server

        config = load_config()
        probe = getattr(app.state, "monitor_probe", None)
        rows = []
        alerts = []
        for server in config.servers:
            text = probe(server) if probe else probe_server(server, config)
            row = collect(server.name, text, config.monitor)
            rows.append(row)
            alerts.extend(f"{server.name}: {item}" for item in row["alerts"])
        deliver(config, alerts, channel_poster=getattr(app.state, "channel_poster", None))
        return {"rows": rows, "alerts": alerts}

    @app.post("/api/monitor/playbook")
    def monitor_playbook(body: PlaybookIn):
        from genius_coder.monitor import playbook_plan

        config = load_config()
        try:
            plan = playbook_plan(body.name, service=body.service, config=config)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if plan["needs_confirm"] and not body.confirmed:
            return plan
        runner = getattr(app.state, "monitor_runner", None)
        if runner is not None:
            result = runner(body.server, plan["command"])
        else:
            result = {"ok": False, "error": "没有可用的 SSH 执行器。"}
        result["command"] = plan["command"]
        return result

    @app.get("/api/i18n")
    def i18n_catalog():
        from genius_coder.i18n import catalogs, current_language

        return {"language": current_language(), "catalogs": catalogs()}

    @app.put("/api/language")
    def put_language(body: LanguageIn):
        from genius_coder.i18n import coerce_language, notify

        try:
            language = coerce_language(body.language)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        config = load_config()
        config.language = language
        save_config(config)
        notify(language)
        return {"language": language}

    @app.get("/api/costs")
    def costs():
        from genius_coder.routing import read_costs

        return read_costs()

    @app.get("/api/watch")
    def watch_latest():
        from genius_coder.watch import latest_report

        return latest_report()

    @app.post("/api/watch/run")
    def watch_run():
        from genius_coder.watch import fetch_cert_expiry, notify, run_checks, ssh_probe

        config = load_config()
        report = run_checks(
            config.servers,
            config.watch,
            probe=lambda server: ssh_probe(server, config),
            cert_expiry=fetch_cert_expiry,
            notify=notify,
        )
        return report

    @app.get("/api/update")
    def update_status():
        from genius_coder.updates import check_update, http_get

        return check_update(load_config().update, getter=http_get)

    @app.get("/api/memory/maintain")
    def maintain_preview(scope: str = "global", workspace: str | None = None):
        from genius_coder.memory.maintain import list_backups, preview

        config = load_config()
        store = _memory(scope, workspace)
        report = preview(store, threshold=config.memory.dedupe_threshold, stale_days=config.memory.stale_days)
        report["backups"] = list_backups(store)
        return report

    @app.post("/api/memory/maintain")
    def maintain_apply(body: MaintainIn):
        from genius_coder.memory.maintain import expire, merge, undo

        store = _memory(body.scope, body.workspace)
        try:
            if body.action == "merge":
                return merge(store, body.keep_id or "", body.drop_id or "")
            if body.action == "expire":
                return expire(store, body.ids)
            if body.action == "undo":
                return undo(store, body.backup)
        except (KeyError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        from genius_coder.i18n import t

        raise HTTPException(status_code=400, detail=t("err.maintain_action"))

    @app.get("/api/skills")
    def skills_list():
        from genius_coder.skills import list_skills

        return {"skills": list_skills()}

    @app.get("/api/skills/{name}")
    def skill_read(name: str):
        from genius_coder.skills import read_skill

        try:
            return {"name": name, "markdown": read_skill(name)}
        except FileNotFoundError as exc:
            from genius_coder.i18n import t

            raise HTTPException(status_code=404, detail=t("err.no_skill")) from exc

    @app.put("/api/skills/{name}")
    def skill_write(name: str, body: SkillWrite):
        from genius_coder.skills import write_skill

        try:
            path = write_skill(name, body.markdown)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "path": str(path)}

    @app.post("/api/skills/{name}/apply")
    def skill_apply(name: str, body: TemplateIn):
        from genius_coder.skills import apply_template

        destination = Path(body.destination)
        if not destination.is_absolute():
            destination = Path.cwd() / destination
        try:
            files = apply_template(name, destination)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"ok": True, "files": files}

    @app.post("/api/channels/{name}")
    def channel_message(name: str, payload: dict):
        from genius_coder.channels import inbound

        config = load_config()
        allow = list(getattr(config.channels, f"{name}_allow", []) or [])
        return inbound(name, payload, allow)

    @app.post("/api/team")
    def start_team(body: TaskIn):
        if not body.prompt.strip():
            from genius_coder.i18n import t

            raise HTTPException(status_code=400, detail=t("err.empty_task"))
        record = TaskRecord(body.prompt.strip())
        with app.state.hub.lock:
            app.state.hub.tasks[record.id] = record

        def runner():
            _run_team(app, record, body.workspace)

        threading.Thread(target=runner, daemon=True).start()
        return {"id": record.id, "status": record.status}

    @app.get("/api/knowledge")
    def knowledge_view(workspace: str | None = None):
        from genius_coder.knowledge import overview, search

        root = _workspace_root(workspace)
        data = overview(root)
        data["hits"] = search(root, "")
        return data

    @app.get("/api/knowledge/search")
    def knowledge_search(q: str = "", workspace: str | None = None):
        from genius_coder.knowledge import search

        return {"hits": search(_workspace_root(workspace), q)}

    @app.post("/api/knowledge/rebuild")
    def knowledge_rebuild(workspace: str | None = None, full: bool = False):
        from genius_coder.knowledge import refresh

        return refresh(_workspace_root(workspace), full=full)

    @app.get("/api/costs/summary")
    def cost_summary():
        from genius_coder.routing import budget_decision

        return budget_decision(load_config())

    @app.put("/api/budget")
    def save_budget(body: BudgetIn):
        config = load_config()
        config.budget.monthly_limit = body.monthly_limit
        config.budget.warn_ratio = body.warn_ratio
        config.budget.hard_stop = body.hard_stop
        save_config(config)
        return config.budget.model_dump()

    @app.post("/api/deploy/preview")
    def deploy_preview(body: DeployIn):
        from genius_coder.deploy import build_plan

        try:
            return build_plan(
                _workspace_root(body.workspace),
                app_name=body.app,
                server=body.server,
                domain=body.domain,
                email=body.email,
                port=body.port,
            )
        except (ConfigError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/deploy/apply")
    def deploy_apply(body: DeployIn):
        from genius_coder.deploy import apply_plan

        try:
            root = _workspace_root(body.workspace)
            remote = uploader = None
            if body.confirmed:
                remote, uploader = _ssh_pair(body.server)
            return apply_plan(
                root,
                app_name=body.app,
                server=body.server,
                domain=body.domain,
                email=body.email,
                port=body.port,
                confirmed=body.confirmed,
                remote=remote,
                uploader=uploader,
            )
        except (ConfigError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/deploy/rollback")
    def deploy_rollback(body: DeployIn):
        from genius_coder.deploy import apply_rollback

        try:
            remote = _ssh_pair(body.server)[0] if body.confirmed else None
            return apply_rollback(body.server, body.app, confirmed=body.confirmed, remote=remote)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/schedules")
    def schedule_list():
        from genius_coder.schedule import inbox, load_jobs

        return {"jobs": load_jobs(), "inbox": inbox()}

    @app.post("/api/schedules")
    def schedule_add(body: ScheduleIn):
        from genius_coder.schedule import add_job

        try:
            return add_job(
                name=body.name,
                kind=body.kind,
                cron=body.cron,
                server=body.server,
                remote_path=body.remote_path,
                workspace=body.workspace,
                prompt=body.prompt,
                channels=body.channels,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/schedules/{job_id}")
    def schedule_delete(job_id: str):
        from genius_coder.schedule import remove_job

        return {"ok": remove_job(job_id)}

    @app.get("/api/schedules/history")
    def schedule_history():
        from genius_coder.schedule import history

        return {"history": history()}

    @app.post("/api/schedules/tick")
    def schedule_tick_now():
        from genius_coder.schedule import tick

        config = load_config()

        def remote(server, command: str):
            from genius_coder.sshutil import run_remote

            return run_remote(server, config, command, timeout=config.safety.command_timeout_sec)

        return {"ran": tick(config, remote=remote, prompter=_schedule_prompter(app))}

    @app.post("/api/schedules/register")
    def schedule_register(body: ConfirmIn):
        from genius_coder.schedule import register_windows_task

        return register_windows_task(confirmed=body.confirmed)

    @app.post("/api/review")
    def review_now(body: ReviewIn):
        from genius_coder.review import review

        try:
            root = _workspace_root(body.workspace)
        except ConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        model = _review_model(app) if body.use_model else None
        return review(root, model=model)

    @app.post("/api/review/hook")
    def review_hook(body: ReviewIn):
        from genius_coder.review import install_hook

        try:
            return install_hook(_workspace_root(body.workspace), confirmed=body.confirmed)
        except ConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if os.environ.get("GENIUS_CODER_SCHEDULE", "1") != "0":
        stop = threading.Event()

        def _loop() -> None:
            from genius_coder.schedule import tick
            from genius_coder.sshutil import run_remote

            while not stop.wait(30):
                try:
                    config = load_config()

                    def remote(server, command: str, _config=config):
                        return run_remote(server, _config, command, timeout=_config.safety.command_timeout_sec)

                    tick(config, remote=remote, prompter=_schedule_prompter(app))
                except Exception:
                    continue

        threading.Thread(target=_loop, name="genius-coder-schedule", daemon=True).start()
        app.state.schedule_stop = stop

    return app


def _workspace_root(workspace: str | None):
    try:
        return resolve_workspace(load_config(), workspace)
    except ConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _task(app: FastAPI, task_id: str) -> TaskRecord:
    with app.state.hub.lock:
        record = app.state.hub.tasks.get(task_id)
    if record is None:
        from genius_coder.i18n import t

        raise HTTPException(status_code=404, detail=t("err.no_task_web"))
    return record


def _memory(scope: str, workspace: str | None):
    if scope == "project":
        try:
            config = load_config()
            root = resolve_workspace(config, workspace)
        except ConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        store = open_store(project_memory_dir(root), "project")
        store.embedder = make_embedder(config.memory)
        return store
    if scope != "global":
        from genius_coder.i18n import t

        raise HTTPException(status_code=400, detail=t("err.scope"))
    config = load_config()
    store = open_store(global_memory_dir(), "global")
    store.embedder = make_embedder(config.memory)
    return store


def _run_task(app: FastAPI, record: TaskRecord, workspace: str | None, mode: str | None, resume_from: str | None = None) -> None:
    try:
        config, ctx = load_runtime(workspace)
        provider = app.state.provider_factory(config)
    except (ConfigError, ProviderError) as exc:
        _fail(record, str(exc))
        return

    def emit(event: dict) -> None:
        safe = redact_obj(event)
        with record.lock:
            if safe.get("type") == "approval_required":
                record.approval.clear()
                record.approved = None
                record.pending = safe
                record.status = "awaiting_approval"
            if safe.get("type") == "token" and record.events and record.events[-1].get("type") == "token":
                record.events[-1]["text"] += safe.get("text") or ""
            else:
                record.events.append(safe)
            if safe.get("type") == "final":
                record.result = safe.get("text") or ""

    def approve(tool: str, args: dict, risk, reason: str) -> bool:
        if not record.approval.wait(600):
            return False
        return bool(record.approved)

    try:
        from genius_coder.routing import build_router

        result = run_agent(
            record.prompt,
            config=config,
            ctx=ctx,
            provider=provider,
            registry=default_registry(),
            approver=approve,
            emitter=emit,
            mode=mode,
            resume_from=resume_from,
            router=build_router(config, app.state.provider_factory) if config.routing.enabled or config.local.enabled else None,
            should_cancel=lambda: record.cancel.is_set(),
        )
        with record.lock:
            record.result = result.text
        _remember_reply(record, error=False)
        with record.lock:
            record.status = "done"
    except ProviderError as exc:
        _fail(record, str(exc))
    except Exception as exc:  # noqa: BLE001
        _fail(record, f"任务中断：{exc}")


def _run_team(app: FastAPI, record: TaskRecord, workspace: str | None) -> None:
    from genius_coder.team import ROLES, run_team

    try:
        config, ctx = load_runtime(workspace)
    except ConfigError as exc:
        _fail(record, str(exc))
        return

    def emit(event: dict) -> None:
        safe = redact_obj(event)
        with record.lock:
            if safe.get("type") == "token" and record.events and record.events[-1].get("type") == "token":
                record.events[-1]["text"] += safe.get("text") or ""
            else:
                record.events.append(safe)

    def runner_for(role: str):
        def run(prompt: str) -> str:
            local = config.model_copy(deep=True)
            model = getattr(config.team, f"{role}_model", "") or ""
            if model:
                local.provider.model = model
            try:
                provider = app.state.provider_factory(local)
            except ProviderError as exc:
                return str(exc)
            result = run_agent(
                prompt,
                config=local,
                ctx=ctx,
                provider=provider,
                registry=default_registry(),
                approver=lambda *args: False,
                emitter=lambda event: emit({**event, "role": role}),
                should_cancel=lambda: record.cancel.is_set(),
            )
            return result.text

        return run

    try:
        outcome = run_team(record.prompt, runners={role: runner_for(role) for role, _text in ROLES}, emitter=emit)
        with record.lock:
            record.status = "done"
            record.result = outcome["result"]
            record.events.append({"type": "final", "text": outcome["result"]})
    except Exception as exc:  # noqa: BLE001
        _fail(record, f"协作中断：{exc}")


def _fail(record: TaskRecord, message: str) -> None:
    with record.lock:
        record.error = message
        record.result = message
        record.events.append({"type": "error", "text": message})
    _remember_reply(record, error=True)
    with record.lock:
        record.status = "error"


def _remember_reply(record: TaskRecord, *, error: bool) -> None:
    if not record.conversation_id:
        return
    from genius_coder.conversations import append_message

    with record.lock:
        steps = [
            event
            for event in record.events
            if event.get("type") in {"thinking", "plan", "tool_start", "tool_end", "notice", "error", "budget"}
        ]
        text = record.result or record.error
    append_message(
        record.conversation_id,
        {"role": "assistant", "content": text, "steps": steps, "error": error},
    )


def _ssh_pair(name: str):
    from genius_coder.config import find_server
    from genius_coder.i18n import t
    from genius_coder.sshutil import SSHError, run_remote, upload

    config = load_config()
    server = find_server(config, name)
    if server is None:
        raise HTTPException(status_code=400, detail=t("err.not_found"))

    def remote(command: str) -> dict:
        try:
            return run_remote(server, config, command, timeout=config.safety.command_timeout_sec)
        except SSHError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def uploader(local: Path, remote_path: str) -> None:
        try:
            upload(server, config, local, remote_path)
        except SSHError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return remote, uploader


def _review_model(app: FastAPI):
    from genius_coder.review import review_prompt

    def model(diff: str) -> str:
        provider = app.state.provider_factory(load_config())
        response = provider.complete([{"role": "user", "content": review_prompt(diff)}], [])
        return response.text

    return model


def _schedule_prompter(app: FastAPI):
    def prompter(prompt: str) -> str:
        try:
            provider = app.state.provider_factory(load_config())
            response = provider.complete([{"role": "user", "content": prompt}], [])
            return response.text
        except Exception as exc:  # noqa: BLE001 — a scheduled prompt should be recorded, not crash the loop
            return str(exc)

    return prompter


def serve(host: str, port: int) -> None:
    from genius_coder.desktop import build_server

    build_server(create_app(), host, port, "info").run()
