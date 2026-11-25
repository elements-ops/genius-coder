"""Run untrusted commands in Docker or a Windows Sandbox .wsb configuration.

Windows Sandbox can only be launched on Windows. This module still builds the
.wsb file everywhere so the config can be reviewed and tested.
"""

from __future__ import annotations

import platform
import shlex
import shutil
from pathlib import Path
from xml.sax.saxutils import escape

from genius_coder.config import SandboxConfig


def docker_available(which=shutil.which) -> bool:
    return which("docker") is not None


def windows_sandbox_available(which=shutil.which, system: str | None = None) -> bool:
    system = system if system is not None else platform.system()
    if system != "Windows":
        return False
    if which("WindowsSandbox.exe"):
        return True
    windir = Path(which("cmd") or "C:/Windows/System32").parent
    return (windir / "WindowsSandbox.exe").is_file()


def resolve_backend(
    config: SandboxConfig,
    *,
    system: str | None = None,
    has_docker: bool | None = None,
    has_wsb: bool | None = None,
) -> str:
    system = system if system is not None else platform.system()
    if has_docker is None:
        has_docker = docker_available()
    if has_wsb is None:
        has_wsb = windows_sandbox_available(system=system)
    choice = config.backend
    if choice == "none":
        return "none"
    if choice == "docker":
        return "docker" if has_docker else "unavailable"
    if choice == "windows-sandbox":
        return "windows-sandbox" if has_wsb else "unavailable"
    if system == "Windows" and has_wsb:
        return "windows-sandbox"
    if has_docker:
        return "docker"
    return "none"


def build_wsb(*, host_folder: Path, command: str, memory_mb: int = 4096, networking: bool = False) -> str:
    folder = escape(str(host_folder))
    logon = escape(command)
    network = "Enable" if networking else "Disable"
    return (
        "<Configuration>\n"
        "  <VGpu>Disable</VGpu>\n"
        f"  <Networking>{network}</Networking>\n"
        "  <AudioInput>Disable</AudioInput>\n"
        "  <VideoInput>Disable</VideoInput>\n"
        "  <ProtectedClient>Enable</ProtectedClient>\n"
        f"  <MemoryInMB>{int(memory_mb)}</MemoryInMB>\n"
        "  <MappedFolders>\n"
        "    <MappedFolder>\n"
        f"      <HostFolder>{folder}</HostFolder>\n"
        "      <SandboxFolder>C:\\work</SandboxFolder>\n"
        "      <ReadOnly>false</ReadOnly>\n"
        "    </MappedFolder>\n"
        "  </MappedFolders>\n"
        "  <LogonCommand>\n"
        f"    <Command>{logon}</Command>\n"
        "  </LogonCommand>\n"
        "</Configuration>\n"
    )


def docker_argv(image: str, command: str, host_folder: Path, *, network: str = "none") -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        network,
        "--cap-drop",
        "ALL",
        "--pids-limit",
        "256",
        "--memory",
        "1g",
        "-v",
        f"{host_folder}:/work",
        "-w",
        "/work",
        image,
        "sh",
        "-lc",
        command,
    ]


def rewrite_paths_for_container(argv: list[str], host_folder: Path) -> str:
    root = host_folder.resolve()
    rewritten: list[str] = []
    for part in argv:
        candidate = Path(part)
        try:
            relative = candidate.resolve().relative_to(root)
        except (OSError, ValueError):
            rewritten.append(part)
            continue
        rewritten.append("/work/" + relative.as_posix())
    return shlex.join(rewritten)


def prepare_execution(
    config: SandboxConfig,
    argv: list[str],
    host_folder: Path,
    *,
    system: str | None = None,
    has_docker: bool | None = None,
    has_wsb: bool | None = None,
    for_reverse: bool = False,
) -> dict:
    backend = resolve_backend(config, system=system, has_docker=has_docker, has_wsb=has_wsb)
    if for_reverse and not config.re_default:
        backend = "none"
    if backend == "unavailable":
        return {
            "mode": "refuse",
            "message": "指定的沙箱不可用。安装 Docker，或在 Windows 上启用 Windows 沙盒。逆向样本默认不会退回宿主机。",
        }
    if backend == "none":
        if for_reverse and config.re_default and not config.allow_host_fallback:
            return {
                "mode": "refuse",
                "message": "没有可用沙箱，已拒绝在宿主机上分析样本。可安装 Docker，或把 sandbox.allow_host_fallback 设为 true。",
            }
        return {"mode": "host", "argv": argv}
    if backend == "docker":
        command = rewrite_paths_for_container(argv, host_folder)
        return {
            "mode": "docker",
            "argv": docker_argv(config.image, command, host_folder.resolve()),
            "command": command,
        }
    command = r"C:\work\.genius-coder\genius-sandbox.cmd"
    return {
        "mode": "windows-sandbox",
        "wsb": build_wsb(host_folder=host_folder.resolve(), command=command, memory_mb=config.memory_mb),
        "script": _windows_script(argv, host_folder),
        "launch": ["WindowsSandbox.exe"],
    }


def _windows_script(argv: list[str], host_folder: Path) -> str:
    root = host_folder.resolve()
    rewritten = []
    for part in argv:
        try:
            relative = Path(part).resolve().relative_to(root)
        except (OSError, ValueError):
            rewritten.append(part)
            continue
        rewritten.append(r"C:\work\\" + str(relative).replace("/", "\\"))
    return "@echo off\r\n" + " ".join(rewritten) + "\r\n"
