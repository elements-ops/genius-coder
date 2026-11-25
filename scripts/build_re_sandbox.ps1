# 构建逆向沙箱镜像 genius-coder-re:0.4.0
# 作者：山泽野修
# 需要 Docker。镜像大约 1.5–2.5 GB，构建时要能访问 Debian 和 GitHub。
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location (Join-Path $Root "docker\re-sandbox")
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "没有找到 docker。请先安装 Docker Desktop。"
}
$tag = "genius-coder-re:0.4.0"
if ($env:GHIDRA_URL) {
    docker build -t $tag --build-arg "GHIDRA_URL=$env:GHIDRA_URL" .
} else {
    docker build -t $tag .
}
Write-Host "已构建 $tag"
Write-Host "运行时请关闭网络，例如：docker run --rm --network none $tag r2 -v"
Write-Host "天才程序员的 sandbox.image 默认就是这个标签。"
