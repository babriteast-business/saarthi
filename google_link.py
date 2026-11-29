"""SAARTHI <-> your Google account (Gmail read-only, Calendar events).

Set up once from the console's Connect Google wizard, using a Google Cloud project in *Personal mode*:
only your own Google account can connect, there is no "unverified app" screen, and the login doesn't expire
every 7 days. The Client ID/secret and the login token are stored encrypted in SAARTHI's database.

What SAARTHI does with access:
- Gmail: reads recent emails to find bills, renewals and promises (read-only; never sends, deletes or labels).
- Calendar: reads today/tomorrow; adds an event only when you press "Add to calendar".
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import json
import os
import re
import secrets
import time
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken

import store

SCOPES = ["openid", "email", "https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/calendar.events"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CAL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
TZ = "Asia/Kolkata"

_states: dict[str, tuple[float, str]] = {}  # state -> (time, redirect_uri), 10 minutes
_access: dict[str, float | str] = {"token": "", "exp": 0.0}


class GoogleError(Exception):
    pass


# ------------------------------------------------------------------ encrypted settings

def _fernet() -> Fernet:
    seed = f"saarthi|{os.getenv('SAARTHI_PASSCODE', '')}|{os.getenv('TOKEN_SECRET', '')}".encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))


def _put(key: str, value: dict | None) -> None:
    if value is None:
        store.q("DELETE FROM settings WHERE k = ?", (key,), fetch=False)
        return
    store.set_setting(key, _fernet().encrypt(json.dumps(value).encode()).decode())


def _get(key: str) -> dict | None:
    raw = store.setting(key)
    if not raw:
        return None
    try:
        return json.loads(_fernet().decrypt(raw.encode()))
    except InvalidToken:  # passcode changed since it was saved: set up again
        return None


def save_config(client_id: str, client_secret: str) -> None:
    _put("google_client", {"id": client_id.strip(), "secret": client_secret.strip()})
    _put("google_token", None)


def status() -> dict:
    cfg, tok = _get("google_client"), _get("google_token")
    return {"configured": bool(cfg), "connected": bool(tok and tok.get("refresh")),
            "email": (tok or {}).get("email", ""), "client_hint": (cfg or {}).get("id", "")[:12]}


# ------------------------------------------------------------------ OAuth

def start(redirect_uri: str) -> str:
    cfg = _get("google_client")
    if not cfg:
        raise GoogleError("Add your Google Client ID and secret first (wizard step 4).")
    for k, (t, _) in list(_states.items()):
        if time.time() - t > 600:
            _states.pop(k, None)
    state = secrets.token_urlsafe(24)
    _states[state] = (time.time(), redirect_uri)
    return AUTH_URL + "?" + urlencode({
        "client_id": cfg["id"], "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state})


async def finish(code: str, state: str) -> str:
    item = _states.pop(state, None)
    if not item or time.time() - item[0] > 600:
        raise GoogleError("That sign-in link expired. Start Connect Google again.")
    cfg = _get("google_client") or {}
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(TOKEN_URL, data={"code": code, "client_id": cfg.get("id"), "client_secret": cfg.get("secret"),
                                          "redirect_uri": item[1], "grant_type": "authorization_code"})
    j = r.json()
    if r.status_code != 200 or not j.get("refresh_token"):
        raise GoogleError(j.get("error_description") or j.get("error") or "Google didn't return a login token")
    email = ""
    try:  # the id_token's middle part says which account connected
        part = j.get("id_token", "").split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email", "")
    except Exception:
        pass
    _put("google_token", {"refresh": j["refresh_token"], "email": email, "scope": j.get("scope", "")})
    _access.update(token=j.get("access_token", ""), exp=time.time() + int(j.get("expires_in", 3000)) - 60)
    return email


async def disconnect() -> None:
    tok = _get("google_token")
    _put("google_token", None)
    _access.update(token="", exp=0.0)
    if tok:
        async with httpx.AsyncClient(timeout=10) as c:
            await c.post("https://oauth2.googleapis.com/revoke", data={"token": tok["refresh"]})


async def _token() -> str:
    if _access["token"] and time.time() < float(_access["exp"]):
        return str(_access["token"])
    cfg, tok = _get("google_client"), _get("google_token")
    if not (cfg and tok):
        raise GoogleError("Google isn't connected")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(TOKEN_URL, data={"client_id": cfg["id"], "client_secret": cfg["secret"],
                                          "refresh_token": tok["refresh"], "grant_type": "refresh_token"})
    j = r.json()
    if r.status_code != 200:
        if j.get("error") == "invalid_grant":  # access was removed in the Google account
            _put("google_token", None)
            raise GoogleError("Google access was removed. Connect Google again.")
        raise GoogleError(j.get("error_description") or "Couldn't refresh the Google login")
    _access.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3000)) - 60)
    return j["access_token"]


async def _get_json(c: httpx.AsyncClient, url: str, params: dict | None = None) -> dict:
    r = await c.get(url, params=params, headers={"Authorization": f"Bearer {await _token()}"})
    if r.status_code == 403 and "has not been used" in r.text:
        api = "Gmail" if "gmail" in url else "Calendar"
        raise GoogleError(f"Turn on the {api} API in your Google Cloud project (wizard step 3), then try again.")
    if r.status_code >= 400:
        raise GoogleError(f"Google said {r.status_code}: {r.json().get('error', {}).get('message', '')[:120]}")
    return r.json()


# ------------------------------------------------------------------ Gmail (read-only)

OTP = re.compile(r"\b(otp|one[- ]time password|verification code|security code|passcode|pin)\b(\D{0,40}?)\d{4,8}\b", re.I)
LONG_NUM = re.compile(r"\b\d(?: ?\d){8,}\b")  # account, card, phone numbers (not dates)


def _text(payload: dict) -> str:
    """Best plain text of an email, with OTP lines and long numbers (accounts, cards, phones) masked."""
    plain, htm = [], []

    def walk(p):
        mt, data = p.get("mimeType", ""), (p.get("body") or {}).get("data")
        if data and mt == "text/plain":
            plain.append(base64.urlsafe_b64decode(data + "==").decode("utf-8", "ignore"))
        elif data and mt == "text/html":
            htm.append(base64.urlsafe_b64decode(data + "==").decode("utf-8", "ignore"))
        for sub in p.get("parts") or []:
            walk(sub)

    walk(payload)
    t = "\n".join(plain)
    if not t.strip() and htm:
        t = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", "\n".join(htm), flags=re.I)
        t = re.sub(r"<(br|/p|/div|/tr|/li|/h\d)[^>]*>", "\n", t, flags=re.I)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = OTP.sub(lambda m: f"{m.group(1)}{m.group(2)}[code removed]", t)
    t = LONG_NUM.sub("[number]", t)
    t = re.sub(r"https?://\S+", "[link]", t)
    return re.sub(r"\s+", " ", t).strip()[:1500]


async def emails(query: str, limit: int) -> list[dict]:
    async with httpx.AsyncClient(timeout=25) as c:
        lst = await _get_json(c, f"{GMAIL}/messages", {"q": query, "maxResults": limit})
        ids = [m["id"] for m in lst.get("messages", [])]
        sem = asyncio.Semaphore(6)

        async def one(mid: str) -> dict | None:
            async with sem:
                try:
                    m = await _get_json(c, f"{GMAIL}/messages/{mid}", {"format": "full"})
                except GoogleError:
                    return None
            hdr = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
            return {"id": mid, "from": hdr.get("from", "")[:120], "to": hdr.get("to", "")[:120],
                    "subject": hdr.get("subject", "")[:200], "date": hdr.get("date", "")[:40],
                    "sent": "SENT" in (m.get("labelIds") or []), "text": _text(m.get("payload", {}))}

        got = await asyncio.gather(*(one(i) for i in ids))
    return [g for g in got if g]


# ------------------------------------------------------------------ Calendar

async def events(days: int = 2) -> list[dict]:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo(TZ))
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    async with httpx.AsyncClient(timeout=20) as c:
        j = await _get_json(c, CAL, {"timeMin": start.isoformat(), "timeMax": (start + timedelta(days=days)).isoformat(),
                                     "singleEvents": "true", "orderBy": "startTime", "maxResults": 30, "timeZone": TZ})
    out = []
    for e in j.get("items", []):
        s = e.get("start", {})
        out.append({"title": e.get("summary", "(no title)")[:120], "start": s.get("dateTime") or s.get("date"),
                    "all_day": "date" in s, "where": (e.get("location") or "")[:80]})
    return out


async def add_event(title: str, day: str, note: str) -> str:
    """All-day event on `day` (YYYY-MM-DD) with phone reminders 7, 3 and 1 days before. Only after the owner approves."""
    from datetime import date, timedelta
    d = date.fromisoformat(day)
    body = {"summary": title[:200], "description": note[:500], "start": {"date": d.isoformat()},
            "end": {"date": (d + timedelta(days=1)).isoformat()},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in (10080, 4320, 1440)]}}
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(CAL, json=body, headers={"Authorization": f"Bearer {await _token()}"})
    if r.status_code >= 400:
        raise GoogleError(f"Calendar said {r.status_code}")
    return r.json().get("htmlLink", "")
