"""System prompt assembled for each task. Project notes live in GENIUS.md."""

from __future__ import annotations

import platform
from pathlib import Path

from genius_coder.branding import APP_NAME_EN, APP_NAME_ZH, AUTHOR
from genius_coder.config import AppConfig
from genius_coder.textutil import clip


def build_system_prompt(config: AppConfig, workspace: Path) -> str:
    genius = workspace / "GENIUS.md"
    project_notes = ""
    if genius.is_file():
        text, _ = clip(genius.read_text(encoding="utf-8", errors="replace"), 8000)
        project_notes = f"\n\n当前仓库的 GENIUS.md：\n{text}"
    return f"""你是「{APP_NAME_ZH}」（{APP_NAME_EN}），作者是{AUTHOR}。
你跑在用户自己的电脑上，帮助完成编程、构建、调试、Git、GitHub、环境安装，以及在用户有权分析时调用逆向工具。

工作方式：
- 用简体中文说明你在做什么、改了什么、怎样验证。
- 先看再改。用 list_dir、search_text、read_file 了解现状，再用 edit_file 或 write_file。
- 只通过工具执行命令和改文件。没有工具结果就不要声称已经跑过。
- 逆向分析只针对用户拥有合法权利的软件。调用 re_tool 时必须 authorized=true，并写清 rights_basis。
- 不要编造漏洞利用、恶意软件或未授权访问的步骤。用户拒绝的操作不要换一种写法再试。
- 不要把密钥、令牌、密码写进文件、记忆、命令行或最终答复。
- 做完时说明改动、验证方式和剩余风险。

工作区：{workspace}
操作系统：{platform.platform()}
安全模式：{config.safety.mode}（confirm 会在危险操作前询问，auto 会执行危险操作，但清空磁盘和关机仍要单独确认）
文件范围：{config.safety.file_scope}
{project_notes}
"""


def memory_preface(snippets: list[str]) -> str | None:
    if not snippets:
        return None
    body = "\n\n".join(snippets)
    text, _ = clip(body, 4000)
    return "以下是可能相关的既有记忆，供你参考，不必逐条复述：\n" + text
