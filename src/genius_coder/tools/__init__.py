from genius_coder.tools.base import Registry, ToolContext
from genius_coder.tools.dev import dev_tools
from genius_coder.tools.files import filesystem_tools
from genius_coder.tools.browser_tool import BrowserTool
from genius_coder.tools.debug_tool import DebugTool
from genius_coder.tools.knowledge_tool import KnowledgeTool
from genius_coder.tools.plugin_tool import PluginTool
from genius_coder.tools.memory_tool import MemoryTool
from genius_coder.tools.remote import remote_tools
from genius_coder.tools.sandbox_tool import SandboxRun


def default_registry() -> Registry:
    return Registry([*filesystem_tools(), *dev_tools(), MemoryTool(), *remote_tools(), SandboxRun(), DebugTool(), KnowledgeTool(), BrowserTool(), PluginTool()])


__all__ = ["Registry", "ToolContext", "default_registry"]
