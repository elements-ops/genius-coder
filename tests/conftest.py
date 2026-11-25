import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("GENIUS_CODER_HOME", str(home))
    monkeypatch.setenv("GENIUS_CODER_SECRET_STORE", "file")
    monkeypatch.setenv("GENIUS_CODER_SCHEDULE", "0")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    return home
