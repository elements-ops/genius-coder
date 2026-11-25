"""Static catalogs: model presets, toolchain packages, dev/RE tools, SSH recipes."""

from __future__ import annotations

PRESETS: dict[str, dict] = {
    "openai": {
        "label": "OpenAI",
        "hint": "官方接口。编程可用 gpt-4o 或更新的模型名。",
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key_env": "OPENAI_API_KEY",
        "api_key_optional": False,
    },
    "deepseek": {
        "label": "DeepSeek",
        "hint": "OpenAI 兼容接口，适合写代码。",
        "kind": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key_env": "DEEPSEEK_API_KEY",
        "api_key_optional": False,
    },
    "qwen": {
        "label": "通义千问 Qwen",
        "hint": "阿里云 DashScope 的兼容模式。",
        "kind": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "api_key_env": "DASHSCOPE_API_KEY",
        "api_key_optional": False,
    },
    "moonshot": {
        "label": "月之暗面 Kimi",
        "hint": "Moonshot OpenAI 兼容接口。",
        "kind": "openai",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-auto",
        "api_key_env": "MOONSHOT_API_KEY",
        "api_key_optional": False,
    },
    "zhipu": {
        "label": "智谱 GLM",
        "hint": "BigModel 开放平台，路径已含 /v4。",
        "kind": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "api_key_env": "ZHIPU_API_KEY",
        "api_key_optional": False,
    },
    "grok": {
        "label": "xAI Grok",
        "hint": "xAI 的 OpenAI 兼容接口。",
        "kind": "openai",
        "base_url": "https://api.x.ai/v1",
        "model": "grok-4",
        "api_key_env": "XAI_API_KEY",
        "api_key_optional": False,
    },
    "openrouter": {
        "label": "OpenRouter",
        "hint": "一个密钥切换多家模型，模型名带供应商前缀。",
        "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat",
        "api_key_env": "OPENROUTER_API_KEY",
        "api_key_optional": False,
    },
    "ollama": {
        "label": "Ollama（本机）",
        "hint": "默认 http://127.0.0.1:11434 。需要模型支持工具调用。",
        "kind": "openai",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5-coder:7b",
        "api_key_env": "OLLAMA_API_KEY",
        "api_key_optional": True,
    },
    "lmstudio": {
        "label": "LM Studio（本机）",
        "hint": "默认 http://127.0.0.1:1234 。在 LM Studio 里开启本地服务器。",
        "kind": "openai",
        "base_url": "http://127.0.0.1:1234/v1",
        "model": "local-model",
        "api_key_env": "LMSTUDIO_API_KEY",
        "api_key_optional": True,
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "hint": "使用 Messages API，不是 OpenAI 兼容协议。",
        "kind": "anthropic",
        "base_url": "https://api.anthropic.com",
        "model": "claude-sonnet-4-5",
        "api_key_env": "ANTHROPIC_API_KEY",
        "api_key_optional": False,
    },
    "gemini": {
        "label": "Google Gemini",
        "hint": "使用 generateContent。可在设置里改模型名。",
        "kind": "gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "model": "gemini-2.5-flash",
        "api_key_env": "GEMINI_API_KEY",
        "api_key_optional": False,
    },
}

TOOLCHAIN: list[dict] = [
    {"id": "python", "label": "Python 3.12", "names": ["python", "python3", "py"], "winget": "Python.Python.3.12", "scoop": "python", "choco": "python"},
    {"id": "node", "label": "Node.js LTS", "names": ["node"], "winget": "OpenJS.NodeJS.LTS", "scoop": "nodejs-lts", "choco": "nodejs-lts"},
    {"id": "git", "label": "Git", "names": ["git"], "winget": "Git.Git", "scoop": "git", "choco": "git"},
    {"id": "gh", "label": "GitHub CLI", "names": ["gh"], "winget": "GitHub.cli", "scoop": "gh", "choco": "gh"},
    {"id": "jdk", "label": "OpenJDK 21", "names": ["java", "javac"], "winget": "Microsoft.OpenJDK.21", "scoop": "openjdk", "choco": "openjdk"},
    {"id": "dotnet", "label": ".NET SDK", "names": ["dotnet"], "winget": "Microsoft.DotNet.SDK.8", "scoop": "dotnet-sdk", "choco": "dotnet-sdk"},
    {"id": "rust", "label": "Rust（rustup）", "names": ["rustc", "cargo"], "winget": "Rustlang.Rustup", "scoop": "rustup", "choco": "rustup.install"},
    {"id": "go", "label": "Go", "names": ["go"], "winget": "GoLang.Go", "scoop": "go", "choco": "golang"},
    {"id": "vscode", "label": "Visual Studio Code", "names": ["code"], "winget": "Microsoft.VisualStudioCode", "scoop": "vscode", "choco": "vscode"},
    {"id": "vsbuildtools", "label": "VS 2022 生成工具", "names": ["msbuild"], "winget": "Microsoft.VisualStudio.2022.BuildTools", "scoop": None, "choco": "visualstudio2022buildtools"},
    {"id": "cmake", "label": "CMake", "names": ["cmake"], "winget": "Kitware.CMake", "scoop": "cmake", "choco": "cmake"},
    {"id": "ripgrep", "label": "ripgrep", "names": ["rg"], "winget": "BurntSushi.ripgrep.MSVC", "scoop": "ripgrep", "choco": "ripgrep"},
]

