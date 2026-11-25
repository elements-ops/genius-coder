# 天才程序员 GeniusCoder 安装脚本
# 作者：山泽野修
# 在仓库目录执行：
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\install.ps1

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallRoot = Join-Path $env:LOCALAPPDATA "GeniusCoder"
$Venv = Join-Path $InstallRoot "venv"
$Bin = Join-Path $InstallRoot "bin"

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "== $Message" -ForegroundColor Red
}

function Test-PythonVersion([string]$Exe, [string[]]$PrefixArgs) {
    try {
        $raw = & $Exe @PrefixArgs -c "import sys; print('%d.%d' % sys.version_info[:2])"
        if ($LASTEXITCODE -ne 0) { return $null }
        return "$raw".Trim()
    } catch {
        return $null
    }
}

function Find-Python {
    $candidates = @(
        @{ Exe = "py"; Args = @("-3.12") },
        @{ Exe = "py"; Args = @("-3.11") },
        @{ Exe = "py"; Args = @("-3") },
        @{ Exe = "python"; Args = @() },
        @{ Exe = "python3"; Args = @() }
    )
    foreach ($item in $candidates) {
        if (-not (Get-Command $item.Exe -ErrorAction SilentlyContinue)) { continue }
        $version = Test-PythonVersion $item.Exe $item.Args
        if (-not $version) { continue }
        $parts = $version.Split(".")
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 11)) {
            return @{ Exe = $item.Exe; Args = $item.Args; Version = $version }
        }
    }
    return $null
}

Write-Host "天才程序员  GeniusCoder"
Write-Host "作者  山泽野修"
Write-Step "检查 Python 3.11+"

$python = Find-Python
if (-not $python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "没有可用的 Python，正在用 winget 安装 Python 3.12……"
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        $python = Find-Python
    }
}

if (-not $python) {
    Write-Error "没有找到 Python 3.11+，winget 也未能装上。请先安装 Python 3.12 后重新运行。"
}

Write-Host ("使用 Python {0} （{1}）" -f $python.Version, $python.Exe)
Write-Step "创建虚拟环境 $Venv"
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
$venvPython = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $python.Exe @($python.Args) -m venv $Venv
}
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -e "${Root}[desktop]"

Write-Step "加入用户 PATH"
New-Item -ItemType Directory -Force -Path $Bin | Out-Null
$cmd = Join-Path $Bin "genius-coder.cmd"
@(
    "@echo off",
    "chcp 65001 >nul",
    "`"$Venv\Scripts\genius-coder.exe`" %*"
) | Set-Content -Encoding ascii -Path $cmd

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) { $userPath = "" }
if ($userPath -notlike "*${Bin}*") {
    $updated = if ($userPath.TrimEnd().EndsWith(";")) { "$userPath$Bin" } else { "$userPath;$Bin" }
    [Environment]::SetEnvironmentVariable("Path", $updated.TrimStart(";"), "User")
    $env:Path = "$env:Path;$Bin"
    Write-Host "已把 $Bin 加进用户 PATH。新开的终端才会看到它。"
}

Write-Step "初始化配置"
& $venvPython -m genius_coder init

Write-Host ""
Write-Host "安装完成。请新开一个终端，然后："
Write-Host "  genius-coder version"
Write-Host "  genius-coder config use deepseek"
Write-Host "  genius-coder config set-key"
Write-Host "  genius-coder web --open"
