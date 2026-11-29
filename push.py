"""Phone notifications (Web Push) for Kavach alerts.

The server signs each push with its own VAPID key pair. The pair is created once and kept in the
database, so it survives Render restarts and nobody has to copy keys around.
Push goes through Google's/Mozilla's free push services; no Firebase account is needed.
"""

from __future__ import annotations

import base64
import json
import logging
import os

import store

SUBJECT = os.getenv("VAPID_SUBJECT", "mailto:babriteast@gmail.com")
log = logging.getLogger("saarthi.push")
_vapid = None
_public = ""


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def setup() -> None:
    global _vapid, _public
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid

    pem = os.getenv("VAPID_PRIVATE_KEY", "").replace("\\n", "\n").strip() or store.setting("vapid_private_pem")
    if pem:
        v = Vapid.from_pem(pem.encode())
    else:
        v = Vapid()
        v.generate_keys()
        store.set_setting("vapid_private_pem", v.private_pem().decode())
    _vapid = v
    raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    _public = _b64url(raw)


def public_key() -> str:
    return _public


def _send(targets: list[dict], payload: dict) -> int:
    if not _vapid:
        return 0
    from pywebpush import WebPushException, webpush

    sent = 0
    for t in targets:
        try:
            webpush(subscription_info=json.loads(t["sub"]), data=json.dumps(payload, ensure_ascii=False),
                    vapid_private_key=_vapid, vapid_claims={"sub": SUBJECT}, ttl=86400)
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):  # that browser turned alerts off or was reinstalled
                store.drop_push(t["endpoint"])
            else:
                log.warning("push failed: %s", e)
        except Exception as e:  # a notification problem must never break the feature that sent it
            log.warning("push failed: %s", e)
    return sent


def send_to_owner(title: str, body: str, url: str = "/?alerts=1") -> int:
    """Notify every phone/browser the owner turned alerts on for. Returns how many got it."""
    n = _send(store.push_targets("owner"), {"title": title, "body": body, "url": url})
    try:  # the same alert on Telegram, if linked
        import tg
        n += tg.to_owner(f"<b>{tg.esc(title)}</b>\n{tg.esc(body)}")
    except Exception as e:
        log.warning("telegram alert failed: %s", e)
    return n


def send_to_user(uid: int, title: str, body: str, url: str = "/", actions: list[dict] | None = None,
                 data: dict | None = None, tag: str = "saarthi") -> int:
    """Notify one person's phones. `actions` are buttons on the notification (Android)."""
    payload = {"title": title, "body": body, "url": url, "tag": tag}
    if actions:
        payload["actions"] = actions
    if data:
        payload["data"] = data
    n = _send(store.push_for_user(uid), payload)
    try:  # Telegram too; medicine questions get tap-to-answer buttons
        import tg
        buttons = None
        if data and data.get("care") and actions:
            buttons = [[{"text": a["title"], "callback_data": f"care:{a['action']}:{data['care']}"} for a in actions]]
        n += tg.to_user(uid, f"<b>{tg.esc(title)}</b>\n{tg.esc(body)}", buttons)
    except Exception as e:
        log.warning("telegram message failed: %s", e)
    return n
