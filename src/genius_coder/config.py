"""Application configuration. Secrets never live in this file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from genius_coder.catalogs import PRESETS
from genius_coder.paths import config_path, ensure_home

Kind = Literal["openai", "anthropic", "gemini"]
SafetyMode = Literal["confirm", "auto"]
FileScope = Literal["workspace", "machine"]
AuthKind = Literal["key", "password"]
Installer = Literal["auto", "winget", "scoop", "choco"]


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    preset: str = "deepseek"
    kind: Kind = "openai"
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key_env: str = "DEEPSEEK_API_KEY"
    api_key_optional: bool = False
    max_tokens: int = 4096
    temperature: float = 0.2


class SafetyConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: SafetyMode = "confirm"
    file_scope: FileScope = "workspace"
    hard_deny_requires_confirm: bool = True
    command_timeout_sec: int = 120
    ssh_strict_host_key: bool = True


class MemorySettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    embedding_base_url: str | None = None
    embedding_model: str | None = None
    embedding_api_key_env: str | None = None
    dedupe_threshold: float = 0.72
    stale_days: int = 180


class SandboxConfig(BaseModel):
    """auto prefers Windows Sandbox on Windows, otherwise Docker."""

    model_config = ConfigDict(extra="ignore")

    backend: Literal["auto", "none", "docker", "windows-sandbox"] = "auto"
    image: str = "genius-coder-re:0.4.0"
    memory_mb: int = 4096
    re_default: bool = True
    allow_host_fallback: bool = False


class PlanningConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    require_approval: bool = True


class ModelRole(BaseModel):
    model_config = ConfigDict(extra="ignore")

    preset: str = ""
    model: str = ""


class PriceConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input_per_mtok: float = 0.0
    output_per_mtok: float = 0.0


class RoutingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    cheap: ModelRole = Field(default_factory=lambda: ModelRole(model="deepseek-chat"))
    strong: ModelRole = Field(default_factory=lambda: ModelRole(model="deepseek-reasoner"))
    planner: ModelRole = Field(default_factory=lambda: ModelRole(model="deepseek-reasoner"))
    cheap_price: PriceConfig = Field(default_factory=lambda: PriceConfig(input_per_mtok=0.14, output_per_mtok=0.28))
    strong_price: PriceConfig = Field(default_factory=lambda: PriceConfig(input_per_mtok=0.55, output_per_mtok=2.19))


class WatchConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    interval_minutes: int = 60
    disk_percent: int = 90
    memory_percent: int = 90
    cert_days: int = 14
    webhook_url: str = ""


class ChannelsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    telegram_allow: list[str] = Field(default_factory=list)
    qq_allow: list[str] = Field(default_factory=list)
    wecom_allow: list[str] = Field(default_factory=list)


class TeamConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    coder_model: str = ""
    tester_model: str = ""
    reviewer_model: str = ""


class MonitorConfig(BaseModel):
    """Periodic SSH samples. Auto-remediation stays off until the user enables it."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    interval_minutes: int = 5
    cpu_percent: int = 90
    memory_percent: int = 90
    disk_percent: int = 90
    load_limit: float = 8
    auto_remediate: bool = False


