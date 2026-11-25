# 天才程序员 0.6.0 说明

GeniusCoder · 版本 0.6.0 · 作者：山泽野修

天才程序员是跑在你自己电脑上的编程向 AI 代理。这一版在 0.5.0 的代码知识库、浏览器、费用预算、界面语言和本地模型之上，加上插件市场和服务器监控。界面默认简体中文，可以在标题栏或设置里切到 English。

## 这一版新增

- **插件。** 清单文件 `genius-plugin.json` 写明名称、版本、作者、权限、入口和 sha256。可以从 Git 地址安装，也可以从索引 JSON 按名字安装。安装前核对入口文件的摘要，并请你确认声明的权限。未确认的插件不会启用。启用后只读取插件目录里面的入口，不会加载目录外面的路径。`run_command` 仍走原来的安全策略。
- **服务器监控。** 对已保存的服务器按间隔采集 CPU、内存、磁盘、负载、开机时间和失败服务，在「监控」页看当前值和历史。超过阈值时，告警进入界面、桌面托盘，以及已配置允许名单的 Telegram、QQ 或企业微信。处理剧本可以重启服务、清理日志、删除 `/var/tmp` 里 7 天前的文件。默认每次都要确认。只有同时打开自动处理并且安全模式是自动时，普通危险剧本才会直接执行。清空磁盘、格式化、关机这类高危命令仍然要单独确认。
- 代码索引跳过 `.pytest_cache`、`.mypy_cache`、`.ruff_cache`、`.tox`、`.cache` 和覆盖率目录。

## 到 0.6.0 为止的功能

- 本机代理循环：读文件、改代码、跑命令、操作 Git 和 GitHub，直到做完或需要你确认。
- 模型供应商：OpenAI 兼容接口（OpenAI、DeepSeek、通义千问、Kimi、智谱、Grok、OpenRouter、Ollama、LM Studio）、Anthropic、Gemini。支持流式输出和停止任务。
- 本地模型一键配置：检测显卡显存、内存和磁盘，确认后安装 Ollama，并按显存拉取编码、逆向和可选的安全模型。
- 多模型路由和费用账本。每月预算可预警，也可在达到上限后停止新的模型调用。
- 代码知识库：按文件增量索引结构、符号、依赖、FastAPI 路由和 README 摘要。
- Playwright 浏览器：打开页面、阅读文档、填表、截图、记录网络响应。登录、提交和付款始终要确认。
- 技能模板：Vue + FastAPI，nginx + HTTPS。编码、测试、审查三个角色可以按顺序协作。
- 记忆：Markdown 笔记加 SQLite 索引，可搜索、去重、归档和撤销。
- SSH 服务器库存、部署配方，以及现在的采样历史和阈值告警。
- 逆向和调试工具只分析你有权分析的软件，必须 `authorized=true`。默认优先走 Windows 沙盒或 Docker。
- 安全模式分确认和自动。清空磁盘和关机即使在自动模式下也要单独确认。审计日志会打码密钥。
- 桌面窗口使用 Windows WebView2，带托盘。命令行和本地网页是同一套能力。
- 界面语言：简体中文为默认，可切换 English，选择记在配置里。

## 系统要求

