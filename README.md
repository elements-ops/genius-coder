# 天才程序员

![天才程序员](assets/logo-full.png)

GeniusCoder · 作者：山泽野修

天才程序员是跑在你自己电脑上的编程向 AI 代理。你用简体中文写下要做的事，它会读文件、改代码、跑命令、操作 Git / GitHub，在 Windows 上补齐缺失的工具链，也可以通过 SSH 照看远程服务器。模型供应商可以换。记忆、密钥和审计都留在本机。

它和 OpenClaw 的相同之处，只在于「代理跑在用户自己的机器上，模型可以替换」。实现是另一套：没有聊天频道网关，没有技能市场，重点放在本机开发、确认危险命令，以及你有权分析的软件。

0.7.0 在此之上增加了一键部署、计划任务和代码审查。部署先给出 dry-run，确认后才通过 SSH 上传，并可以回滚到上一版。计划任务在应用或托盘运行时按 cron 执行，也可以另行注册到 Windows 任务计划程序。审查读取已暂存的 diff，并结合本机已安装的 ruff、eslint、semgrep。界面默认仍是简体中文，标题栏可以切到 English。说明见 [docs/RELEASE-0.7.0.md](docs/RELEASE-0.7.0.md)。

## 为什么用 Python

- Windows 10/11 上可以用 winget 装官方 Python，安装脚本在缺少运行时时会自己去装。
- 标准库自带 SQLite，记忆不必再开一个数据库。
- SSH（paramiko）、各家模型的 HTTP 接口（httpx）、Windows 凭据管理器（keyring）和进程信息（psutil）都有现成、可替换的库。
- 代理循环用同步代码就能读完：一次模型回复，零次或多次工具调用，写入审计，直到模型不再要工具。
- 开发机即使是 Linux 或 macOS，核心命令也会落到 bash，方便写测试。面向用户的自动安装仍然是 Windows 上的 winget / scoop / choco。

## 环境

- 双击 `GeniusCoder.exe` 时不需要预先安装 Python。自己打包或从源码运行时需要 Windows 10/11 和 Python 3.11 及以上；没有 Python 时，安装脚本和打包脚本都会尝试用 winget 安装 Python 3.12。
- 开发时：Python 3.11+，任意系统。本仓库的测试在 Python 3.12 上运行。

## 桌面窗口

界面用 pywebview 放进系统窗口，而不是再写一套 Qt 控件。Windows 10/11 上它使用系统的 Edge WebView2，所以窗口、任务栏和托盘都是本机的；对话、记忆、服务器、工具链、设置、审计和关于仍是同一套中文界面。设置里的密钥写入 Windows 凭据管理器。配色按标志来：海军蓝底，青到紫的高光。

已经用安装脚本装过时：

```powershell
genius-coder gui
```

关闭窗口会缩到托盘。托盘菜单有「显示窗口」和「退出」。

