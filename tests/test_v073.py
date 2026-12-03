"""0.7.3: subprocess output must not crash on GBK Windows."""

from pathlib import Path

from fastapi.testclient import TestClient

from genius_coder.encodingutil import decode_output
from genius_coder.localmodels import _run, detect_hardware
from genius_coder.web.app import create_app

GB = 1024 ** 3
UTF8_ILLEGAL_GBK = "RTX ‰, 8192\n".encode("utf-8")
GBK_CHINESE = "Name=中文显卡\nAdapterRAM=8589934592\n".encode("gbk")
DX_UTF16 = "Card name: 中文显卡\nDedicated Memory: 8192 MB\n".encode("utf-16")


def test_decode_helper_tries_utf8_gbk_then_utf16():
    assert b"\xb0" in UTF8_ILLEGAL_GBK
    try:
        UTF8_ILLEGAL_GBK.decode("gbk")
    except UnicodeDecodeError:
        pass
    else:
        raise AssertionError("这组 UTF-8 应无法按 GBK 解码")
    assert "‰" in decode_output(UTF8_ILLEGAL_GBK)
    assert decode_output(GBK_CHINESE).startswith("Name=中文显卡")
    assert DX_UTF16.startswith(b"\xff\xfe")
    assert "中文显卡" in decode_output(DX_UTF16)
    assert "�" in decode_output(b"\xff") or decode_output(b"\xff") == "\ufffd"


def test_detect_hardware_reads_utf8_nvidia_bytes(monkeypatch):
    def check_output(argv, **kwargs):
        assert kwargs.get("text") is not True
        assert argv[0] == "nvidia-smi"
        return UTF8_ILLEGAL_GBK

    monkeypatch.setattr("genius_coder.localmodels.subprocess.check_output", check_output)
    hardware = detect_hardware({"ram_bytes": 16 * GB, "disk_free_bytes": 80 * GB})
    assert hardware["source"] == "nvidia-smi"
    assert hardware["vram_mb"] == 8192
    assert "‰" in hardware["gpus"][0]["name"]


def test_detect_hardware_reads_gbk_wmic_and_utf16_dxdiag(monkeypatch, tmp_path):
    monkeypatch.setattr("genius_coder.localmodels._on_windows", lambda: True)
    monkeypatch.setenv("TEMP", str(tmp_path))

    def check_output(argv, **kwargs):
        if argv[0] == "nvidia-smi":
            raise FileNotFoundError(argv[0])
        if argv[0] == "wmic":
            return GBK_CHINESE
        raise AssertionError(argv)

    monkeypatch.setattr("genius_coder.localmodels.subprocess.check_output", check_output)
    wmi = detect_hardware({"ram_bytes": 16 * GB, "disk_free_bytes": 80 * GB})
    assert wmi["source"] == "wmi"
    assert wmi["gpus"][0]["name"] == "中文显卡"
    assert wmi["vram_gb"] == 8

    def empty_output(argv, **kwargs):
        return b""

    def check_call(argv, **kwargs):
        Path(argv[2]).write_bytes(DX_UTF16)
        return 0

    monkeypatch.setattr("genius_coder.localmodels.subprocess.check_output", empty_output)
    monkeypatch.setattr("genius_coder.localmodels.subprocess.check_call", check_call)
    dx = detect_hardware({"ram_bytes": 16 * GB, "disk_free_bytes": 80 * GB})
    assert dx["source"] == "dxdiag"
    assert "中文显卡" in dx["gpus"][0]["name"]
    assert dx["vram_mb"] == 8192


def test_ollama_run_decodes_utf8_and_gbk(monkeypatch):
    lines = [
        "pulling ‰\n".encode("utf-8"),
        "正在下载\n".encode("gbk"),
    ]

    class Proc:
        stdout = lines

        def wait(self):
            return 0

    def popen(*args, **kwargs):
        assert kwargs.get("text") is not True
        return Proc()

    monkeypatch.setattr("genius_coder.localmodels.subprocess.Popen", popen)
    seen = []
    code = _run(["ollama", "pull", "demo"], {}, lambda event: seen.append(event), model="demo")
    assert code == 0
    blob = " ".join(str(item.get("status") or "") for item in seen)
    assert "‰" in blob
    assert "正在下载" in blob


def test_local_status_survives_unicode_error(monkeypatch):
    def boom(sources=None):
        raise UnicodeDecodeError("gbk", b"xxxxxxxx\xb0", 8, 9, "illegal multibyte sequence")

    monkeypatch.setattr("genius_coder.localmodels.detect_hardware", boom)
    client = TestClient(create_app())
    response = client.get("/api/local/status")
    assert response.status_code == 200
    body = response.json()
    assert "读取本机硬件信息失败" in body["error"]
    assert "gbk" in body["error"]
    assert body["hardware"]["gpus"] == []
    assert "items" in body["plan"]
    assert body["installer_url"]
