"""Phone channels. Tokens stay in the credential store, never in config or logs."""

from __future__ import annotations

from genius_coder.secrets import load_secret, store_secret


WECHAT_NOTE = "个人微信没有官方机器人接口。这里只接收企业微信应用消息，群机器人 webhook 只用于向外发送告警。"


def channel_account(name: str) -> str:
    return f"channel:{name}"


def save_channel_secret(name: str, secret: str) -> str:
    return store_secret(channel_account(name), secret)


def channel_secret(name: str) -> str | None:
    return load_secret(channel_account(name))


def allowed(user_id: str, allowlist: list[str]) -> bool:
    if not allowlist:
        return False
    return str(user_id) in {str(item) for item in allowlist}


def parse_telegram(update: dict) -> dict | None:
    message = update.get("message") or update.get("edited_message") or {}
    sender = message.get("from") or {}
    text = message.get("text") or ""
    if not sender.get("id") or not text:
        return None
    return {"channel": "telegram", "user_id": str(sender["id"]), "text": text.strip(), "chat_id": str((message.get("chat") or {}).get("id") or sender["id"])}


def parse_qq(event: dict) -> dict | None:
    """OneBot v11 / NapCat, and a small slice of the official QQ bot event shape."""
    if event.get("post_type") == "message" and event.get("message_type") in {"private", "group"}:
        text = event.get("raw_message") or event.get("message") or ""
        if isinstance(text, list):
            text = "".join(part.get("data", {}).get("text", "") for part in text if isinstance(part, dict))
        user_id = event.get("user_id")
        if user_id and str(text).strip():
            return {"channel": "qq", "user_id": str(user_id), "text": str(text).strip(), "chat_id": str(event.get("group_id") or user_id)}
    data = event.get("d") or {}
    content = data.get("content") or ""
    author = (data.get("author") or {}).get("id") or (data.get("author") or {}).get("user_openid")
    if author and str(content).strip():
        return {"channel": "qq", "user_id": str(author), "text": str(content).strip(), "chat_id": str(data.get("channel_id") or author)}
    return None


def parse_wecom(payload: dict) -> dict | None:
    """企业微信应用消息。个人微信没有可用的官方机器人接口，这里不接收个人微信。"""
    if payload.get("msgtype") == "text":
        user = (payload.get("from") or {}).get("userid") or payload.get("userid")
        text = (payload.get("text") or {}).get("content") or ""
        if user and text.strip():
            return {"channel": "wecom", "user_id": str(user), "text": text.strip(), "chat_id": str(user)}
    return None


def approval_reply(text: str) -> bool | None:
    lowered = text.strip().lower()
    if lowered in {"允许", "y", "yes", "同意"}:
        return True
    if lowered in {"拒绝", "n", "no", "不同意"}:
        return False
    return None


def inbound(channel: str, payload: dict, allowlist: list[str]) -> dict:
    parsers = {"telegram": parse_telegram, "qq": parse_qq, "wecom": parse_wecom}
    parser = parsers.get(channel)
    if parser is None:
        return {"ok": False, "error": "未知渠道。"}
    message = parser(payload)
    if message is None:
        return {"ok": False, "error": "没有可识别的文本消息。"}
    if not allowed(message["user_id"], allowlist):
        return {"ok": False, "error": "这个账号不在允许列表里。", "user_id": message["user_id"]}
    decision = approval_reply(message["text"])
    if decision is not None:
        return {"ok": True, "kind": "approval", "approved": decision, **message}
    return {"ok": True, "kind": "task", **message}


def alert_text(title: str, body: str) -> str:
    return f"{title}\n{body}"
