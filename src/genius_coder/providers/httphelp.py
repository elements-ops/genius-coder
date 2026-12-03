"""Read provider HTTP errors without touching an unread stream."""

from __future__ import annotations

import asyncio
import json

from genius_coder.providers.base import ProviderError
from genius_coder.safety.redact import redact_text

_HINTS = {
    400: "请求格式不正确",
    401: "密钥无效或未授权",
    403: "没有权限调用该接口",
    404: "模型或接口地址不存在",
    408: "请求超时",
    409: "请求冲突",
    413: "请求内容过大",
    422: "请求无法处理",
    429: "请求过于频繁，已被限流",
    500: "服务端内部错误",
    502: "网关错误",
    503: "服务暂时不可用",
    504: "网关超时",
}


def read_response_body(response) -> str:
    """Consume a streamed body with read()/aread() before .text or .json()."""
    if _needs_read(response):
        read = getattr(response, "read", None)
        if callable(read):
            try:
                read()
            except RuntimeError as exc:
                if _is_async_read_error(exc):
                    _aread(response)
            except Exception:
                _aread(response)
    try:
        return response.text or ""
    except Exception:
        raw = getattr(response, "_content", b"") or b""
        if isinstance(raw, str):
            return raw
        try:
            return bytes(raw).decode("utf-8", errors="replace")
        except Exception:
            return ""


def raise_for_status(response, *, vendor: str = "模型接口") -> None:
    status = int(getattr(response, "status_code", 0) or 0)
    if status < 400:
        return
    body = read_response_body(response)
    raise ProviderError(format_http_error(status, body, vendor=vendor), status_code=status)


def format_http_error(status: int, body: str, *, vendor: str = "模型接口") -> str:
    hint = _HINTS.get(int(status), "请求失败")
    detail = extract_provider_message(body)
    if detail:
        return f"{vendor}返回 HTTP {status}（{hint}）：{detail}"
    return f"{vendor}返回 HTTP {status}（{hint}）。"


def extract_provider_message(body: str) -> str:
    text = (body or "").strip()
    if not text:
        return ""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return redact_text(text)[:500]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("msg") or error.get("type") or ""
            if message:
                return redact_text(str(message))[:500]
        if isinstance(error, str) and error:
            return redact_text(error)[:500]
        for key in ("message", "msg", "detail"):
            if payload.get(key):
                return redact_text(str(payload[key]))[:500]
    return redact_text(text)[:500]


def _needs_read(response) -> bool:
    consumed = getattr(response, "is_stream_consumed", None)
    if consumed is False:
        return True
    return not hasattr(response, "_content")


def _is_async_read_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "aread" in text or "asynchronous" in text


def _aread(response) -> None:
    aread = getattr(response, "aread", None)
    if not callable(aread):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None and loop.is_running():
        return
    try:
        asyncio.run(aread())
    except Exception:
        return
