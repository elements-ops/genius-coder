"""天才程序员 command line."""

from __future__ import annotations

import ctypes
import json
import os
import sys

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from genius_coder.agent.loop import load_latest_session, run_agent
from genius_coder.branding import WINDOW_TITLE, about_text
from genius_coder.i18n import t
from genius_coder.catalogs import PRESETS, RECIPES
from genius_coder.config import (
    AppConfig,
    ConfigError,
    ServerConfig,
    apply_preset,
    load_config,
    remove_server,
    save_config,
    set_field,
    upsert_server,
    validate_server_name,
)
from genius_coder.desktop import launch as launch_desktop
from genius_coder.doctor import doctor_report
from genius_coder.memory.embed import make_embedder
from genius_coder.memory.store import open_store, write_memory_readme
from genius_coder.paths import ensure_home, global_memory_dir, project_memory_dir
from genius_coder.providers.base import ProviderError
from genius_coder.providers.registry import build_provider
from genius_coder.runtime import load_runtime
from genius_coder.safety.audit import read_recent
from genius_coder.safety.policy import Risk
from genius_coder.secrets import (
    delete_secret,
    provider_account,
    recipe_account,
    ssh_account,
    store_secret,
)
from genius_coder.tools import default_registry
from genius_coder.tools.dev import install_argv, scan_toolchain

console = Console()
app = typer.Typer(add_completion=False, help="天才程序员 GeniusCoder — 运行在本机的编程代理。作者：山泽野修", no_args_is_help=False)
config_app = typer.Typer(help="查看和修改配置。密钥不写在配置文件里。")
memory_app = typer.Typer(help="管理全局或项目记忆。")
server_app = typer.Typer(help="管理 SSH 服务器库存。")
toolchain_app = typer.Typer(help="检查或安装开发工具链。")
audit_app = typer.Typer(help="查看操作审计。")
app.add_typer(config_app, name="config")
app.add_typer(memory_app, name="memory")
app.add_typer(server_app, name="server")
app.add_typer(toolchain_app, name="toolchain")
app.add_typer(audit_app, name="audit")


def _prepare_console() -> None:
    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
        try:
            ctypes.windll.kernel32.SetConsoleTitleW(WINDOW_TITLE)
        except Exception:
            pass


def _print_banner() -> None:
    console.print(Panel(about_text(), title=WINDOW_TITLE, border_style="red"), markup=False)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-V", help="显示名称、版本和作者"),
) -> None:
    _prepare_console()
    if version or ctx.invoked_subcommand is None:
        _print_banner()
    if version:
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())


@app.command("about")
def about() -> None:
    """显示关于信息。"""
    _prepare_console()
    _print_banner()


@app.command("version")
def version_command() -> None:
    """显示版本。"""
    _prepare_console()
    console.print(about_text(), markup=False)


@app.command("init")
def init() -> None:
    """创建配置目录、默认配置和记忆说明。"""
    _prepare_console()
    ensure_home()
    write_memory_readme(global_memory_dir(), "全局")
    if not (ensure_home() / "config.json").exists():
        save_config(AppConfig())
    _print_banner()
    console.print("已准备好配置目录。接下来运行 [bold]genius-coder config use deepseek[/bold] 和 [bold]genius-coder config set-key[/bold]。")


@app.command("providers")
def providers() -> None:
    """列出可切换的模型供应商。"""
    _prepare_console()
    table = Table(title=t("cli.providers_title"), show_lines=False)
    table.add_column(t("cli.col.id"))
    table.add_column(t("cli.col.name"))
    table.add_column(t("cli.col.model"))
    table.add_column(t("cli.col.env"))
    for key, item in PRESETS.items():
        table.add_row(key, item["label"], item["model"], item["api_key_env"])
    console.print(table)


@app.command("doctor")
def doctor() -> None:
    """检查 Python、密钥、Git 和凭据存储。"""
    _prepare_console()
    table = Table(title=t("cli.doctor_title"))
    table.add_column(t("cli.col.item"))
    table.add_column(t("cli.col.status"))
    table.add_column(t("cli.col.detail"))
    for row in doctor_report():
        table.add_row(row["name"], t("doctor.pass") if row["ok"] else t("doctor.needs"), str(row["detail"]))
    console.print(table)


