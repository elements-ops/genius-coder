"""Optional OpenAI-compatible embedding client. Search still works without it."""

from __future__ import annotations

import os
from collections.abc import Callable

import httpx

from genius_coder.config import MemorySettings


def make_embedder(settings: MemorySettings, transport: httpx.BaseTransport | None = None) -> Callable[[str], list[float]] | None:
    if not settings.embedding_base_url or not settings.embedding_model:
        return None
    api_key = os.environ.get(settings.embedding_api_key_env) if settings.embedding_api_key_env else None
    url = settings.embedding_base_url.rstrip("/") + "/embeddings"
    model = settings.embedding_model

    def embed(text: str) -> list[float]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        with httpx.Client(timeout=30, transport=transport) as client:
            response = client.post(url, headers=headers, json={"model": model, "input": text[:8000]})
            response.raise_for_status()
            data = response.json()
        return list(data["data"][0]["embedding"])

    return embed
