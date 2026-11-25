from typer.testing import CliRunner

from genius_coder.cli import app

runner = CliRunner()


def test_version_banner():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "天才程序员" in result.stdout
    assert "GeniusCoder" in result.stdout
    assert "山泽野修" in result.stdout
    assert "genius-coder" in result.stdout


def test_memory_and_server_commands(tmp_path):
    added = runner.invoke(app, ["memory", "add", "--title", "构建约定", "--body", "用 pytest。", "--tags", "测试"])
    assert added.exit_code == 0, added.stdout
    found = runner.invoke(app, ["memory", "search", "构建"])
    assert found.exit_code == 0
    assert "pytest" in found.stdout
    listed = runner.invoke(app, ["server", "add", "lab", "10.0.0.8", "--user", "ubuntu", "--auth", "key"])
    assert listed.exit_code == 0, listed.stdout
    shown = runner.invoke(app, ["server", "list"])
    assert "lab" in shown.stdout
    recipes = runner.invoke(app, ["server", "recipes"])
    assert "nginx_site" in recipes.stdout
    scan = runner.invoke(app, ["toolchain", "scan"])
    assert scan.exit_code == 0
    assert "Git" in scan.stdout
    doctor = runner.invoke(app, ["doctor"])
    assert doctor.exit_code == 0
    assert "Python" in doctor.stdout