@app.command("run")
def run_command(
    prompt: str = typer.Argument(..., help="要完成的任务"),
    workspace: str | None = typer.Option(None, "--workspace", "-w", help="工作区目录"),
    mode: str | None = typer.Option(None, "--mode", help="confirm 或 auto"),
    continue_session: bool = typer.Option(False, "--continue", help="接上一次会话"),
) -> None:
    """把一件事交给代理，直到做完或需要你确认。"""
    _prepare_console()
    _execute(prompt, workspace, mode, continue_session)


@app.command("chat")
def chat(
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    mode: str | None = typer.Option(None, "--mode"),
) -> None:
    """连续对话。空行退出。"""
    _prepare_console()
    _print_banner()
    console.print(t("cli.chat.prompt"))
    prior = None
    while True:
        try:
            prompt = console.input(f"[bold red]{t('cli.you')}[/bold red] › ")
        except (EOFError, KeyboardInterrupt):
            console.print("\n" + t("cli.exit"))
            return
        if not prompt.strip():
            console.print(t("cli.exit"))
            return
        prior = _execute(prompt, workspace, mode, continue_session=prior is not None, return_messages=True) or prior


def _execute(prompt: str, workspace: str | None, mode: str | None, continue_session: bool, return_messages: bool = False, resume_from: str | None = None):
    try:
        config, ctx = load_runtime(workspace)
        provider = build_provider(config)
    except (ConfigError, ProviderError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    prior = None
    if continue_session:
        latest = load_latest_session()
        if latest:
            prior = latest.get("messages") or []
    registry = default_registry()
    from genius_coder.routing import build_router

    router = build_router(config, build_provider) if config.routing.enabled or config.local.enabled else None

    def emit(event: dict) -> None:
        kind = event.get("type")
        if kind == "thinking":
            console.print(f"[dim]{t('cli.thinking', step=event['step'])}[/dim]")
        elif kind == "tool_start":
            console.print(f"[cyan]→ {event['tool']}[/cyan]  {event.get('risk', '')}")
        elif kind == "tool_end":
            mark = t("cli.tool_done") if event.get("ok") else t("cli.tool_fail")
            console.print(f"[cyan]← {event['tool']}[/cyan] {mark}")
        elif kind == "approval_required":
            console.print(Panel(f"{event['tool']}\n{event['reason']}\n{event['args']}", title=t("cli.need_confirm"), border_style="yellow"))
        elif kind == "token":
            console.print(event.get("text") or "", end="")
        elif kind == "final":
            console.print(Panel(event.get("text") or "", title="天才程序员", border_style="red"))

    def approve(tool: str, args: dict, risk: Risk, reason: str) -> bool:
        if not sys.stdin.isatty():
            console.print(f"[yellow]{t('cli.not_tty')}[/yellow]")
            return False
        answer = typer.prompt(t("cli.allow_prompt"), default="n")
        return answer.strip().lower() in {"y", "yes", "是"}

    try:
        result = run_agent(
            prompt,
            config=config,
            ctx=ctx,
            provider=provider,
            registry=registry,
            approver=approve,
            emitter=emit,
            prior_messages=prior,
            mode=mode,
            resume_from=resume_from,
            router=router,
        )
    except ProviderError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    except KeyboardInterrupt:
        console.print("\n" + t("cli.interrupted"))
        raise typer.Exit(code=130)
    if return_messages:
        return result.messages
    return None


@app.command("gui")
def gui() -> None:
    """打开桌面窗口。Windows 上使用系统 WebView2，并在托盘保留图标。"""
    _prepare_console()
    _print_banner()
    try:
        launch_desktop()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)


@app.command("web")
def web(
    host: str | None = typer.Option(None, "--host", help="默认 127.0.0.1"),
    port: int | None = typer.Option(None, "--port", help="默认 47621"),
    open_browser: bool = typer.Option(False, "--open", help="用浏览器打开"),
) -> None:
    """启动本地 Web 控制台。"""
    _prepare_console()
    config = load_config()
    bind_host = host or config.web_host
    bind_port = port or config.web_port
    if bind_host not in {"127.0.0.1", "localhost", "::1"}:
        console.print(f"[yellow]{t('cli.public_bind')}[/yellow]")
    url = f"http://{bind_host}:{bind_port}"
    _print_banner()
    console.print(t("cli.console", url=url))
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    from genius_coder.web.app import serve

    serve(bind_host, bind_port)


@config_app.command("show")
def config_show() -> None:
    """打印当前配置。"""
    _prepare_console()
    config = load_config()
    console.print_json(data=config.model_dump())