class LocalModelConfig(BaseModel):
    """Ollama models chosen for coding, reverse engineering, and security work."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    base_url: str = "http://127.0.0.1:11434/v1"
    coding_model: str = ""
    reverse_model: str = ""
    pentest_model: str = ""


class BudgetConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    monthly_limit: float = 0
    warn_ratio: float = 0.8
    hard_stop: bool = True


class UpdateConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    manifest_url: str = ""
    github_repo: str = "elements-ops/genius-coder"


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    host: str
    user: str = "root"
    port: int = 22
    auth: AuthKind = "key"
    key_path: str | None = None
    notes: str = ""
    tls_host: str = ""
    tls_port: int = 443


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    sandbox: "SandboxConfig" = Field(default_factory=lambda: SandboxConfig())
    planning: "PlanningConfig" = Field(default_factory=lambda: PlanningConfig())
    routing: "RoutingConfig" = Field(default_factory=lambda: RoutingConfig())
    watch: "WatchConfig" = Field(default_factory=lambda: WatchConfig())
    update: "UpdateConfig" = Field(default_factory=lambda: UpdateConfig())
    channels: "ChannelsConfig" = Field(default_factory=lambda: ChannelsConfig())
    team: "TeamConfig" = Field(default_factory=lambda: TeamConfig())
    budget: "BudgetConfig" = Field(default_factory=lambda: BudgetConfig())
    local: "LocalModelConfig" = Field(default_factory=lambda: LocalModelConfig())
    monitor: "MonitorConfig" = Field(default_factory=lambda: MonitorConfig())
    language: str = "zh-CN"
    theme: str = "dark"
    servers: list[ServerConfig] = Field(default_factory=list)
    toolchain_installer: Installer = "auto"
    toolchain_confirm: bool = True
    web_host: str = "127.0.0.1"
    web_port: int = 47621
    max_agent_steps: int = 24
    workspace: str | None = None


class ConfigError(Exception):
    pass


def load_config() -> AppConfig:
    path = config_path()
    if not path.exists():
        return AppConfig()
    raw = json.loads(path.read_text(encoding="utf-8"))
    _warn_if_secrets_embedded(raw)
    return AppConfig.model_validate(raw)


def save_config(config: AppConfig) -> Path:
    ensure_home()
    path = config_path()
    payload = config.model_dump()
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def apply_preset(config: AppConfig, name: str) -> AppConfig:
    preset = PRESETS.get(name)
    if preset is None:
        known = "、".join(PRESETS)
        from genius_coder.i18n import t

        raise ConfigError(t("err.unknown_preset", name=name, known=known))
    config.provider.preset = name
    config.provider.kind = preset["kind"]
    config.provider.base_url = preset["base_url"]
    config.provider.model = preset["model"]
    config.provider.api_key_env = preset["api_key_env"]
    config.provider.api_key_optional = preset["api_key_optional"]
    return config


def public_config(config: AppConfig) -> dict[str, Any]:
    """Config safe to show in the UI. There is no secret field to strip."""
    return config.model_dump()


_SECRET_KEYS = {"api_key", "apikey", "token", "password", "secret", "authorization"}


def _warn_if_secrets_embedded(raw: Any) -> None:
    found: list[str] = []

    def walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in _SECRET_KEYS and value:
                    found.append(f"{prefix}{key}")
                else:
                    walk(value, f"{prefix}{key}.")
        elif isinstance(node, list):
            for item in node:
                walk(item, prefix)

    walk(raw, "")
    if found:
        from genius_coder.i18n import t

        joined = "、".join(found)
        raise ConfigError(t("err.secret_in_config", fields=joined))


_FIELD_TYPES: dict[str, type] = {
    "provider.max_tokens": int,
    "provider.temperature": float,
    "provider.api_key_optional": bool,
    "safety.hard_deny_requires_confirm": bool,
    "safety.command_timeout_sec": int,
    "safety.ssh_strict_host_key": bool,
    "toolchain_confirm": bool,
    "web_port": int,
    "max_agent_steps": int,
    "memory.stale_days": int,
    "memory.dedupe_threshold": float,
    "sandbox.memory_mb": int,
    "sandbox.re_default": bool,
    "sandbox.allow_host_fallback": bool,
    "planning.enabled": bool,
    "planning.require_approval": bool,
    "routing.enabled": bool,
    "watch.enabled": bool,
    "watch.interval_minutes": int,
    "watch.disk_percent": int,
    "watch.memory_percent": int,
    "watch.cert_days": int,
    "team.enabled": bool,
    "budget.monthly_limit": float,
    "budget.warn_ratio": float,
    "budget.hard_stop": bool,
    "local.enabled": bool,
    "monitor.enabled": bool,
    "monitor.interval_minutes": int,
    "monitor.cpu_percent": int,
    "monitor.memory_percent": int,
    "monitor.disk_percent": int,
    "monitor.load_limit": float,
    "monitor.auto_remediate": bool,
}


def set_field(config: AppConfig, dotted: str, value: str) -> None:
    if dotted == "language":
        from genius_coder.i18n import coerce_language

        try:
            config.language = coerce_language(value)
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        return
    caster = _FIELD_TYPES.get(dotted)
    parsed: Any
    if caster is bool:
        parsed = value.strip().lower() in {"1", "true", "yes", "on", "是"}
    elif caster is int:
        parsed = int(value)
    elif caster is float:
        parsed = float(value)
    else:
        parsed = value
    parts = dotted.split(".")
    if len(parts) == 1:
        if not hasattr(config, parts[0]):
            from genius_coder.i18n import t

            raise ConfigError(t("err.unknown_field", field=dotted))
        setattr(config, parts[0], parsed)
        return
    if len(parts) == 2:
        owner = getattr(config, parts[0], None)
        if owner is None or not hasattr(owner, parts[1]):
            from genius_coder.i18n import t

            raise ConfigError(t("err.unknown_field", field=dotted))
        setattr(owner, parts[1], parsed)
        return
    from genius_coder.i18n import t

    raise ConfigError(t("err.unknown_field", field=dotted))


def find_server(config: AppConfig, name: str) -> ServerConfig | None:
    for server in config.servers:
        if server.name == name:
            return server
    return None


def upsert_server(config: AppConfig, server: ServerConfig) -> None:
    config.servers = [item for item in config.servers if item.name != server.name]
    config.servers.append(server)


def remove_server(config: AppConfig, name: str) -> bool:
    before = len(config.servers)
    config.servers = [item for item in config.servers if item.name != name]
    return len(config.servers) != before


def validate_server_name(name: str) -> None:
    if not name or any(ch.isspace() for ch in name) or "/" in name or "\\" in name:
        from genius_coder.i18n import t

        raise ConfigError(t("err.server_name"))
