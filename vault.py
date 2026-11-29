"""Small encrypted key-value store on top of the settings table (Google and Telegram secrets).

The key comes from SAARTHI_PASSCODE (+ TOKEN_SECRET if set), so a copy of the database alone reveals nothing.
Changing the passcode means connecting Google/Telegram again.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken

import store


def _fernet() -> Fernet:
    seed = f"saarthi|{os.getenv('SAARTHI_PASSCODE', '')}|{os.getenv('TOKEN_SECRET', '')}".encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))


def put(key: str, value: dict | None) -> None:
    if value is None:
        store.q("DELETE FROM settings WHERE k = ?", (key,), fetch=False)
        return
    store.set_setting(key, _fernet().encrypt(json.dumps(value).encode()).decode())


def get(key: str) -> dict | None:
    raw = store.setting(key)
    if not raw:
        return None
    try:
        return json.loads(_fernet().decrypt(raw.encode()))
    except InvalidToken:
        return None
