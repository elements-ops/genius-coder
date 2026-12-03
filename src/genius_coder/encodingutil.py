"""Decode subprocess output without raising UnicodeDecodeError.

Chinese Windows uses GBK (cp936) as the locale encoding. Tools such as
nvidia-smi, ollama, and winget often emit UTF-8, while wmic and dxdiag may
emit GBK or UTF-16. Decoding with the locale codec crashes the UI.
"""

from __future__ import annotations


def decode_output(data: bytes | bytearray | memoryview | str | None) -> str:
    """Try UTF-8, then GBK/cp936, then UTF-16, then UTF-8 with replacement."""
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    raw = bytes(data)
    if not raw:
        return ""
    for encoding in ("utf-8", "gbk", "cp936", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")