Windows 10 如果窗口是白的或打不开，安装 [Microsoft Edge WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。Windows 11 通常已经带了。

## 在 Windows 上安装

### 双击运行的程序

仓库里没有附带已经编译好的 exe，也没有可以下载的构建产物。需要在一台 Windows 10/11 上自己打包：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\build_windows.ps1
```

这一条命令会准备 Python（没有的话用 winget 安装）、安装桌面依赖、用 PyInstaller 打出 `dist\GeniusCoder.exe`。双击它即可，不需要事先安装 Python。窗口标题是「天才程序员 · GeniusCoder」，图标是标志里的圆角方标（不含下面的「天才程序员」字样）。

如果这台机器装了 [Inno Setup 6](https://jrsoftware.org/isinfo.php)，同一条命令还会生成 `dist\GeniusCoder-Setup.exe`。安装包的发布者是山泽野修，会创建开始菜单和桌面快捷方式「天才程序员」。没有 Inno Setup 时，直接双击 `GeniusCoder.exe` 即可。

### 从源码安装（适合要改代码的人）

在仓库目录打开 PowerShell：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\install.ps1
```

脚本会：

1. 找到 Python 3.11+，没有就用 winget 安装 Python 3.12。
2. 在 `%LOCALAPPDATA%\GeniusCoder\venv` 创建虚拟环境并安装本程序。
3. 把 `%LOCALAPPDATA%\GeniusCoder\bin` 加进当前用户的 PATH。
4. 运行 `genius-coder init`，写出配置目录 `%USERPROFILE%\.genius-coder\`。

重新打开一个终端，确认：

```powershell
genius-coder version
```

应看到「天才程序员」「GeniusCoder」和作者「山泽野修」。

已经自己管着 Python 时，也可以：

```powershell
py -3.12 -m pip install -e .
genius-coder init
```

可选的开发安装也可以：

```powershell
py -3.12 -m pip install -e ".[desktop]"
genius-coder gui
```

## 配置模型

支持这些预设。OpenAI、DeepSeek、通义千问、Kimi、智谱、xAI Grok、OpenRouter、Ollama、LM Studio 走各自的 OpenAI 兼容接口；Claude 走 Anthropic Messages API；Gemini 走 generateContent。

| 命令里的名字 | 供应商 | 默认环境变量 |
| --- | --- | --- |
| `openai` | OpenAI | `OPENAI_API_KEY` |
| `deepseek` | DeepSeek | `DEEPSEEK_API_KEY` |
| `qwen` | 通义千问 | `DASHSCOPE_API_KEY` |
| `moonshot` | Kimi / Moonshot | `MOONSHOT_API_KEY` |
| `zhipu` | 智谱 GLM | `ZHIPU_API_KEY` |
| `grok` | xAI Grok | `XAI_API_KEY` |
| `openrouter` | OpenRouter | `OPENROUTER_API_KEY` |
| `ollama` | 本机 Ollama | 可不填密钥 |
| `lmstudio` | 本机 LM Studio | 可不填密钥 |
| `anthropic` | Claude | `ANTHROPIC_API_KEY` |
| `gemini` | Gemini | `GEMINI_API_KEY` |

切换并保存密钥（输入时不会显示）：

```powershell
genius-coder providers
genius-coder config use deepseek
genius-coder config set-key
genius-coder config set provider.model deepseek-chat
genius-coder config show
```

密钥的查找顺序是：对应环境变量，然后是 Windows 凭据管理器里的 `GeniusCoder / provider:<名字>`。在没有凭据管理器的系统上，会退回到 `%USERPROFILE%\.genius-coder\secrets.json`，并把文件权限收成仅本人可读写。配置文件 `config.json` 不存放密钥；如果里面出现 `api_key` 这类字段，程序会拒绝加载。

Ollama 先在本机执行 `ollama serve`，并拉取一个支持工具调用的模型。LM Studio 要打开本地服务器，默认地址是 `http://127.0.0.1:1234/v1`。模型名和地址都可以改：

```powershell
genius-coder config set provider.model qwen2.5-coder:7b
genius-coder config set provider.base_url http://127.0.0.1:11434/v1
```

也可以只设环境变量、不写凭据，例如 `$env:DEEPSEEK_API_KEY = "..."`。

网页控制台的「设置」页做同样的事：选供应商、改模型和地址、保存密钥。

## 让它干活

在仓库目录里：

```powershell
genius-coder run "读一下这个目录。如果没有 hello.py，就写一个打印你好的脚本，然后运行它，告诉我输出。"
```

连续对话：

```powershell
genius-coder chat
```

空行结束。`--continue` 会接上一次会话（密钥已从记录里去掉）。

```powershell
genius-coder run --continue "刚才的脚本再补上命令行参数"
```

指定工作区和本次安全模式：

```powershell
genius-coder run -w D:\code\demo --mode confirm "跑测试，失败的话修到通过为止"
```

工作区里如果有 `GENIUS.md`，每次任务都会把它放进系统提示。可以写测试命令、分支名、不要动哪些目录。示例见 `examples/GENIUS.md`。

本地网页控制台（默认只监听本机，端口 47621）：

```powershell
genius-coder web --open
```

浏览器标题是「天才程序员 · GeniusCoder」。在「对话」里输入任务；危险操作会停下来等你点允许或拒绝。知识库、费用、记忆、服务器、工具链、本地模型、技能、协作、设置、维护、审计和关于都在左侧。右上角可以在简体中文和 English 之间切换，选择写在配置里，不用重启。

## 代码知识库

对当前仓库做一次索引后，代理在大项目里会先检索相关符号，而不是把整个目录塞进提示词。索引写在 `<仓库>\.genius-coder\knowledge.sqlite`，按文件修改时间和大小增量刷新。它记录：

- 目录结构
- Python / JavaScript / TypeScript 的函数和类
- import 依赖
- FastAPI 路由和紧挨着的文档字符串
- README 的第一段摘要

网页左侧「知识库」可以搜索、增量刷新或全量重建。也可以让代理调用 `knowledge` 工具，`action` 为 `search`、`overview` 或 `rebuild`。这是正则扫描，不是语言服务器，动态生成的符号不会出现。

## 浏览器

`browser` 工具用 Playwright 打开 Chromium 或本机 Edge（`msedge`），可以无头，也可以看得见窗口。它能打开页面、读正文、填写输入框、截图，并记下网络响应。第一次使用先执行：

```powershell
pip install -e ".[browser]"
python -m playwright install chromium
```

代理也可以调用 `action=install`。登录、提交表单、购买和支付即使在自动模式下也会先问你。本仓库的测试注入假浏览器，不会下载 Chromium。

## 本地模型

「本地模型」页先看显卡、显存、内存和剩余磁盘。显存优先读 `nvidia-smi`，没有再试 WMI 和 dxdiag。确认之后，Windows 上用 `winget install --id Ollama.Ollama` 安装；也可以改用 [官方安装包](https://ollama.com/download/OllamaSetup.exe)。然后按显存拉取：

- 编码：显存不超过 8 GB 用 `qwen2.5-coder:7b`，12–16 GB 用 `14b`，24 GB 及以上用 `32b`。中间档位取放得下的较小模型。
- 逆向：`deepseek-coder-v2:16b`。可选再拉 `deepseek-r1:14b` 或 `32b`。
- 安全：可选从 Hugging Face 下载 WhiteRabbitNeo 的 Q4_K_M GGUF，写 Modelfile，再 `ollama create`。

页面会显示每个模型的大约体积和下载进度。完成后接口设为 `http://127.0.0.1:11434/v1`（Ollama 服务在 11434）。编码、逆向、渗透任务分别走对应模型，可在设置里改。换模型不会自动打开 `authorized=true`，逆向和调试工具仍然要你确认有权分析。

```powershell
genius-coder local status
genius-coder local setup --yes
```

## 插件

插件清单是 `genius-plugin.json`，字段为 `name`、`version`、`author`、`permissions`、`entry`、`sha256`。`sha256` 是入口文件的摘要。可以从 Git 地址安装，也可以从一份索引 JSON 里按名字安装。安装时先核对摘要，再请你确认声明的权限；没确认就不会启用。启用后只读取插件目录里的入口文件，不会把插件目录外面的路径加载进来。`run_command` 仍走原来的安全策略：危险命令要确认，清空磁盘和关机即使在自动模式下也要单独确认。权限只能是 `read`、`write_files`、`run_command`、`network`、`ssh`。

## 服务器监控

「监控」页对库存里的机器按间隔采集 CPU、内存、磁盘、负载、开机时间和失败服务，历史留在本机的 `monitor.sqlite`。超过阈值时，告警进界面、托盘，以及已经填了允许名单的 Telegram、QQ 或企业微信。处理剧本有重启服务、清理日志、清理 `/var/tmp` 里 7 天前的文件。默认每次都要确认。只有同时打开 `monitor.auto_remediate` 且安全模式是 `auto` 时，普通危险剧本才会直接执行。高危命令仍然要单独确认。

代码索引会跳过 `.pytest_cache`、`.mypy_cache`、`.ruff_cache`、`.tox` 和覆盖率目录。

## 用量与费用

「费用」页按天、模型、供应商和角色汇总本月 token 与估算金额。设置每月上限、预警比例，以及达到上限后是否停止新的模型调用。上限填 0 表示不限制。接口若返回 usage，就用真实 token；否则按文本长度估算。记录仍在 `costs.jsonl`。「维护」页只保留累计数字。

命令行也可以改预算：

```powershell
genius-coder config set budget.monthly_limit 20
genius-coder config set budget.warn_ratio 0.8
genius-coder config set budget.hard_stop true
```


## 它会调用的工具

- 文件：列目录、按行读、精确替换、整文件写入、文本搜索。默认只能碰工作区。
- 命令：Windows 上用 PowerShell，也可以指定 `cmd` 或 `bash`。其他系统默认 bash。
- Git：status、diff、log、add、commit、branch、show，以及需要确认的 checkout、push、reset、clean。强制推送只会变成 `--force-with-lease`。
- GitHub：优先用已登录的 `gh`。没有 `gh` 时，用 `GH_TOKEN` 或 `GITHUB_TOKEN` 调 REST API。
- 开发工具：只允许启动一份已知名单，例如 `python`、`npm`、`cargo`、`go`、`dotnet`、`code`、`gcc`、`gdb`。参数按数组传递，不经过 shell。
- 工具链：扫描是否已安装；在 Windows 上用 winget、scoop 或 choco 安装 Python、Node、Git、GitHub CLI、JDK、.NET、Rust、Go、VS Code、VS 生成工具、CMake、ripgrep。
- 逆向：检测并调用 radare2、rizin、Ghidra `analyzeHeadless`、`ilspycmd`、IDA `idat`。x64dbg 和 dnSpy 主要是图形界面，默认只报告路径，不会假装已经完成调试。每次分析都必须 `authorized=true`，并写明权利依据（自己的程序、雇主授权、开源许可等）。
- 进程：列出占用内存较高的进程。命令行里的密钥会打码。
- 记忆：增删改查，分全局和当前项目。
- 代码索引：搜索当前仓库的符号、依赖、接口和 README 摘要。
- 浏览器：用 Playwright 打开文档或待测页面。登录、提交和付款需要确认。
- SSH：在库存里的机器上执行命令、做只读巡检、上传单个文件，或运行 docker / nginx / systemd / PostgreSQL 配方。

## 记忆

全局记忆在 `%USERPROFILE%\.genius-coder\memory\notes\`。当前仓库的记忆在 `<仓库>\.genius-coder\memory\notes\`。每条都是带标题的 Markdown，旁边有 SQLite 索引。

```powershell
genius-coder memory add --title "构建约定" --body "这个仓库用 pytest。回复使用简体中文。" --tags "测试,约定"
genius-coder memory search 构建
genius-coder memory list
genius-coder memory update mem_xxx --body "测试命令是 pytest -q。"
genius-coder memory delete mem_xxx
genius-coder memory path
```

加上 `--project` 就改当前仓库的记忆，而不是全局的。你也可以直接用编辑器改 `notes/*.md`，然后：

```powershell
genius-coder memory sync
```

搜索时也会自动同步。中文按子串匹配。如果配置了 `memory.embedding_base_url`、`memory.embedding_model`，以及可选的 `memory.embedding_api_key_env`，新增和更新记忆时会调用 OpenAI 兼容的 `/embeddings`，搜索时用向量一起排序。接口失败就退回全文搜索。手工改过的 Markdown 要再执行一次 `memory update` 才会重算向量。不配置向量也能用。

代理在每次任务开始时会检索和这句话相关的记忆，放进上下文。不要把密钥写进记忆。

## 服务器

```powershell
genius-coder server add lab 10.0.0.8 --user ubuntu --auth key --key-path $env:USERPROFILE\.ssh\id_ed25519 --notes "实验机"
genius-coder server trust lab
genius-coder server list
genius-coder server recipes
```

密码登录不要把密码写进配置：

```powershell
genius-coder server add lab 10.0.0.8 --user ubuntu --auth password
genius-coder server password lab
```

PostgreSQL 配方的数据库密码单独保存，执行时从 SSH 的标准输入送进去，不出现在命令参数里：

```powershell
genius-coder server secret lab postgres_password
```

然后可以在对话里说：「在 lab 上跑 postgres_docker，容器名 pg，端口 5432」。配方还有：

- `docker`：在 Debian/Ubuntu 上安装软件源里的 docker.io
- `nginx_site`：写一个站点并重载。参数 `server_name`、`root`、`listen`
- `systemd_unit`：写一个服务并启动。参数 `name`、`exec`、`user`
- `postgres_docker`：用 Docker 启动 PostgreSQL。参数 `container`、`port`

第一次连接会检查主机密钥。`server trust` 把密钥记到 `%USERPROFILE%\.genius-coder\known_hosts`。之后密钥对不上就拒绝连接。

网页的「服务器」页可以添加机器和保存密码。

## 工具链

```powershell
genius-coder toolchain scan
genius-coder toolchain install python
genius-coder toolchain install node --manager winget
```

`install` 会先打印将要执行的 winget / scoop / choco 命令。自动模式的代理在安装前仍会按安全策略询问，除非你把安全模式设成 `auto`。安装器本身只在 Windows 上执行。

## 安全

默认是确认模式：危险命令（递归删除、`git push`、卸载软件、下载后直接执行、改 systemd、安装工具链、逆向分析、上传文件等）会停下来问你。网页里是「允许 / 拒绝」，终端里输入 `y` 或 `n`。

自动模式会执行这类危险命令，适合你已经信任的重复任务。清空磁盘、`Format-Volume`、`diskpart`、`shutdown /s`、`rm -rf /` 这一类即使在自动模式下也要单独确认。这个开关是 `safety.hard_deny_requires_confirm`，默认打开。

```powershell
genius-coder config set safety.mode confirm
genius-coder config set safety.file_scope workspace
```

`file_scope` 设为 `machine` 才允许改工作区以外的文件，工作区外的写入仍视为危险操作。程序拒绝直接改 `.git` 目录。

每次工具调用追加到 `%USERPROFILE%\.genius-coder\audit\audit.jsonl`。写入前会打码常见密钥、令牌、`password=`、Bearer 和私钥块。

```powershell
genius-coder audit show
```

这不是沙箱。匹配靠的是命令文本。被编码、拆开或写进无关文件里的命令，有可能绕过检测。自动模式只适合你愿意让它动手的目录。不要把网页端口暴露到公网；默认绑定 `127.0.0.1`。

逆向工具只分析你有合法权利的软件。代理被要求拒绝漏洞利用和未授权访问，这个要求不能替代你自己的判断。

## 环境自检

```powershell
genius-coder doctor
```

它检查 Python 版本、数据目录是否可写、SQLite、模型密钥是否已配置（只报告有或没有，不打印密钥）、凭据存在哪里，以及 git、gh、ssh 是否在 PATH 里。

## 配置文件

`genius-coder init` 之后，配置在 `%USERPROFILE%\.genius-coder\config.json`。完整字段见 `examples/config.example.json`。常用项：

- `provider`：供应商、协议、地址、模型、温度、`max_tokens`
- `safety.mode`：`confirm` 或 `auto`
- `safety.file_scope`：`workspace` 或 `machine`
- `safety.command_timeout_sec`：命令超时
- `servers`：SSH 库存，不含密码
- `toolchain_installer`：`auto`、`winget`、`scoop` 或 `choco`
- `web_host` / `web_port`：本地控制台，默认 `127.0.0.1:47621`
- `max_agent_steps`：一轮任务最多多少步，默认 24
- `memory.embedding_*`：可选的向量接口

开发时可以用环境变量 `GENIUS_CODER_HOME` 换一个数据目录，避免碰到自己的真实配置。

## 在开发机上运行

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
genius-coder version
genius-coder web --port 47621
```

## 打包成 exe

见上面的「双击运行的程序」。脚本是 `scripts/build_windows.ps1`，规格在 `packaging/genius-coder.spec`，安装包脚本是 `packaging/genius-coder.iss`。

这个环境没有 Windows 构建机，也没有 Wine，所以这里不能替你编出一个可运行的 exe。PyInstaller 不能从 Linux 交叉编译出 Windows 程序。WebView2 窗口也无法在这里打开验证。标志文件、图标尺寸和界面本身已经在本机检查过。

exe 不包含你的编译器、逆向工具或 SSH 客户端。那些仍然用你自己机器上的安装。

## 自动构建

Origin 没有可用的 Windows 构建机。Depot 和 EngFlow 只提供 Linux，当前也没有连上的自建 Windows worker，所以这份仓库现在不会自己编出 exe。

仓库镜像到 GitHub 之后，`.github/workflows/windows-release.yml` 会在 `windows-latest` 上运行测试，调用 `scripts/build_windows.ps1`，安装 Inno Setup，算出 sha256，并上传这些文件：

- `GeniusCoder.exe`
- `GeniusCoder-Setup.exe`
- 各自的 `.sha256`
- `manifest.json`（应用内更新读取的清单）

推送 `v*` 标签时，同一工作流会把这些文件放到 GitHub Release。下载地址形如 `https://github.com/elements-ops/genius-coder/releases/download/v0.5.0/GeniusCoder.exe`。应用内更新默认读取 `elements-ops/genius-coder` 的最新 Release；也可以在设置里改 `github_repo`，或把 `manifest_url` 指到该 Release 里的 `manifest.json`。没有 64 位 sha256 时，程序仍然拒绝下载。安装包不会被当成主程序。

在 GitHub 仓库的 Secrets 里可以放 `GENIUS_CODER_SIGN_PFX_BASE64` 和 `GENIUS_CODER_SIGN_PASSWORD`，或 `GENIUS_CODER_SIGN_THUMBPRINT`。没配证书时，产物是未签名的。

在这条工作流于 GitHub 上成功跑完并发布之前，没有可下载的 exe。

## 沙箱、计划、模型和巡检

- 逆向分析和 `sandbox_run` 默认不在宿主机上跑不受信任的样本。`sandbox.backend` 可以是 `auto`、`docker`、`windows-sandbox` 或 `none`。自动模式在 Windows 上优先用 Windows 沙盒（生成 `.wsb`，关闭网络），否则用 Docker（`--network none`，丢掉全部 capabilities）。两边都没有时，分析会被拒绝，除非把 `sandbox.allow_host_fallback` 设为 true。Docker 镜像默认是 `genius-coder-re:0.4.0`。用 `scripts/build_re_sandbox.ps1` 构建，体积大约 1.5–2.5 GB，里面有 radare2、能装上的 rizin、Ghidra headless、JDK、binwalk、yara，以及 Python 的 lief、capstone、pefile。运行时关闭网络。若 Ghidra 的下载地址失效，设置 `GHIDRA_URL` 后重试。
- 设置里打开「先写计划」后，代理会先给出步骤。`planning.require_approval` 为 true 时要你点允许才继续。每一步写入 `%USERPROFILE%\.genius-coder\tasks\`。`genius-coder task list` 和 `genius-coder task resume <id>` 从检查点接着做。
- 「多模型」打开后，简单步骤用便宜模型，难步骤或上一步失败时用强模型。费用按配置里的每百万 token 价格估算；接口如果返回 usage，就用真实 token 数。记录在 `costs.jsonl`。
- `genius-coder server watch` 立刻看一遍库存机器的磁盘、内存、失败的 systemd 单元和 TLS 到期天数。桌面版在 `watch.enabled` 为 true 时按间隔巡检，告警进托盘通知；填了 `watch.webhook_url` 还会 POST 出去。默认不自动巡检。
- `genius-coder update` 读取 `update.manifest_url` 或 GitHub release。清单里没有 64 位 sha256 就不会下载。
- 记忆整理在「维护」页。相似条目可以合并，过期条目可以删除。操作前会把笔记复制到 `memory/backups/`，可以撤销。

代码签名不是自动的。在 Windows 上向 DigiCert、Sectigo 或 SSL.com 买一张代码签名证书，装进当前用户的个人存储，然后：

```powershell
$env:GENIUS_CODER_SIGN_THUMBPRINT = "证书指纹"
.\scripts\build_windows.ps1
```

也可以用 `GENIUS_CODER_SIGN_PFX` 和 `GENIUS_CODER_SIGN_PASSWORD`。自签名证书只能在自己的机器上测试，Windows SmartScreen 不会因此信任这个 exe。

- 手机远程：Telegram、QQ（OneBot/NapCat 或官方事件里的文本）、企业微信应用消息可以下任务、看进度、回复「允许」或「拒绝」，并接收服务器告警。账号必须在允许列表里，令牌放在凭据存储。个人微信没有官方机器人接口，所以没有做个人微信收消息。
- 技能库：内置 Vue + FastAPI 模板，以及 nginx + certbot 部署说明。可以在「技能」页生成，也可以把 Markdown 存成自己的技能。
- 调试：`debug_tool` 能生成 cdb（WinDbg / Visual Studio 调试工具）命令和 x64dbg 脚本，设置断点、单步、读寄存器和内存。必须 `authorized=true`。本机没有调试器时只给出命令，不假装已经调试。
- 协作：编码、测试、审查按顺序处理同一件事。每个角色可以单独指定模型。在「协作」页看进度。
- 流式输出：OpenAI 兼容接口（含 Ollama）、Anthropic 和 Gemini 会逐段把文字送到终端、网页和桌面窗口。任务进行中可以点「停止」。
- 代码知识库、Playwright 浏览器和本月费用仪表盘见上面三节。费用达到上限且打开了硬停止时，新的模型调用不会发出。

## 还没做的事

这一版有终端、WebView2 桌面窗口、工具循环、多家模型、记忆、审计、SSH 配方，以及 Windows 上的打包脚本。下面这些还没有：

- 用 WinUI / WPF 重写控件。现在的桌面窗口是系统 WebView2。
- 在本环境里编出可下载的 exe。GitHub Actions 的 `windows-latest` 工作流会跑测试、Inno Setup、sha256 和 manifest；Origin 上没有 Windows runner，所以这里没有现成的安装包。
- Windows 作业对象或受限令牌那种真正的沙箱。安全策略是命令文本匹配。
- 语言服务器级别的全仓库语义索引。现在的知识库是按文件扫描的正则索引。
- 调试适配协议（DAP）客户端，不能在 IDE 里单步。
- 子代理并行、技能市场、常驻守护进程。
- 远程目录浏览和断点续传。现在的上传是单个文件的 SFTP。
- 幂等的配置管理。nginx / systemd / Docker 配方是明确的 shell，不是 Ansible。
- 推理模型专用参数（例如只接受 `max_completion_tokens` 的接口）。遇到这种模型，需要换预设或改请求。

更细的列表在 [ROADMAP.md](ROADMAP.md)。

## 许可

MIT License。版权所有 © 2026 山泽野修。
