# 一条命令在 Windows 10/11 上打出可双击的 GeniusCoder.exe
# 作者：山泽野修
# 仓库里没有现成的 exe。请在 Windows 上运行本脚本。
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# The runner console is still cp1252. Python must emit UTF-8 for the release manifest.
$env:PYTHONUTF8 = "1"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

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
        @{ Exe = "python"; Args = @() }
    )
    foreach ($item in $candidates) {
        if (-not (Get-Command $item.Exe -ErrorAction SilentlyContinue)) { continue }
        $version = Test-PythonVersion $item.Exe $item.Args
        if (-not $version) { continue }
        $parts = $version.Split(".")
        if ([int]$parts[0] -gt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 11)) {
            return @{ Exe = $item.Exe; Args = $item.Args; Version = $version }
        }
    }
    return $null
}

Write-Host "天才程序员  GeniusCoder"
Write-Host "作者  山泽野修"
Write-Host "本脚本只在 Windows 上生成 exe，仓库中不附带已经编译好的文件。"

$python = Find-Python
if (-not $python -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host "正在用 winget 安装 Python 3.12……"
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
    $python = Find-Python
}
if (-not $python) {
    Write-Error "需要 Python 3.11+ 才能打包。安装 Python 后重新运行 .\scripts\build_windows.ps1"
}

Write-Host ("使用 Python {0}" -f $python.Version)
$Venv = Join-Path $Root ".venv-build"
$venvPython = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $python.Exe @($python.Args) -m venv $Venv
}
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -e ".[desktop,pack]"
& $venvPython scripts\make_icons.py
& $venvPython -m PyInstaller --noconfirm --clean packaging\genius-coder.spec

$Exe = Join-Path $Root "dist\GeniusCoder.exe"
if (-not (Test-Path $Exe)) {
    Write-Error "没有生成 $Exe"
}
Write-Host "已生成 $Exe"
$signTool = Get-Command signtool -ErrorAction SilentlyContinue
if ($env:GENIUS_CODER_SIGN_PFX_BASE64 -and -not $env:GENIUS_CODER_SIGN_PFX) {
    $pfxPath = Join-Path $env:TEMP "genius-coder-sign.pfx"
    [IO.File]::WriteAllBytes($pfxPath, [Convert]::FromBase64String($env:GENIUS_CODER_SIGN_PFX_BASE64))
    $env:GENIUS_CODER_SIGN_PFX = $pfxPath
}
if ($env:GENIUS_CODER_SIGN_THUMBPRINT -and $signTool) {
    & signtool sign /sha1 $env:GENIUS_CODER_SIGN_THUMBPRINT /fd sha256 /td sha256 /tr http://timestamp.digicert.com $Exe
    Write-Host "已用证书指纹签名。"
} elseif ($env:GENIUS_CODER_SIGN_PFX -and $signTool) {
    & signtool sign /f $env:GENIUS_CODER_SIGN_PFX /p $env:GENIUS_CODER_SIGN_PASSWORD /fd sha256 /td sha256 /tr http://timestamp.digicert.com $Exe
    Write-Host "已用 PFX 签名。"
} else {
    Write-Host "未签名。要让 SmartScreen 信任安装包，需要向 DigiCert、Sectigo 或 SSL.com 购买代码签名证书，导入当前用户的个人证书存储，然后设置 GENIUS_CODER_SIGN_THUMBPRINT。自签名证书只能用于本机测试，Windows 不会因此信任这个 exe。"
}
Write-Host "双击它会打开桌面窗口。窗口标题是「天才程序员 · GeniusCoder」。"
Write-Host "Windows 10 如果窗口是空白的，请安装 Microsoft Edge WebView2 运行时。"

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if ($iscc) {
    & $iscc (Join-Path $Root "packaging\genius-coder.iss")
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Inno Setup 编译失败，退出码 $LASTEXITCODE"
    }
    Write-Host "安装包：$(Join-Path $Root 'dist\GeniusCoder-Setup.exe')"
    Write-Host "发布者：山泽野修。安装后会创建开始菜单和桌面快捷方式「天才程序员」。"
} else {
    Write-Host "未安装 Inno Setup 6，已跳过安装包。安装后重跑本脚本即可生成 GeniusCoder-Setup.exe。"
    Write-Host "https://jrsoftware.org/isinfo.php"
}

$version = "0.4.0"
$branding = Join-Path $Root "src\genius_coder\branding.py"
if (Test-Path $branding) {
    $match = Select-String -Path $branding -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1
    if ($match) { $version = $match.Matches[0].Groups[1].Value }
}
if ($env:GITHUB_REF -like "refs/tags/v*" -and $env:GITHUB_REF_NAME -match '^v(\d+\.\d+\.\d+)$') {
    $version = $Matches[1]
}
$download = ""
$installerUrl = ""
if ($env:GITHUB_SERVER_URL -and $env:GITHUB_REPOSITORY -and $env:GITHUB_REF -like "refs/tags/*") {
    $base = "$($env:GITHUB_SERVER_URL)/$($env:GITHUB_REPOSITORY)/releases/download/$($env:GITHUB_REF_NAME)"
    $download = "$base/GeniusCoder.exe"
    if (Test-Path (Join-Path $Root "dist\GeniusCoder-Setup.exe")) {
        $installerUrl = "$base/GeniusCoder-Setup.exe"
    }
}
& $venvPython (Join-Path $Root "scripts\write_release_manifest.py") --dist (Join-Path $Root "dist") --version $version --url $download --installer-url $installerUrl --notes "天才程序员 $version"
Write-Host "更新清单：$(Join-Path $Root 'dist\manifest.json')"
Write-Host "应用内更新只接受带 sha256 的 GeniusCoder.exe，不会把安装包误当成主程序。"