# argv0 candidates. The agent may only launch these, not an arbitrary executable.
DEV_TOOLS: dict[str, dict] = {
    "code": {"names": ["code", "code.cmd"], "label": "VS Code"},
    "python": {"names": ["python", "python3", "py"], "label": "Python"},
    "pip": {"names": ["pip", "pip3"], "label": "pip"},
    "node": {"names": ["node"], "label": "Node.js"},
    "npm": {"names": ["npm", "npm.cmd"], "label": "npm"},
    "pnpm": {"names": ["pnpm", "pnpm.cmd"], "label": "pnpm"},
    "yarn": {"names": ["yarn", "yarn.cmd"], "label": "yarn"},
    "cargo": {"names": ["cargo"], "label": "Cargo"},
    "rustc": {"names": ["rustc"], "label": "rustc"},
    "go": {"names": ["go"], "label": "Go"},
    "dotnet": {"names": ["dotnet"], "label": ".NET"},
    "msbuild": {"names": ["msbuild"], "label": "MSBuild"},
    "javac": {"names": ["javac"], "label": "javac"},
    "java": {"names": ["java"], "label": "java"},
    "gcc": {"names": ["gcc"], "label": "gcc"},
    "clang": {"names": ["clang"], "label": "clang"},
    "cl": {"names": ["cl"], "label": "MSVC cl"},
    "cmake": {"names": ["cmake"], "label": "CMake"},
    "gdb": {"names": ["gdb"], "label": "GDB"},
    "lldb": {"names": ["lldb"], "label": "LLDB"},
    "pytest": {"names": ["pytest"], "label": "pytest"},
    "git": {"names": ["git"], "label": "Git"},
    "gh": {"names": ["gh"], "label": "GitHub CLI"},
}

RE_TOOLS: dict[str, dict] = {
    "radare2": {"names": ["r2"], "label": "radare2", "headless": True},
    "rizin": {"names": ["rizin"], "label": "rizin", "headless": True},
    "ghidra": {"names": ["analyzeHeadless", "analyzeHeadless.bat"], "label": "Ghidra headless", "headless": True},
    "ilspy": {"names": ["ilspycmd"], "label": "ILSpy 命令行", "headless": True},
    "ida": {"names": ["idat64", "idat"], "label": "IDA 批处理", "headless": True},
    "x64dbg": {"names": ["x64dbg", "x96dbg"], "label": "x64dbg", "headless": False},
    "dnspy": {"names": ["dnspy", "dnSpy"], "label": "dnSpy", "headless": False},
}

MONITOR_SCRIPT = r"""set +e
echo '== hostname =='
hostname
echo '== uptime =='
uptime
echo '== disk =='
df -h
echo '== memory =='
free -h || head -n 8 /proc/meminfo
echo '== failed units =='
systemctl --failed --no-pager || true
echo '== docker =='
docker ps || true
echo '== listening =='
ss -lnt || netstat -lnt || true
"""

RECIPES: dict[str, dict] = {
    "docker": {
        "title": "安装 Docker（Debian/Ubuntu 软件源中的 docker.io）",
        "params": [],
        "secret": None,
        "script": """set -euo pipefail
if command -v docker >/dev/null 2>&1; then
  docker --version
  exit 0
fi
sudo apt-get update
sudo apt-get install -y docker.io
sudo systemctl enable --now docker
docker --version
""",
    },
    "nginx_site": {
        "title": "写入一个 nginx 站点并重载",
        "params": ["server_name", "root", "listen"],
        "secret": None,
        "script": """set -euo pipefail
SERVER_NAME=__SERVER_NAME__
ROOT_DIR=__ROOT__
LISTEN=__LISTEN__
sudo mkdir -p "$ROOT_DIR"
sudo tee "/etc/nginx/sites-available/$SERVER_NAME" >/dev/null <<EOF
server {
    listen $LISTEN;
    server_name $SERVER_NAME;
    root $ROOT_DIR;
    index index.html;
    location / {
        try_files \\$uri \\$uri/ =404;
    }
}
EOF
sudo ln -sfn "/etc/nginx/sites-available/$SERVER_NAME" "/etc/nginx/sites-enabled/$SERVER_NAME"
sudo nginx -t
sudo systemctl reload nginx
""",
    },
    "systemd_unit": {
        "title": "创建并启动一个 systemd 服务",
        "params": ["name", "exec", "user"],
        "secret": None,
        "script": """set -euo pipefail
UNIT_NAME=__NAME__
UNIT_EXEC=__EXEC__
UNIT_USER=__USER__
sudo tee "/etc/systemd/system/${UNIT_NAME}.service" >/dev/null <<EOF
[Unit]
Description=$UNIT_NAME
After=network.target

[Service]
Type=simple
User=$UNIT_USER
ExecStart=$UNIT_EXEC
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now "$UNIT_NAME"
sudo systemctl --no-pager --full status "$UNIT_NAME" || true
""",
    },
    "postgres_docker": {
        "title": "用 Docker 启动 PostgreSQL。密码从本机凭据读取，不进入命令行参数。",
        "params": ["container", "port"],
        "secret": "postgres_password",
        "script": """set -euo pipefail
if [ -z "${GENIUS_PG_PASSWORD:-}" ]; then
  echo "缺少数据库密码" >&2
  exit 2
fi
CONTAINER=__CONTAINER__
PORT=__PORT__
if docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "容器已存在: $CONTAINER" >&2
  docker ps -a --filter "name=^/${CONTAINER}$"
  exit 0
fi
docker run -d --name "$CONTAINER" --restart unless-stopped \\
  -e POSTGRES_PASSWORD="$GENIUS_PG_PASSWORD" \\
  -p "${PORT}:5432" postgres:16
docker ps --filter "name=^/${CONTAINER}$"
""",
    },
}
