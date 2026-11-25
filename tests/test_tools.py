import subprocess
from pathlib import Path

from genius_coder.config import AppConfig
from genius_coder.runtime import make_context
from genius_coder.tools import default_registry
from genius_coder.tools.dev import (
    build_git_commands,
    build_github_argv,
    build_re_argv,
    choose_installer,
    github_api_request,
    install_argv,
    scan_toolchain,
)
from genius_coder.tools.files import shell_argv
from genius_coder.tools.remote import fill_recipe, wrap_secret_script


def test_file_tools_stay_inside_workspace(tmp_path: Path):
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    registry = default_registry()
    written = registry.call("write_file", {"path": "src/app.py", "content": "print('你好')\n"}, ctx)
    assert written["ok"] is True
    edited = registry.call(
        "edit_file",
        {"path": "src/app.py", "old": "print('你好')", "new": "print('你好，世界')"},
        ctx,
    )
    assert edited["ok"] is True
    read = registry.call("read_file", {"path": "src/app.py"}, ctx)
    assert "世界" in read["content"]
    escaped = registry.call("read_file", {"path": "/etc/passwd"}, ctx)
    assert escaped["ok"] is False
    found = registry.call("search_text", {"query": "世界"}, ctx)
    assert found["hits"]


def test_shell_echo(tmp_path: Path):
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    result = default_registry().call("run_command", {"command": "echo genius-coder-ok", "shell": "bash"}, ctx)
    assert result["ok"] is True
    assert "genius-coder-ok" in result["stdout"]
    assert shell_argv("powershell", "Get-Location")[0] == "powershell"
    assert shell_argv("cmd", "dir")[0] == "cmd"


def test_git_status(tmp_path: Path):
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "note.txt").write_text("hi", encoding="utf-8")
    config = AppConfig()
    ctx = make_context(config, tmp_path)
    result = default_registry().call("git", {"action": "status"}, ctx)
    assert result["ok"] is True
    assert "note.txt" in result["steps"][0]["stdout"]
    commands = build_git_commands(tmp_path, {"action": "commit", "message": "说明", "paths": ["note.txt"]})
    assert commands[0][:3] == ["git", "-C", str(tmp_path)]
    assert commands[1][-2:] == ["-m", "说明"]


def test_github_and_re_and_toolchain(tmp_path: Path):
    argv = build_github_argv({"action": "issue_create", "repo": "octo/demo", "title": "标题", "body": "正文"})
    assert argv[:3] == ["gh", "issue", "create"]
    method, url, body = github_api_request({"action": "repo_view", "repo": "octo/demo"})
    assert method == "GET"
    assert url.endswith("/repos/octo/demo")
    assert body is None
    re_argv = build_re_argv(
        "radare2",
        tmp_path / "a.bin",
        tmp_path,
        None,
        which=lambda name: "/usr/bin/r2" if name == "r2" else None,
    )
    assert re_argv[0] == "/usr/bin/r2"
    assert "io.cache=true" in re_argv
    script = build_re_argv(
        "ida",
        tmp_path / "a.bin",
        tmp_path,
        None,
        which=lambda name: "/opt/ida/idat64" if name == "idat64" else None,
    )
    assert script[0].endswith("idat64")
    assert (tmp_path / ".genius-coder" / "ida_list_funcs.py").is_file()
    assert install_argv("winget", "python")[0] == "winget"
    assert "Python.Python.3.12" in install_argv("winget", "python")
    assert choose_installer("auto", which=lambda name: "/usr/bin/winget" if name == "winget" else None) == "winget"
    rows = scan_toolchain(which=lambda name: "/usr/bin/git" if name == "git" else None)
    git = next(row for row in rows if row["id"] == "git")
    assert git["installed"] is True


def test_recipe_quotes_and_hides_password():
    script = fill_recipe("nginx_site", {"server_name": "ex ample", "root": "/var/www/a", "listen": "80"})
    assert "'ex ample'" in script
    assert "try_files \\$uri" in script
    remote = wrap_secret_script(fill_recipe("postgres_docker", {"container": "pg", "port": "5432"}))
    assert "s3cret-password" not in remote
    assert "GENIUS_PG_PASSWORD" in remote
    assert "read -r GENIUS_PG_PASSWORD" in remote
