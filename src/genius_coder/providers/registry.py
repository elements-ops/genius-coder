"""Pick a provider from config and resolve the API key without logging it."""

from __future__ import annotations

import os

from genius_coder.catalogs import PRESETS
from genius_coder.config import AppConfig, ProviderConfig
from genius_coder.providers.anthropic import AnthropicProvider
from genius_coder.providers.base import ProviderError
from genius_coder.providers.gemini import GeminiProvider
from genius_coder.providers.openai_compat import OpenAICompatProvider
from genius_coder.secrets import load_secret, provider_account


def resolve_api_key(provider: ProviderConfig) -> str | None:
    if provider.api_key_env:
        value = os.environ.get(provider.api_key_env)
        if value:
            return value
    stored = load_secret(provider_account(provider.preset))
    if stored:
        return stored
    if provider.api_key_optional:
        return "local"
    return None


def missing_key_message(provider: ProviderConfig) -> str:
    label = PRESETS.get(provider.preset, {}).get("label", provider.preset)
    return (
        f"还没有「{label}」的密钥。请运行 genius-coder config set-key，"
        f"或设置环境变量 {provider.api_key_env}。"
        "密钥会放进系统凭据，不会写进配置文件。"
    )


def build_provider(config: AppConfig, transport=None):
    provider = config.provider
    api_key = resolve_api_key(provider)
    if not api_key:
        raise ProviderError(missing_key_message(provider))
    common = dict(
        base_url=provider.base_url,
        api_key=api_key,
        model=provider.model,
        temperature=provider.temperature,
        max_tokens=provider.max_tokens,
        transport=transport,
    )
    if provider.kind == "openai":
        return OpenAICompatProvider(**common)
    if provider.kind == "anthropic":
        return AnthropicProvider(**common)
    if provider.kind == "gemini":
        return GeminiProvider(**common)
    raise ProviderError(f"不支持的协议类型：{provider.kind}")
