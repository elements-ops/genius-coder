"""Tool context and registry."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from genius_coder.config import AppConfig
from genius_coder.memory.store import MemoryStore
from genius_coder.providers.base import ToolSpec


class ToolError(Exception):
    pass


@dataclass
class ToolContext:
    workspace: Path
    config: AppConfig
    global_memory: MemoryStore
    project_memory: MemoryStore
    # Test seams. Production leaves these empty and tools use real subprocess / SSH.
    runners: dict[str, Callable] | None = None


class Tool:
    name: str
    description: str
    parameters: dict[str, Any]

    def run(self, args: dict, ctx: ToolContext) -> dict:
        raise NotImplementedError

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.parameters)


class Registry:
    def __init__(self, tools: list[Tool] | None = None):
        self._tools: dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def specs(self) -> list[ToolSpec]:
        return [tool.spec() for tool in self._tools.values()]

    def call(self, name: str, args: dict, ctx: ToolContext) -> dict:
        tool = self._tools.get(name)
        if tool is None:
            return {"ok": False, "error": f"没有名为 {name} 的工具。"}
        try:
            result = tool.run(args or {}, ctx)
        except ToolError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — tool failures stay inside the loop
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if not isinstance(result, dict):
            return {"ok": True, "result": result}
        result.setdefault("ok", True)
        return result

    def names(self) -> list[str]:
        return list(self._tools)


def obj_schema(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
    }
