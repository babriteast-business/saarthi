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


def send_to_owner(title: str, body: str, url: str = "/?alerts=1") -> int:
    """Notify every phone/browser the owner turned alerts on for. Returns how many got it."""
    if not _vapid:
        return 0
    from pywebpush import WebPushException, webpush

    sent = 0
    for t in store.push_targets("owner"):
        try:
            webpush(subscription_info=json.loads(t["sub"]),
                    data=json.dumps({"title": title, "body": body, "url": url}),
                    vapid_private_key=_vapid, vapid_claims={"sub": SUBJECT}, ttl=86400)
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):  # that browser turned alerts off or was reinstalled
                store.drop_push(t["endpoint"])
            else:
                log.warning("push failed: %s", e)
        except Exception as e:  # never let a notification problem break Kavach
            log.warning("push failed: %s", e)
    return sent
