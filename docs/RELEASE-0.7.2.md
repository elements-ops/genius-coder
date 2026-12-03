# 天才程序员 0.7.2 说明

GeniusCoder · 版本 0.7.2 · 作者：山泽野修

天才程序员是跑在你自己电脑上的编程向 AI 代理。0.7.2 修正 Grok 流式请求在错误状态码下读不到响应体的问题，并把主界面改成对话式布局。原来的安全策略没有放宽：清空磁盘、格式化、关机仍然要单独确认，部署和回滚在你点确认之前不会执行。

## 这一版修复

- **流式错误。** 使用 `httpx` 的流式响应时，如果先碰到 401、404、429 等状态码，再去读 `.text`，会抛出 `ResponseNotRead`（界面上曾显示「任务中断：Attempted to access streaming response content, without having called `read()`.」）。现在每个流式调用在读取正文前都会先 `read()`，异步响应则 `aread()`。错误会写成中文，带上 HTTP 状态和供应商原文，例如密钥无效、模型不存在、请求被限流。
- **流式失败会改走普通请求。** 连接中断或流没有正常结束时，代理改用非流式补全。401、404、429 这类已经明确的 HTTP 错误不会被悄悄重试。
- **Grok。** 预设仍是 `https://api.x.ai/v1`，对话走 `/chat/completions`，`stream=true` 的 SSE，请求头 `Authorization: Bearer`。模型列表来自实时的 `/v1/models`，可以在输入框里换成供应商实际提供的模型。

## 这一版的界面

- 左侧是对话列表，可以新建、重命名、删除和搜索。对话保存在本机。
- 图标导航通往知识库、费用、服务器、插件、监控、计划和设置，其余功能收在「更多」里。
- 主区域是对话：你的消息靠右，助手回复靠左并带标志头像，支持 Markdown、带复制按钮的代码高亮、流式输出，以及可折叠的工具调用和步骤。
- 底部输入框多行输入。Enter 发送，Shift+Enter 换行，可以附加文件、选择模型、停止当前任务。
- 默认深色，可以切换浅色。默认简体中文，可以切换 English。
- 字体优先使用 Microsoft YaHei UI 和 Segoe UI，便于中文界面。窄屏时侧栏收成抽屉。

## 到 0.7.2 为止仍保留的行为

- 安全模式分确认和自动。硬拒绝的命令即使在自动模式下也要单独确认。
- 密钥进凭据存储，不进 `config.json`。审计日志会打码密钥。
- 插件安装仍要核对 sha256 和权限。监控剧本默认要确认。
- 一键部署、计划任务和代码审查的确认步骤与 0.7.0 相同。

## 系统要求

- 目标系统是 Windows 10 或 Windows 11。双击 `GeniusCoder.exe` 时不需要预先安装 Python。
- 从源码运行需要 Python 3.11 或以上。
- 部署、监控和备份需要库存里已有的 SSH 服务器，并先执行 `genius-coder server trust`。
- Grok 需要 xAI 的密钥。模型名以 `https://api.x.ai/v1/models` 返回的列表为准。

## 下载

正式下载地址由 GitHub Actions 的 Windows 工作流在标签 `v0.7.2` 上发布：

- 主程序：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.2/GeniusCoder.exe>
- 安装包：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.2/GeniusCoder-Setup.exe>
- 主程序校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.2/GeniusCoder.exe.sha256>
- 安装包校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.2/GeniusCoder-Setup.exe.sha256>
- 更新清单：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.2/manifest.json>

应用内更新默认查看 `elements-ops/genius-coder` 的最新 Release，并优先下载 `GeniusCoder.exe`。没有 64 位 sha256 时，程序拒绝下载。安装包不会被当成主程序。

## 更新记录

**0.7.2** 修正 Grok 与其他供应商的流式错误处理：错误状态先读完响应体，再用中文说明 HTTP 状态和供应商信息；流式传输失败时改用普通请求。Grok 使用 `https://api.x.ai/v1/chat/completions` 的 SSE 和实时模型列表。主界面改为可持久化的对话布局，支持深色/浅色和中英文。

山泽野修