- 目标系统是 Windows 10 或 Windows 11。双击 `GeniusCoder.exe` 时不需要预先安装 Python；窗口使用系统里的 Edge WebView2。
- 从源码运行需要 Python 3.11 或以上。开发机可以是 Linux 或 macOS，自动安装工具链的命令仍然面向 Windows 的 winget、scoop 或 choco。
- 本地模型需要 Ollama。Windows 上确认后可以用 `winget install --id Ollama.Ollama`，也可以安装 [官方包](https://ollama.com/download/OllamaSetup.exe)。显存不够时，较小的模型仍可能改由 CPU 运行，速度会慢。
- 服务器监控需要能 SSH 登录的 Linux 机器，以及库存里保存的主机、用户和密钥或密码。密码进凭据存储，不进配置文件。
- 浏览器工具需要额外安装：`pip install -e ".[browser]"`，然后 `python -m playwright install chromium`。
- 逆向沙箱的 Docker 镜像要在本机用 `scripts/build_re_sandbox.ps1` 构建，仓库不附带已经拉好的镜像。

## 下载

正式下载地址由 GitHub Actions 的 Windows 工作流在标签 `v0.6.0` 上发布：

- 主程序：<https://github.com/elements-ops/genius-coder/releases/download/v0.6.0/GeniusCoder.exe>
- 安装包：<https://github.com/elements-ops/genius-coder/releases/download/v0.6.0/GeniusCoder-Setup.exe>
- 主程序校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.6.0/GeniusCoder.exe.sha256>
- 更新清单：<https://github.com/elements-ops/genius-coder/releases/download/v0.6.0/manifest.json>

应用内更新默认查看 `elements-ops/genius-coder` 的最新 Release，并优先下载 `GeniusCoder.exe`。没有 64 位 sha256 时，程序拒绝下载。安装包不会被当成主程序。工作流文件是 `.github/workflows/windows-release.yml`，跑在 `windows-latest` 上。若这次运行还没成功，上面的地址会暂时打不开，等该次 Actions 完成后再下载。源码包不包含编好的 exe。

## 安装

安装包：

1. 下载 `GeniusCoder-Setup.exe`。
2. 运行安装程序，按提示放到开始菜单。
3. 从开始菜单打开「天才程序员」。

绿色运行：

1. 下载 `GeniusCoder.exe` 和旁边的 `.sha256` 文件。
2. 在 PowerShell 里核对：`Get-FileHash .\GeniusCoder.exe -Algorithm SHA256`，与校验文件里的摘要比较。
3. 双击 `GeniusCoder.exe`。

从源码：

```powershell
python -m pip install -e ".[dev,desktop]"
genius-coder
```

数据目录默认是 `%USERPROFILE%\.genius-coder`。测试或换目录时可以设置环境变量 `GENIUS_CODER_HOME`。

## 快速开始

1. 打开窗口或运行 `genius-coder web`。网页默认只监听 `127.0.0.1:47621`。
2. 在「设置」里选择供应商，把 API 密钥写入凭据存储。密钥不会进 `config.json`。
3. 在「对话」里用简体中文写下要做的事，例如：给当前仓库补上测试并跑一遍。
4. 危险操作会停下来等你点允许或拒绝。标题栏可以在中文和 English 之间切换。

命令行：

```powershell
genius-coder config use deepseek
genius-coder config set-key
genius-coder run "给 README 补一段运行示例"
genius-coder doctor
```

## 配置

配置文件在 `%USERPROFILE%\.genius-coder\config.json`。也可以用 `genius-coder config set 键 值`。

**模型。** `config use` 切换预设。推理模型如果只接受特殊参数，需要换预设或改请求。费用按每百万 token 的价格估算；接口返回 usage 时用真实 token 数。

**本地 Ollama。** 打开「本地模型」。程序先读 `nvidia-smi`，没有再试 WMI 和 dxdiag，同时看内存和剩余磁盘。勾选确认后才会安装和下载。显存不超过 8 GB 用 `qwen2.5-coder:7b`，12 GB 到 24 GB 以下用 `14b`，24 GB 及以上用 `32b`。逆向模型是 `deepseek-coder-v2:16b`，可选 `deepseek-r1`。WhiteRabbitNeo 可选，从 Hugging Face 下载 Q4_K_M GGUF，再 `ollama create`。完成后接口是 `http://127.0.0.1:11434/v1`。编码、逆向、渗透任务分别走对应模型，可在设置里改名字。换模型不会自动把 `authorized` 设为 true。

```powershell
genius-coder local status
genius-coder local setup --yes
```

**服务器。** 在「服务器」页添加主机、用户、端口和登录方式。密码用「保存密码」写入凭据存储。命令行是 `genius-coder server add`。

**插件。** 在「插件」页填写 Git 地址，或填写索引 URL 和插件名。确认权限后才会启用。停用、更新、卸载都在同一页。更新会再次核对 sha256；权限若变化，需要重新确认。

**监控。** 「监控」页点「立即采集」看最新样本。阈值默认 CPU、内存、磁盘 90%，负载 8。告警渠道沿用已配置的 Telegram、QQ、企业微信允许名单和 webhook。自动处理：

```powershell
genius-coder config set monitor.auto_remediate true
genius-coder config set safety.mode auto
```

只打开其中一项时，剧本仍然要确认。

**预算。** 「费用」页设置每月上限（美元）、预警比例，以及达到上限后是否停止新的模型调用。填 0 表示不限制。

```powershell
genius-coder config set budget.monthly_limit 20
genius-coder config set budget.warn_ratio 0.8
genius-coder config set budget.hard_stop true
```

**语言。** 默认 `zh-CN`。标题栏的 English / 中文按钮或设置里的「界面语言」会立刻生效，并写入配置。命令行帮助在下一次启动时使用同一选择。

```powershell
genius-coder config set language en-US
```

## 常见问题

**窗口打不开。** 安装桌面组件：`pip install -e ".[desktop]"`。Windows 10 还需要 Microsoft Edge WebView2 运行时。没有这些组件时，程序会改用浏览器打开同一套界面。

**模型没有回复。** 运行 `genius-coder doctor`。看密钥是否写在凭据存储或对应的环境变量里，而不是写进配置文件。配置里如果出现疑似密钥的字段，程序会拒绝加载。

**达到预算后不再调用模型。** 这是硬停止。把每月上限调高，或设为 0。预警只提示，不停止。

**本地模型下载失败或磁盘不够。** 页面会列出大约体积。先腾出磁盘，再重新确认下载。没有独立显卡时会推荐 7B，速度取决于 CPU。

**插件安装被拒绝。** 入口文件的 sha256 必须和清单一致。入口不能是绝对路径，也不能包含 `..`。权限必须落在允许的五种之内。

**监控没有数据。** 先在「服务器」里保存一台机器，并完成 `genius-coder server trust`。采集走 SSH。失败原因会出现在该次采样的告警里。

**剧本没有执行。** 默认要在确认框里允许。高危命令即使打开了自动处理也不会跳过确认。

**浏览器工具报未安装 Playwright。** 先 `pip install -e ".[browser]"`，再 `python -m playwright install chromium`。登录和付款永远要确认。

**更新检查拒绝下载。** Release 里必须有 `GeniusCoder.exe` 和 64 位 sha256。只有安装包时，程序不会把它当成主程序。

**索引里出现了缓存目录。** 0.6.0 会跳过 `.pytest_cache` 等缓存目录。旧索引可以在「知识库」里点全量重建。

## 更新记录

**0.6.0** 插件市场：清单、Git 或索引安装、权限确认、sha256、启用和停用、沙箱式读取。服务器监控：SSH 采样、历史、阈值告警、托盘和聊天渠道、需确认的处理剧本。代码索引忽略常见缓存目录。

**0.5.0** 代码知识库、Playwright 浏览器、用量和每月预算、简体中文与 English 切换、按显存一键配置 Ollama。应用内更新默认仓库改为 `elements-ops/genius-coder`。

**0.4.0** 逆向沙箱镜像说明、流式输出和取消、Telegram / QQ / 企业微信、技能模板、cdb 与 x64dbg 调试脚本、编码-测试-审查协作。GitHub Actions 的 Windows 打包工作流。

**0.3.0** Windows 沙盒或 Docker 作为逆向默认环境、任务计划和检查点、便宜模型与强模型路由、服务器巡检、带校验和的更新检查、记忆去重和撤销。

**0.2.0** WebView2 桌面窗口、托盘、安装脚本和 Windows 打包脚本，界面配色按标志的海军蓝与青紫。

**0.1.0** 第一个可用版本：中文命令行和本地网页、文件和命令工具、多家模型、SSH、Markdown 记忆、确认或自动的安全策略、审计。

## 许可

MIT License。

山泽野修
