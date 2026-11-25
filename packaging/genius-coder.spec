# -*- mode: python ; coding: utf-8 -*-
# 天才程序员 GeniusCoder
# 作者：山泽野修
# 在 Windows 上由 scripts/build_windows.ps1 调用。先安装 .[desktop,pack]。

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Paths in a spec are resolved from the spec directory. The sources live at the repo root.
ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))

datas = collect_data_files("genius_coder")
hidden = collect_submodules("genius_coder") + collect_submodules("webview") + [
    "pystray",
    "pystray._win32",
    "PIL",
    "PIL.Image",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
]

a = Analysis(
    [os.path.join(ROOT, "src", "genius_coder", "__main__.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="GeniusCoder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, "assets", "logo.ico"),
    version=os.path.join(ROOT, "packaging", "file_version_info.txt"),
    uac_admin=False,
)
