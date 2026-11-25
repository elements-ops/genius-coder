"""Shared setup for the CLI and the local web console."""

from __future__ import annotations

from pathlib import Path

from genius_coder.config import AppConfig, ConfigError, load_config
from genius_coder.memory.embed import make_embedder
from genius_coder.memory.store import open_store
from genius_coder.paths import global_memory_dir, project_memory_dir
from genius_coder.tools.base import ToolContext


def resolve_workspace(config: AppConfig, workspace: str | None = None) -> Path:
    raw = workspace or config.workspace or "."
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    if not path.exists() or not path.is_dir():
        from genius_coder.i18n import t

        raise ConfigError(t("err.workspace", path=path))
    return path


def make_context(config: AppConfig, workspace: Path) -> ToolContext:
    global_store = open_store(global_memory_dir(), "global")
    project_store = open_store(project_memory_dir(workspace), "project")
    embedder = make_embedder(config.memory)
    global_store.embedder = embedder
    project_store.embedder = embedder
    return ToolContext(
        workspace=workspace,
        config=config,
        global_memory=global_store,
        project_memory=project_store,
    )


def load_runtime(workspace: str | None = None) -> tuple[AppConfig, ToolContext]:
    config = load_config()
    root = resolve_workspace(config, workspace)
    return config, make_context(config, root)