@config_app.command("use")
def config_use(preset: str = typer.Argument(..., help="例如 deepseek、qwen、ollama、anthropic")) -> None:
    """切换模型供应商预设。"""
    _prepare_console()
    config = load_config()
    try:
        apply_preset(config, preset)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    save_config(config)
    item = PRESETS[preset]
    console.print(f"已切换到 {item['label']}，模型 {config.provider.model}。")
    if not config.provider.api_key_optional:
        console.print(f"请设置密钥：genius-coder config set-key，或环境变量 {config.provider.api_key_env}")


@config_app.command("set")
def config_set(key: str = typer.Argument(...), value: str = typer.Argument(...)) -> None:
    """修改一项配置，例如 safety.mode auto。"""
    _prepare_console()
    config = load_config()
    try:
        set_field(config, key, value)
        save_config(config)
    except (ConfigError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"已设置 {key}")


@config_app.command("set-key")
def config_set_key(preset: str | None = typer.Argument(None, help="供应商标识，默认当前配置")) -> None:
    """把 API 密钥写入凭据存储。"""
    _prepare_console()
    config = load_config()
    name = preset or config.provider.preset
    if name not in PRESETS and name != config.provider.preset:
        console.print("[red]未知供应商。先运行 genius-coder providers。[/red]")
        raise typer.Exit(code=1)
    secret = typer.prompt("API 密钥（输入时不显示）", hide_input=True)
    where = store_secret(provider_account(name), secret)
    place = "Windows 凭据管理器" if where == "keyring" else "本地凭据文件"
    console.print(f"已写入{place}，账户 provider:{name}。不会进入配置文件或审计日志。")


def _memory_store(project: bool, workspace: str | None):
    if project:
        from genius_coder.runtime import resolve_workspace

        config = load_config()
        root = resolve_workspace(config, workspace)
        store = open_store(project_memory_dir(root), "project")
        store.embedder = make_embedder(config.memory)
        write_memory_readme(store.root, "项目")
        return store
    ensure_home()
    config = load_config()
    store = open_store(global_memory_dir(), "global")
    store.embedder = make_embedder(config.memory)
    write_memory_readme(store.root, "全局")
    return store


