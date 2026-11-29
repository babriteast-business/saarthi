"""SAARTHI on Telegram: your own private bot.

Set up from the console (paste the token from @BotFather). Telegram then sends every message to
/tg/<secret> (a webhook), and SAARTHI answers. Only people who linked their account with a one-time
link can talk to it; anyone else gets a polite "this is a private assistant".

Free, no limits that matter here, works on any phone. WhatsApp can't be used this way: Meta has barred
general AI assistants from the WhatsApp Business API since 15 January 2026.
"""

from __future__ import annotations

import html
import logging
import os
import secrets
import time

import httpx

import store
import vault

log = logging.getLogger("saarthi.tg")
API = os.getenv("TELEGRAM_API", "https://api.telegram.org")


def conf() -> dict | None:
    return vault.get("telegram")


def status() -> dict:
    c = conf()
    return {"connected": bool(c), "bot": (c or {}).get("username", "")}


# ------------------------------------------------------------------ Bot API calls

def call(method: str, **params) -> dict:
    """Synchronous call (used from alerts, reminders and the webhook worker)."""
    c = conf()
    if not c:
        return {"ok": False}
    try:
        r = httpx.post(f"{API}/bot{c['token']}/{method}", json=params, timeout=20)
        return r.json()
    except Exception as e:
        log.warning("telegram %s failed: %s", method, e)
        return {"ok": False, "description": str(e)}


def download(file_id: str, limit: int = 8_000_000) -> bytes:
    c = conf()
    info = call("getFile", file_id=file_id)
    path = (info.get("result") or {}).get("file_path")
    if not (c and path):
        return b""
    r = httpx.get(f"{API}/file/bot{c['token']}/{path}", timeout=30)
    return r.content[:limit]


def setup(token: str, origin: str) -> dict:
    """Check the token, then point the bot's webhook at this SAARTHI."""
    token = token.strip()
    me = httpx.get(f"{API}/bot{token}/getMe", timeout=15).json()
    if not me.get("ok"):
        raise ValueError("Telegram didn't accept that token. Copy it again from @BotFather.")
    path, header = secrets.token_urlsafe(18), secrets.token_urlsafe(24)
    hook = httpx.post(f"{API}/bot{token}/setWebhook", timeout=15, json={
        "url": f"{origin.rstrip('/')}/tg/{path}", "secret_token": header, "drop_pending_updates": True,
        "allowed_updates": ["message", "callback_query"]}).json()
    if not hook.get("ok"):
        raise ValueError(f"Telegram couldn't reach SAARTHI: {hook.get('description', '')[:120]}")
    vault.put("telegram", {"token": token, "path": path, "header": header, "username": me["result"]["username"]})
    httpx.post(f"{API}/bot{token}/setMyCommands", timeout=15, json={"commands": [
        {"command": "brief", "description": "Morning brief"}, {"command": "bills", "description": "Bills, renewals, promises"},
        {"command": "kavach", "description": "How to check a scam"}, {"command": "help", "description": "What I can do"}]})
    return status()


def disconnect() -> None:
    c = conf()
    if c:
        try:
            httpx.post(f"{API}/bot{c['token']}/deleteWebhook", timeout=10)
        except Exception:
            pass
    vault.put("telegram", None)


# ------------------------------------------------------------------ linking people to chats

def link_code(uid: int) -> str:
    code = secrets.token_urlsafe(9)
    store.set_setting(f"tglink:{code}", f"{uid}:{int(time.time())}")
    return code


def link_url(uid: int) -> str:
    c = conf()
    return f"https://t.me/{c['username']}?start={link_code(uid)}" if c else ""


def redeem(code: str, chat_id: int) -> int | None:
    raw = store.setting(f"tglink:{code}")
    if not raw:
        return None
    store.q("DELETE FROM settings WHERE k = ?", (f"tglink:{code}",), fetch=False)
    uid, made = (int(x) for x in raw.split(":"))
    if time.time() - made > 7 * 86400:
        return None
    old = store.uget(uid, "tg")
    if old:
        store.q("DELETE FROM settings WHERE k = ?", (f"tgchat:{old}",), fetch=False)
    store.uset(uid, "tg", str(chat_id))
    store.set_setting(f"tgchat:{chat_id}", str(uid))
    return uid


def user_for_chat(chat_id: int) -> dict | None:
    uid = store.setting(f"tgchat:{chat_id}")
    if not uid:
        return None
    return store.q("SELECT id, name, role FROM users WHERE id = ?", (int(uid),), one=True)


def chat_of(uid: int) -> str | None:
    return store.uget(uid, "tg")


def unlink(uid: int) -> None:
    chat = chat_of(uid)
    if chat:
        store.q("DELETE FROM settings WHERE k = ?", (f"tgchat:{chat}",), fetch=False)
    store.uset(uid, "tg", None)


# ------------------------------------------------------------------ sending

def say(chat_id, text: str, buttons: list[list[dict]] | None = None) -> dict:
    params = {"chat_id": chat_id, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
    if buttons:
        params["reply_markup"] = {"inline_keyboard": buttons}
    return call("sendMessage", **params)


def to_user(uid: int, text: str, buttons: list[list[dict]] | None = None) -> bool:
    chat = chat_of(uid)
    return bool(chat and conf() and say(chat, text, buttons).get("ok"))


def to_owner(text: str) -> bool:
    o = store.q("SELECT id FROM users WHERE role = 'owner'", one=True)
    return bool(o and to_user(o["id"], text))


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


RISK = {"high": "🔴 <b>HIGH RISK</b>", "suspicious": "🟠 <b>Suspicious</b>", "low": "🟢 <b>Low risk, still verify</b>"}


def verdict_text(v: dict) -> str:
    if v.get("error"):
        return esc(v["error"])
    lines = [f"🛡 <b>Kavach</b>  {RISK.get(v['risk'], v['risk'])}" + (f" · {esc(v.get('scam_type'))}" if v.get("scam_type") else ""),
             esc(v.get("headline", ""))]
    if v.get("reasons"):
        lines += ["", "<b>Why</b>"] + [f"• {esc(r)}" for r in v["reasons"][:4]]
    if v.get("do_now"):
        lines += ["", "<b>Do now</b>"] + [f"• {esc(r)}" for r in v["do_now"][:4]]
    if v["risk"] != "low":
        lines += ["", "If money was lost: call <b>1930</b> or report at cybercrime.gov.in"]
    if v.get("owner_told"):
        lines += ["", f"I've let {esc(os.getenv('OWNER_NAME', 'Babrit'))} know."]
    return "\n".join(lines)