@memory_app.command("list")
def memory_list(
    project: bool = typer.Option(False, "--project", help="使用当前工作区的记忆"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """列出记忆。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    items = store.list_all()
    if not items:
        console.print("还没有记忆。用 genius-coder memory add 写一条。")
        return
    table = Table(title="项目记忆" if project else "全局记忆")
    table.add_column("id")
    table.add_column("标题")
    table.add_column("标签")
    table.add_column("更新")
    for item in items:
        table.add_row(item.id, item.title, item.tags, item.updated_at)
    console.print(table)


@memory_app.command("add")
def memory_add(
    title: str = typer.Option(..., "--title"),
    body: str = typer.Option(..., "--body"),
    tags: str = typer.Option("", "--tags"),
    project: bool = typer.Option(False, "--project"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """新增一条记忆，同时写成 Markdown。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    try:
        item = store.add(title, body, tags)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"已保存 {item.id}")
    console.print(item.source_path)


@memory_app.command("search")
def memory_search(
    query: str = typer.Argument(...),
    project: bool = typer.Option(False, "--project"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """搜索记忆。中文按子串匹配。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    items = store.search(query)
    if not items:
        console.print("没有匹配的记忆。")
        return
    for item in items:
        console.print(Panel(item.body, title=f"{item.title}  {item.id}", subtitle=item.tags or None))


@memory_app.command("update")
def memory_update(
    memory_id: str = typer.Argument(...),
    title: str | None = typer.Option(None, "--title"),
    body: str | None = typer.Option(None, "--body"),
    tags: str | None = typer.Option(None, "--tags"),
    project: bool = typer.Option(False, "--project"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """修改一条记忆。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    try:
        item = store.update(memory_id, title=title, body=body, tags=tags)
    except KeyError:
        console.print("[red]没有这条记忆。[/red]")
        raise typer.Exit(code=1)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"已更新 {item.id}")


@memory_app.command("delete")
def memory_delete(
    memory_id: str = typer.Argument(...),
    project: bool = typer.Option(False, "--project"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """删除一条记忆。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    if not store.delete(memory_id):
        console.print("[red]没有这条记忆。[/red]")
        raise typer.Exit(code=1)
    console.print(f"已删除 {memory_id}")


@memory_app.command("sync")
def memory_sync(
    project: bool = typer.Option(False, "--project"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
) -> None:
    """把手工修改过的 Markdown 同步进索引。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    count = store.sync()
    console.print(f"已同步 {count} 条笔记。")


@memory_app.command("path")
def memory_path(project: bool = typer.Option(False, "--project"), workspace: str | None = typer.Option(None, "-w")) -> None:
    """打印记忆目录，方便用编辑器打开。"""
    _prepare_console()
    store = _memory_store(project, workspace)
    console.print(str(store.notes))


@server_app.command("list")
def server_list() -> None:
    """列出服务器。"""
    _prepare_console()
    config = load_config()
    if not config.servers:
        console.print("还没有服务器。示例：genius-coder server add lab 10.0.0.8 --user ubuntu")
        return
    table = Table(title="服务器")
    table.add_column("名称")
    table.add_column("地址")
    table.add_column("用户")
    table.add_column("认证")
    table.add_column("备注")
    for server in config.servers:
        table.add_row(server.name, f"{server.host}:{server.port}", server.user, server.auth, server.notes)
    console.print(table)


@server_app.command("add")
def server_add(
    name: str = typer.Argument(...),
    host: str = typer.Argument(...),
    user: str = typer.Option("root", "--user"),
    port: int = typer.Option(22, "--port"),
    auth: str = typer.Option("key", "--auth", help="key 或 password"),
    key_path: str | None = typer.Option(None, "--key-path"),
    notes: str = typer.Option("", "--notes"),
) -> None:
    """把一台服务器写进库存。密码不要写在这里。"""
    _prepare_console()
    if auth not in {"key", "password"}:
        console.print("[red]auth 只能是 key 或 password。[/red]")
        raise typer.Exit(code=1)
    try:
        validate_server_name(name)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    config = load_config()
    upsert_server(
        config,
        ServerConfig(name=name, host=host, user=user, port=port, auth=auth, key_path=key_path, notes=notes),
    )
    save_config(config)
    console.print(f"已保存服务器 {name}。")
    if auth == "password":
        console.print(f"接着运行 genius-coder server password {name}")
    else:
        console.print(f"首次连接前运行 genius-coder server trust {name}")


@server_app.command("remove")
def server_remove(name: str = typer.Argument(...)) -> None:
    """从库存移除服务器，并删除对应密码。"""
    _prepare_console()
    config = load_config()
    if not remove_server(config, name):
        console.print("[red]没有这台服务器。[/red]")
        raise typer.Exit(code=1)
    save_config(config)
    delete_secret(ssh_account(name))
    console.print(f"已移除 {name}")


@server_app.command("password")
def server_password(name: str = typer.Argument(...)) -> None:
    """把 SSH 密码写入凭据存储。"""
    _prepare_console()
    config = load_config()
    if not any(server.name == name for server in config.servers):
        console.print("[red]请先 server add。[/red]")
        raise typer.Exit(code=1)
    secret = typer.prompt("SSH 密码（输入时不显示）", hide_input=True)
    where = store_secret(ssh_account(name), secret)
    place = "Windows 凭据管理器" if where == "keyring" else "本地凭据文件"
    console.print(f"已写入{place}。")


@server_app.command("secret")
def server_secret(name: str = typer.Argument(...), secret_name: str = typer.Argument(...)) -> None:
    """保存配方用的远程密码，例如 postgres_password。"""
    _prepare_console()
    secret = typer.prompt(f"{secret_name}（输入时不显示）", hide_input=True)
    store_secret(recipe_account(name, secret_name), secret)
    console.print("已保存。执行配方时从标准输入送入远程 shell，不会放进命令参数。")


@server_app.command("trust")
def server_trust(name: str = typer.Argument(...)) -> None:
    """首次连接并保存主机密钥。"""
    _prepare_console()
    from genius_coder.config import find_server
    from genius_coder.sshutil import SSHError, trust_server

    config = load_config()
    server = find_server(config, name)
    if server is None:
        console.print("[red]没有这台服务器。[/red]")
        raise typer.Exit(code=1)
    try:
        path = trust_server(server, config)
    except SSHError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"已信任 {server.host}，主机密钥写入 {path}")


@server_app.command("recipes")
def server_recipes() -> None:
    """列出远程部署配方。"""
    _prepare_console()
    for key, spec in RECIPES.items():
        params = "、".join(spec["params"]) or "无"
        console.print(f"[bold]{key}[/bold]  {spec['title']}  参数：{params}")


@toolchain_app.command("scan")
def toolchain_scan() -> None:
    """扫描本机开发工具。"""
    _prepare_console()
    table = Table(title=t("cli.toolchain_title"))
    table.add_column(t("cli.col.id"))
    table.add_column(t("cli.col.name"))
    table.add_column(t("cli.col.status"))
    table.add_column(t("tools.path"))
    for row in scan_toolchain():
        table.add_row(row["id"], row["label"], t("cli.installed") if row["installed"] else t("cli.missing_tool"), row["path"] or "")
    console.print(table)


@toolchain_app.command("install")
def toolchain_install(
    package: str = typer.Argument(...),
    manager: str | None = typer.Option(None, "--manager"),
    yes: bool = typer.Option(False, "--yes", help="跳过确认"),
) -> None:
    """用 winget、scoop 或 choco 安装工具链。仅 Windows。"""
    _prepare_console()
    from genius_coder.tools.dev import choose_installer

    config = load_config()
    chosen = choose_installer(manager or config.toolchain_installer)
    if not chosen:
        console.print("[red]没有找到 winget、scoop 或 choco。[/red]")
        raise typer.Exit(code=1)
    try:
        argv = install_argv(chosen, package)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print("将执行：" + " ".join(argv))
    if not yes:
        answer = typer.prompt("确认安装？输入 y 或 n", default="n")
        if answer.strip().lower() not in {"y", "yes", "是"}:
            console.print("已取消。")
            raise typer.Exit()
    if os.name != "nt" and os.environ.get("GENIUS_CODER_ALLOW_INSTALL") != "1":
        console.print("[red]自动安装只在 Windows 上执行。[/red]")
        raise typer.Exit(code=1)
    import subprocess

    completed = subprocess.run(argv, check=False)
    raise typer.Exit(code=completed.returncode)


@audit_app.command("show")
def audit_show(limit: int = typer.Option(30, "--limit")) -> None:
    """查看最近的操作记录。密钥已隐藏。"""
    _prepare_console()
    events = read_recent(limit)
    if not events:
        console.print("还没有操作记录。")
        return
    for event in events:
        console.print(
            f"{event.get('ts')}  {event.get('tool')}  {event.get('risk')}  "
            f"{'成功' if event.get('ok') else '失败'}"
        )
        console.print(f"  {event.get('summary')}")


task_app = typer.Typer(help="查看和继续已保存的任务。")
app.add_typer(task_app, name="task")


@task_app.command("list")
def task_list() -> None:
    """列出已保存的任务。"""
    _prepare_console()
    from genius_coder.tasks import list_tasks

    rows = list_tasks()
    if not rows:
        console.print("还没有保存的任务。打开计划功能后，长任务会写到这里。")
        return
    for row in rows:
        console.print(f"{row['id']}  {row['status']}  {row['prompt']}")


@task_app.command("resume")
def task_resume(task_id: str = typer.Argument(...), workspace: str | None = typer.Option(None, "--workspace", "-w")) -> None:
    """从上次检查点继续一个任务。"""
    _prepare_console()
    _execute("", workspace, None, False, resume_from=task_id)


@app.command("update")
def update_check() -> None:
    """检查是否有新版本。没有校验和时不会下载。"""
    _prepare_console()
    from genius_coder.updates import check_update, http_get

    result = check_update(load_config().update, getter=http_get)
    if not result.get("ok"):
        console.print(result.get("error") or "检查失败。")
        raise typer.Exit(code=1)
    if result["newer"]:
        console.print(f"发现新版本 {result['version']}，当前是 {result['current']}。")
        if result["can_download"]:
            console.print("清单包含校验和，可以下载后核对。")
        else:
            console.print("清单没有 sha256，已拒绝下载。")
    else:
        console.print(f"当前 {result['current']} 已是清单中的版本。")


@memory_app.command("maintain")
def memory_maintain(project: bool = typer.Option(False, "--project")) -> None:
    """查看相似或过期的记忆。真正合并请在网页里确认。"""
    _prepare_console()
    from genius_coder.memory.maintain import preview

    config = load_config()
    store = _memory_store(project, None)
    report = preview(store, threshold=config.memory.dedupe_threshold, stale_days=config.memory.stale_days)
    console.print(f"相似 {len(report['duplicates'])} 对，过期 {len(report['stale'])} 条。")
    for pair in report["duplicates"]:
        console.print(f"{pair['score']}  {pair['keep']['title']}  ≈  {pair['drop']['title']}")


@server_app.command("watch")
def server_watch() -> None:
    """立刻巡检一次库存服务器。"""
    _prepare_console()
    from genius_coder.watch import fetch_cert_expiry, run_checks, ssh_probe

    config = load_config()
    if not config.servers:
        console.print(t("cli.watch_none"))
        raise typer.Exit(code=1)
    report = run_checks(config.servers, config.watch, probe=lambda server: ssh_probe(server, config), cert_expiry=fetch_cert_expiry, notify=lambda title, body, url: None)
    for row in report["results"]:
        state = t("cli.watch_ok") if row["ok"] else "；".join(row["alerts"])
        console.print(f"{row['server']}  {state}")


local_app = typer.Typer(help="检测本机并配置 Ollama 模型。")
deploy_app = typer.Typer(help="把本地项目部署到已保存的服务器。")
schedule_app = typer.Typer(help="按 cron 运行备份、漏洞扫描和自定义提示。")
review_app = typer.Typer(help="审查暂存改动，并可安装 pre-commit 钩子。")
app.add_typer(local_app, name="local")
app.add_typer(deploy_app, name="deploy")
app.add_typer(schedule_app, name="schedule")
app.add_typer(review_app, name="review")


@local_app.command("status")
def local_status() -> None:
    """显示显存、内存、磁盘和推荐模型。"""
    _prepare_console()
    from genius_coder.localmodels import detect_hardware, ollama_installed, recommend

    hardware = detect_hardware()
    plan = recommend(hardware)
    console.print(f"GPU {hardware['source']}  VRAM {hardware['vram_gb']} GB  RAM {hardware['ram_gb']} GB  {t('local.disk_free')} {hardware['disk_free_gb']} GB")
    console.print(t("local.ollama_yes") if ollama_installed() else t("local.ollama_no"))
    for item in plan["items"]:
        mark = t("local.optional") if item["optional"] else t("local.required")
        console.print(f"{item['role']}  {item['model']}  {item['size_gb']} GB  {mark}")


@local_app.command("setup")
def local_setup_cmd(
    yes: bool = typer.Option(False, "--yes", help="确认安装 Ollama 并下载模型"),
    reasoning: bool = typer.Option(False, "--reasoning", help="同时拉取 deepseek-r1"),
    security: bool = typer.Option(False, "--security", help="导入 WhiteRabbitNeo"),
) -> None:
    """按显存拉取编码、逆向和可选安全模型，并改用本机 Ollama。"""
    _prepare_console()
    from genius_coder.localmodels import run_setup

    if not yes:
        answer = typer.prompt(t("local.confirm_prompt"), default="n")
        yes = answer.strip().lower() in {"y", "yes", "是"}
    result = run_setup(load_config(), confirmed=yes, include_reasoning=reasoning, include_security=security)
    if not result.get("ok"):
        console.print(f"[red]{result.get('error')}[/red]")
        raise typer.Exit(code=1)
    console.print(t("local.ready"))


def _workspace_or_cwd(workspace: str | None):
    from pathlib import Path

    return Path(workspace).expanduser().resolve() if workspace else Path.cwd()


def _ssh_pair(name: str):
    from genius_coder.config import find_server
    from genius_coder.sshutil import run_remote, upload

    config = load_config()
    server = find_server(config, name)
    if server is None:
        console.print(f"[red]没有名为 {name} 的服务器。[/red]")
        raise typer.Exit(code=1)

    def remote(command: str) -> dict:
        return run_remote(server, config, command, timeout=config.safety.command_timeout_sec)

    def uploader(local, remote_path: str) -> None:
        upload(server, config, local, remote_path)

    return remote, uploader


@deploy_app.command("preview")
def deploy_preview(
    app_name: str = typer.Option(..., "--app"),
    server: str = typer.Option(..., "--server"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    domain: str = typer.Option("", "--domain"),
    email: str = typer.Option("", "--email"),
    port: int | None = typer.Option(None, "--port"),
) -> None:
    """预览部署步骤，不连接服务器。"""
    _prepare_console()
    from genius_coder.deploy import build_plan

    plan = build_plan(_workspace_or_cwd(workspace), app_name=app_name, server=server, domain=domain, email=email, port=port)
    console.print_json(json.dumps(plan, ensure_ascii=False))
    if not plan.get("ok"):
        raise typer.Exit(code=1)


@deploy_app.command("apply")
def deploy_apply(
    app_name: str = typer.Option(..., "--app"),
    server: str = typer.Option(..., "--server"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    domain: str = typer.Option("", "--domain"),
    email: str = typer.Option("", "--email"),
    port: int | None = typer.Option(None, "--port"),
    yes: bool = typer.Option(False, "--yes", help="确认后才会真正部署"),
) -> None:
    """确认后通过 SSH 部署。未确认时只打印计划。"""
    _prepare_console()
    from genius_coder.deploy import apply_plan

    remote = uploader = None
    if yes:
        remote, uploader = _ssh_pair(server)
    plan = apply_plan(
        _workspace_or_cwd(workspace),
        app_name=app_name,
        server=server,
        domain=domain,
        email=email,
        port=port,
        confirmed=yes,
        remote=remote,
        uploader=uploader,
    )
    console.print_json(json.dumps(plan, ensure_ascii=False))
    if not plan.get("ok") or (yes and not plan.get("applied")):
        raise typer.Exit(code=1)


@deploy_app.command("rollback")
def deploy_rollback(
    app_name: str = typer.Option(..., "--app"),
    server: str = typer.Option(..., "--server"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """回滚到上一版。未确认时只打印将执行的命令。"""
    _prepare_console()
    from genius_coder.deploy import apply_rollback

    remote = _ssh_pair(server)[0] if yes else None
    plan = apply_rollback(server, app_name, confirmed=yes, remote=remote)
    console.print_json(json.dumps(plan, ensure_ascii=False))
    if not plan.get("ok") or (yes and not plan.get("applied")):
        raise typer.Exit(code=1)


@schedule_app.command("list")
def schedule_list() -> None:
    """列出计划任务。"""
    _prepare_console()
    from genius_coder.schedule import load_jobs

    console.print_json(json.dumps(load_jobs(), ensure_ascii=False))


@schedule_app.command("add")
def schedule_add(
    name: str = typer.Option(..., "--name"),
    kind: str = typer.Option(..., "--kind", help="backup、audit 或 prompt"),
    cron: str = typer.Option(..., "--cron"),
    server: str = typer.Option("", "--server"),
    remote_path: str = typer.Option("/var/lib/genius-coder", "--path"),
    workspace: str = typer.Option("", "--workspace", "-w"),
    prompt: str = typer.Option("", "--prompt"),
) -> None:
    """添加一条 cron 任务。"""
    _prepare_console()
    from genius_coder.schedule import add_job

    try:
        job = add_job(name=name, kind=kind, cron=cron, server=server, remote_path=remote_path, workspace=workspace, prompt=prompt)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(job["id"])


@schedule_app.command("tick")
def schedule_tick() -> None:
    """执行当前分钟到期的任务。Windows 任务计划也会调用这条命令。"""
    _prepare_console()
    from genius_coder.schedule import tick
    from genius_coder.sshutil import run_remote

    config = load_config()

    def remote(server, command: str) -> dict:
        return run_remote(server, config, command, timeout=config.safety.command_timeout_sec)

    done = tick(config, remote=remote)
    console.print_json(json.dumps(done, ensure_ascii=False))


@schedule_app.command("register")
def schedule_register(yes: bool = typer.Option(False, "--yes")) -> None:
    """在 Windows 上注册每分钟一次的任务计划。未确认时只打印命令。"""
    _prepare_console()
    from genius_coder.schedule import register_windows_task

    result = register_windows_task(confirmed=yes)
    console.print_json(json.dumps(result, ensure_ascii=False))
    if yes and not result.get("ok"):
        raise typer.Exit(code=1)


@review_app.command("run")
def review_run(
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    fail_on: str = typer.Option("", "--fail-on", help="达到该严重级别时返回非零，例如 high"),
    no_model: bool = typer.Option(False, "--no-model"),
) -> None:
    """审查已暂存的 diff，并运行已安装的 ruff、eslint、semgrep。"""
    _prepare_console()
    from genius_coder.providers.registry import build_provider
    from genius_coder.review import blocking, review, review_prompt

    model = None
    if not no_model:
        def model(diff: str) -> str:
            provider = build_provider(load_config())
            response = provider.complete([{"role": "user", "content": review_prompt(diff)}], [])
            return response.text

    report = review(_workspace_or_cwd(workspace), model=model)
    console.print_json(json.dumps(report, ensure_ascii=False))
    if fail_on and blocking(report["findings"], fail_on):
        raise typer.Exit(code=1)


@review_app.command("hook")
def review_hook(
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """安装 git pre-commit 钩子。未确认时只显示脚本。"""
    _prepare_console()
    from genius_coder.review import install_hook

    result = install_hook(_workspace_or_cwd(workspace), confirmed=yes)
    console.print_json(json.dumps(result, ensure_ascii=False))
    if not result.get("ok"):
        raise typer.Exit(code=1)


def apply_cli_help() -> None:
    """Point Typer help at the active language. Called before each invocation."""
    try:
        lang = load_config().language
    except Exception:
        lang = "zh-CN"
    app.info.help = t("cli.app", lang)
    groups = {
        config_app: "cli.config",
        memory_app: "cli.memory",
        server_app: "cli.server",
        toolchain_app: "cli.toolchain",
        audit_app: "cli.audit",
        task_app: "cli.task",
        local_app: "cli.local",
    }
    for group, key in groups.items():
        group.info.help = t(key, lang)
    commands = {
        about: "cli.about",
        version_command: "cli.version",
        init: "cli.init",
        providers: "cli.providers",
        doctor: "cli.doctor",
        run_command: "cli.run",
        chat: "cli.chat",
        gui: "cli.gui",
        web: "cli.web",
        update_check: "cli.update",
        config_show: "cli.config.show",
        config_use: "cli.config.use",
        config_set: "cli.config.set",
        config_set_key: "cli.config.set_key",
        memory_list: "cli.memory.list",
        memory_add: "cli.memory.add",
        memory_search: "cli.memory.search",
        memory_update: "cli.memory.update",
        memory_delete: "cli.memory.delete",
        memory_sync: "cli.memory.sync",
        memory_path: "cli.memory.path",
        memory_maintain: "cli.memory.maintain",
        server_list: "cli.server.list",
        server_add: "cli.server.add",
        server_remove: "cli.server.remove",
        server_password: "cli.server.password",
        server_secret: "cli.server.secret",
        server_trust: "cli.server.trust",
        server_recipes: "cli.server.recipes",
        server_watch: "cli.server.watch",
        toolchain_scan: "cli.toolchain.scan",
        toolchain_install: "cli.toolchain.install",
        audit_show: "cli.audit.show",
        task_list: "cli.task.list",
        task_resume: "cli.task.resume",
        local_status: "cli.local.status",
        local_setup_cmd: "cli.local.setup",
    }
    options = {
        (main, "version"): "cli.version.flag",
        (run_command, "prompt"): "cli.run.prompt",
        (run_command, "workspace"): "cli.run.workspace",
        (run_command, "mode"): "cli.run.mode",
        (run_command, "continue_session"): "cli.run.continue",
        (chat, "workspace"): "cli.run.workspace",
        (chat, "mode"): "cli.run.mode",
        (web, "host"): "cli.web.host",
        (web, "port"): "cli.web.port",
        (web, "open_browser"): "cli.web.open",
        (config_use, "preset"): "cli.config.use.preset",
        (config_set_key, "preset"): "cli.config.set_key.preset",
        (memory_list, "project"): "cli.memory.project",
        (server_add, "auth"): "cli.server.auth",
        (toolchain_install, "yes"): "cli.toolchain.yes",
        (local_setup_cmd, "yes"): "cli.local.yes",
        (local_setup_cmd, "reasoning"): "cli.local.reasoning",
        (local_setup_cmd, "security"): "cli.local.security",
        (task_resume, "workspace"): "cli.run.workspace",
    }
    for typer_app in (app, config_app, memory_app, server_app, toolchain_app, audit_app, task_app, local_app):
        for command in typer_app.registered_commands:
            key = commands.get(command.callback)
            if key:
                command.help = t(key, lang)
    import inspect

    from typer.models import ArgumentInfo, OptionInfo

    for (fn, param), key in options.items():
        default = inspect.signature(fn).parameters[param].default
        if isinstance(default, (ArgumentInfo, OptionInfo)):
            default.help = t(key, lang)


def _localized_get_command(typer_instance):
    if typer_instance is app:
        apply_cli_help()
    return _typer_get_command(typer_instance)


import typer.main as _typer_main
import typer.testing as _typer_testing

_typer_get_command = _typer_main.get_command
_typer_testing._get_command = _localized_get_command
_original_app_call = app.__call__


def _call_with_language(*args, **kwargs):
    apply_cli_help()
    return _original_app_call(*args, **kwargs)


app.__call__ = _call_with_language
