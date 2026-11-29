"""SAARTHI server: serves the console and its brain.

Run locally:   uvicorn app:app --reload   (see run.ps1 on Windows)
Environment:   see .env.example
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
import httpx

load_dotenv()

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

import brain  # noqa: E402
import care  # noqa: E402
import ears  # noqa: E402
import google_link  # noqa: E402
import life  # noqa: E402
import kavach  # noqa: E402
import push  # noqa: E402
import raasta  # noqa: E402
import store  # noqa: E402
import tg  # noqa: E402
import voice  # noqa: E402

HERE = Path(__file__).resolve().parent
PASSCODE = os.getenv("SAARTHI_PASSCODE", "")
DAILY_LIMIT = int(os.getenv("CHAT_LIMIT_PER_DAY", "300"))
log = logging.getLogger("saarthi")

app = FastAPI(title="SAARTHI", docs_url=None, redoc_url=None)
DB = {"ok": False, "kind": "postgres" if store.PG else "sqlite", "error": ""}


@app.on_event("startup")
def _startup():
    try:
        store.init()
        DB["ok"] = True
    except Exception as e:  # SAARTHI still talks without the database; memory just won't sync
        DB["error"] = f"{type(e).__name__}: {e}"[:200]
        log.error("database unavailable: %s", DB["error"])
        return
    try:
        push.setup()
    except Exception as e:
        log.error("push setup failed: %s", e)


@app.middleware("http")
async def no_stale_assets(request: Request, call_next):
    """Make the browser re-check the console files, so updates show up without Ctrl+F5."""
    response = await call_next(request)
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-cache"
    return response

app.mount("/assets", StaticFiles(directory=HERE / "assets"), name="assets")

_usage: dict[str, int] = defaultdict(int)
_fails: dict[str, list[float]] = defaultdict(list)


# ------------------------------------------------------------------ who is asking

def _throttle(request: Request) -> str:
    ip = request.client.host if request.client else "?"
    recent = [t for t in _fails[ip] if time.time() - t < 600]
    _fails[ip] = recent
    if len(recent) >= 8:
        raise HTTPException(429, "Too many wrong tries. Wait 10 minutes.")
    return ip


def _passcode_ok(key: str | None) -> bool:
    return bool(PASSCODE) and bool(key) and hmac.compare_digest(key.encode(), PASSCODE.encode())


def _owner() -> dict:
    if DB["ok"]:
        return {**store.owner(brain.OWNER), "role": "owner"}
    return {"id": 0, "name": brain.OWNER, "role": "owner"}


def current_user(request: Request, x_saarthi_session: str | None = Header(default=None),
                 x_saarthi_key: str | None = Header(default=None)) -> dict:
    """A login session (owner or family), or the owner's passcode (older consoles), else 401."""
    if x_saarthi_session and DB["ok"]:
        u = store.user_for_token(x_saarthi_session)
        if u:
            return u
    if not PASSCODE:  # local use with no passcode set: you are the owner
        return _owner()
    if x_saarthi_key:
        ip = _throttle(request)
        if _passcode_ok(x_saarthi_key):
            return _owner()
        _fails[ip].append(time.time())
    raise HTTPException(401, "Please log in")


def owner_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "owner":
        raise HTTPException(403, f"Only {brain.OWNER} can do that")
    return user


def need_db():
    if not DB["ok"]:
        raise HTTPException(503, "Memory database is not connected" + (f" ({DB['error']})" if DB["error"] else ""))


def _quiet(fn, *a, default=None):
    """Memory is best-effort during a chat: a database hiccup must not stop SAARTHI answering."""
    if not DB["ok"]:
        return default
    try:
        return fn(*a)
    except Exception as e:
        log.warning("db: %s", e)
        return default


# ------------------------------------------------------------------ pages and status

@app.get("/")
def index():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"brain": brain.has_brain(), "mock": brain.MOCK, "locked": bool(PASSCODE), "owner": brain.OWNER,
            "memory": DB["kind"] if DB["ok"] else "off", "stt": ears.available(), "tts": voice.PROVIDER}


# ------------------------------------------------------------------ logins

class LoginIn(BaseModel):
    passcode: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=40)
    pin: str | None = Field(default=None, max_length=12)


@app.post("/api/login")
def login(body: LoginIn, request: Request):
    need_db()
    ip = _throttle(request)
    if body.passcode is not None:
        if not _passcode_ok(body.passcode) and PASSCODE:
            _fails[ip].append(time.time())
            raise HTTPException(401, "Wrong passcode")
        user = store.owner(brain.OWNER)
    else:
        user = store.family_login(body.name or "", body.pin or "")
        if not user:
            _fails[ip].append(time.time())
            raise HTTPException(401, "Name or PIN didn't match")
    return {"token": store.new_session(user["id"]), "user": {"name": user["name"], "role": user["role"]}}


@app.post("/api/unlock")  # older consoles; same check as before
def unlock(user: dict = Depends(current_user)):
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    out = {"name": user["name"], "role": user["role"], "memory": DB["kind"] if DB["ok"] else "off", "owner": brain.OWNER}
    if DB["ok"] and user["role"] == "family":
        out.update(lang=care.lang_of(user["id"]), consent=care.consented(user["id"]),
                   owner_phone=store.setting("owner_phone") or "")
    return out


@app.post("/api/logout")
def logout(x_saarthi_session: str | None = Header(default=None)):
    if x_saarthi_session and DB["ok"]:
        store.end_session(x_saarthi_session)
    return {"ok": True}


# ------------------------------------------------------------------ family (owner only)

class FamilyIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    pin: str = Field(pattern=r"^\d{4,8}$")
    lang: str = Field(default="or-IN", pattern="^(or-IN|hi-IN|hinglish|en-IN)$")


@app.get("/api/family")
def family_list(user: dict = Depends(owner_only)):
    need_db()
    fam = store.family()
    for f in fam:
        f["lang"] = care.lang_of(f["id"])
        f["consent"] = care.consented(f["id"])
        f["meds"] = store.meds(f["id"])
        f["today"] = care.today(f["id"])
        f["phones"] = len(store.push_for_user(f["id"]))
    return {"family": fam, "owner_phone": store.setting("owner_phone") or "", "clock": _clock_status()}


@app.post("/api/family")
def family_add(body: FamilyIn, user: dict = Depends(owner_only)):
    need_db()
    name = " ".join(body.name.split())
    if name.lower() == brain.OWNER.lower():
        raise HTTPException(400, "Pick a different name")
    try:
        u = store.add_family(name, body.pin)
    except ValueError as e:
        raise HTTPException(409, str(e))
    store.uset(u["id"], "lang", body.lang)
    return u


@app.delete("/api/family/{uid}")
def family_remove(uid: int, user: dict = Depends(owner_only)):
    need_db()
    store.remove_family(uid)
    return {"ok": True}


# ------------------------------------------------------------------ memory: notes and conversation

class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@app.get("/api/notes")
def notes_list(user: dict = Depends(current_user)):
    need_db()
    return {"notes": store.notes(user["id"])}


@app.post("/api/notes")
def notes_add(body: NoteIn, user: dict = Depends(current_user)):
    need_db()
    store.add_note(user["id"], body.text.strip())
    return {"notes": store.notes(user["id"])}


@app.delete("/api/notes/{nid}")
def notes_delete(nid: int, user: dict = Depends(current_user)):
    need_db()
    store.delete_note(user["id"], nid)
    return {"notes": store.notes(user["id"])}


@app.get("/api/history")
def history_get(user: dict = Depends(current_user)):
    need_db()
    return {"history": store.history(user["id"], 20)}


@app.delete("/api/history")
def history_clear(user: dict = Depends(current_user)):
    need_db()
    store.clear_history(user["id"])
    return {"ok": True}


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=6000)


class ChatIn(BaseModel):
    messages: list[Turn] = Field(min_length=1, max_length=40)
    notes: list[str] = Field(default_factory=list, max_length=100)  # used only when the database is off
    lang: str = "en-IN"


@app.post("/api/chat")
async def chat(body: ChatIn, user: dict = Depends(current_user)):
    day = time.strftime("%Y-%m-%d")
    if _usage[day] >= DAILY_LIMIT:
        return JSONResponse({"detail": f"Daily limit of {DAILY_LIMIT} replies reached."}, status_code=429)
    _usage[day] += 1
    uid, family = user["id"], user["role"] == "family"
    history = [t.model_dump() for t in body.messages]
    saved = await run_in_threadpool(_quiet, store.notes, uid, default=None)
    notes = [n["text"] for n in saved] if saved is not None else [n[:300] for n in body.notes]
    if history[-1]["role"] == "user":
        await run_in_threadpool(_quiet, store.add_message, uid, "user", history[-1]["content"])

    async def events():
        reply = []
        async for ev in brain.respond(history, notes, body.lang, who=user["name"], family=family):
            if ev["type"] == "delta":
                reply.append(ev["text"])
            elif ev["type"] == "action" and ev["name"] == "remember" and saved is not None:
                await run_in_threadpool(_quiet, store.add_note, uid, ev["arg"][:300])
                ev = {**ev, "saved": True}
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        text = "".join(reply).strip()
        if text:
            await run_in_threadpool(_quiet, store.add_message, uid, "assistant", text)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ Kavach (scam shield)

class KavachIn(BaseModel):
    text: str = Field(default="", max_length=8000)
    image: str | None = Field(default=None, max_length=8_000_000)  # data:image/...;base64,...
    share_id: str | None = None
    lang: str = "hinglish"


_shared: dict[str, tuple[float, dict]] = {}  # things shared from other apps, kept 10 minutes


def _alert_owner(user: dict, v: dict) -> None:
    """Family member got a risky message: log it (verdict only, never the message) and ping the owner."""
    if "risk" not in v or (user["role"] == "family" and not care.consented(user["id"])):
        return  # nothing is shared from a family member's phone until they agree
    store.log_kavach(user["id"], v["risk"], v.get("scam_type") or "", v.get("headline") or "")
    if user["role"] == "family" and v["risk"] in ("high", "suspicious") and care.consented(user["id"]):
        v["owner_told"] = True
        label = "HIGH RISK" if v["risk"] == "high" else "Suspicious"
        push.send_to_owner(f"Kavach: {user['name']} got a {label.lower()} message",
                           f"{v.get('scam_type') or 'Possible scam'}. {v.get('headline') or ''}"[:180])


@app.post("/api/kavach")
async def kavach_check(body: KavachIn, user: dict = Depends(current_user)):
    text, image = body.text, body.image
    if body.share_id:
        item = _shared.pop(body.share_id, None)
        if not item or time.time() - item[0] > 600:
            raise HTTPException(404, "That shared item expired. Share it again.")
        text, image = item[1]["text"], item[1]["image"]
    if image and not image.startswith("data:image/"):
        raise HTTPException(400, "Only images can be checked.")
    v = await kavach.check(text=text, image=image, lang=body.lang)
    await run_in_threadpool(_quiet, _alert_owner, user, v)
    return v


@app.post("/share")
async def share_target(title: str = Form(default=""), text: str = Form(default=""), url: str = Form(default=""),
                       media: list[UploadFile] | None = File(default=None)):
    """Android 'Share to SAARTHI' lands here (installed app only). We hold it briefly and open the console."""
    image = None
    for f in media or []:
        if (f.content_type or "").startswith("image/"):
            raw = await f.read(6_000_000)
            image = f"data:{f.content_type};base64," + base64.b64encode(raw).decode()
            break
    for k, (t, _) in list(_shared.items()):
        if time.time() - t > 600:
            _shared.pop(k, None)
    sid = secrets.token_urlsafe(12)
    _shared[sid] = (time.time(), {"text": "\n".join(x for x in (title, text, url) if x)[:8000], "image": image})
    return RedirectResponse(f"/?kavach={sid}", status_code=303)


# ------------------------------------------------------------------ alerts for the owner

@app.get("/api/alerts")
def alerts(all: bool = False, user: dict = Depends(owner_only)):
    need_db()
    return {"alerts": store.family_alerts(unseen_only=not all)}


class SeenIn(BaseModel):
    ids: list[int] = Field(max_length=50)


@app.post("/api/alerts/seen")
def alerts_seen(body: SeenIn, user: dict = Depends(owner_only)):
    need_db()
    store.mark_seen(body.ids)
    return {"ok": True}


@app.get("/api/push/key")
def push_key():
    return {"key": push.public_key()}


class SubIn(BaseModel):
    subscription: dict


@app.post("/api/push/subscribe")
def push_subscribe(body: SubIn, user: dict = Depends(current_user)):
    need_db()
    sub = body.subscription
    endpoint = str(sub.get("endpoint", ""))
    if not endpoint.startswith("https://") or "keys" not in sub:
        raise HTTPException(400, "That isn't a push subscription")
    store.save_push(user["id"], endpoint, json.dumps(sub))
    return {"ok": True}


@app.post("/api/push/test")
def push_test(user: dict = Depends(current_user)):
    need_db()
    if user["role"] == "owner":
        n = push.send_to_owner("SAARTHI alerts are on", "Kavach will tell you here when family gets a risky message.")
    else:
        msg = {"or-IN": "ଏବେ SAARTHI ଆପଣଙ୍କୁ ଔଷଧ ସମୟରେ ମନେ ପକାଇବ।", "hi-IN": "अब SAARTHI आपको दवाई के समय याद दिलाएगा।",
               "hinglish": "Ab SAARTHI aapko dawai ke time yaad dilayega.", "en-IN": "SAARTHI will now remind you at medicine time."}
        n = push.send_to_user(user["id"], "SAARTHI", msg[care.lang_of(user["id"])])
    return {"sent": n}


# ------------------------------------------------------------------ SAARTHI Ghar: care loop

def _cron_key() -> str:
    k = os.getenv("CRON_SECRET", "") or store.setting("cron_key")
    if not k:
        k = secrets.token_urlsafe(18)
        store.set_setting("cron_key", k)
    return k


def _clock_status() -> dict:
    last = int(store.setting("cron_last") or 0)
    return {"key": _cron_key(), "last": last, "ok": time.time() - last < 15 * 60}


BRIEF_AT = os.getenv("BRIEF_AT", "07:00")


async def _morning_brief() -> bool:
    """Once a day at BRIEF_AT (IST): the brief goes to your phone (notification) and Telegram (full text)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    h, m = map(int, BRIEF_AT.split(":"))
    due = now.replace(hour=h, minute=m, second=0, microsecond=0)
    day = now.date().isoformat()
    if now < due or (now - due).total_seconds() > 3 * 3600 or store.setting("brief_sent") == day:
        return False
    store.set_setting("brief_sent", day)
    owner = {**store.owner(brain.OWNER), "role": "owner"}
    b = await life.brief(owner, store.uget(owner["id"], "lang") or "hinglish")
    push._send(store.push_targets("owner"), {"title": "Good morning · your SAARTHI brief", "body": b["text"][:220],
                                             "url": "/?brief=1", "tag": "brief"})
    tg.to_owner(f"☀️ <b>Morning brief</b>\n{tg.esc(b['text'])}")
    return True


@app.api_route("/api/cron", methods=["GET", "POST"])
async def cron(key: str = ""):
    """Called every 5 minutes by a free scheduler (cron-job.org). Also keeps the free Render service awake."""
    need_db()
    if not hmac.compare_digest(key.encode(), _cron_key().encode()):
        raise HTTPException(403, "Wrong key")
    store.set_setting("cron_last", str(int(time.time())))
    out = await run_in_threadpool(care.tick)
    try:
        out["trips"] = await run_in_threadpool(_trip_watch)
    except Exception as e:
        log.warning("trip watch failed: %s", e)
    try:
        out["brief"] = await _morning_brief()
    except Exception as e:
        log.warning("morning brief failed: %s", e)
    return out


class MedIn(BaseModel):
    user_id: int
    label: str = Field(min_length=1, max_length=60)
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@app.post("/api/care/meds")
def care_add(body: MedIn, user: dict = Depends(owner_only)):
    need_db()
    if not any(f["id"] == body.user_id for f in store.family()):
        raise HTTPException(404, "No such family member")
    store.add_med(body.user_id, " ".join(body.label.split()), body.at)
    return {"meds": store.meds(body.user_id)}


@app.delete("/api/care/meds/{mid}")
def care_remove(mid: int, user: dict = Depends(owner_only)):
    need_db()
    store.remove_med(mid)
    return {"ok": True}


class PhoneIn(BaseModel):
    phone: str = Field(pattern=r"^\+?[\d ]{10,15}$")


@app.post("/api/settings/phone")
def owner_phone(body: PhoneIn, user: dict = Depends(owner_only)):
    need_db()
    store.set_setting("owner_phone", body.phone.replace(" ", ""))
    return {"ok": True}


@app.get("/api/care/week")
def care_week(user: dict = Depends(owner_only)):
    need_db()
    return {"summary": care.summary(7)}


@app.get("/api/care/me")
def care_me(user: dict = Depends(current_user)):
    need_db()
    return {"today": care.today(user["id"]), "consent": care.consented(user["id"]), "lang": care.lang_of(user["id"])}


class ConsentIn(BaseModel):
    yes: bool


@app.post("/api/care/consent")
def care_consent(body: ConsentIn, user: dict = Depends(current_user)):
    need_db()
    store.uset(user["id"], "consent", str(int(time.time())) if body.yes else None)
    return {"consent": body.yes}


class LangIn(BaseModel):
    lang: str = Field(pattern="^(or-IN|hi-IN|hinglish|en-IN)$")


@app.post("/api/care/lang")
def care_lang(body: LangIn, user: dict = Depends(current_user)):
    need_db()
    store.uset(user["id"], "lang", body.lang)
    return {"ok": True}


class AnswerIn(BaseModel):
    token: str = Field(min_length=10, max_length=60)
    what: str = Field(pattern="^(taken|later)$")


@app.post("/api/care/answer")
def care_answer(body: AnswerIn):
    """Tapped on the notification itself; the one-time token in it is the permission."""
    need_db()
    return care.answer(body.token, body.what)


@app.post("/api/care/taken")
def care_taken(user: dict = Depends(current_user)):
    need_db()
    return care.taken_latest(user["id"])


@app.post("/api/care/unwell")
def care_unwell(user: dict = Depends(current_user)):
    need_db()
    if user["role"] != "family":
        raise HTTPException(400, "This button is for family members")
    return {"sent": care.unwell(user)}


# ------------------------------------------------------------------ Google: wizard, Kaagaz, Vachan, Brief

def _gerr(e: Exception):
    raise HTTPException(400 if isinstance(e, google_link.GoogleError) else 502, str(e)[:300])


@app.get("/api/google/status")
def google_status(user: dict = Depends(owner_only)):
    need_db()
    return {**google_link.status(), "scanned": int(store.setting("life_scanned") or 0)}


class GoogleCfgIn(BaseModel):
    client_id: str = Field(pattern=r"^[\w.-]+\.apps\.googleusercontent\.com$", max_length=200)
    client_secret: str = Field(min_length=10, max_length=200)


@app.post("/api/google/config")
def google_config(body: GoogleCfgIn, user: dict = Depends(owner_only)):
    need_db()
    google_link.save_config(body.client_id, body.client_secret)
    return google_link.status()


class GoogleStartIn(BaseModel):
    origin: str = Field(max_length=200)


@app.post("/api/google/start")
def google_start(body: GoogleStartIn, user: dict = Depends(owner_only)):
    need_db()
    o = body.origin.rstrip("/")
    if not (o.startswith("https://") or o.startswith("http://localhost") or o.startswith("http://127.0.0.1")):
        raise HTTPException(400, "Google needs an https address (or localhost)")
    try:
        return {"url": google_link.start(f"{o}/oauth/google/callback")}
    except Exception as e:
        _gerr(e)


@app.get("/oauth/google/callback")
async def google_callback(code: str = "", state: str = "", error: str = ""):
    """Google sends you back here after you allow access. Protected by the one-time `state` SAARTHI created."""
    if error:
        return RedirectResponse(f"/?google=error&why={error[:60]}", status_code=303)
    try:
        await google_link.finish(code, state)
    except Exception as e:
        log.warning("google connect failed: %s", e)
        return RedirectResponse("/?google=error&why=" + str(e)[:80].replace(" ", "+"), status_code=303)
    return RedirectResponse("/?google=connected", status_code=303)


@app.post("/api/google/disconnect")
async def google_disconnect(user: dict = Depends(owner_only)):
    need_db()
    await google_link.disconnect()
    return google_link.status()


@app.post("/api/life/scan")
async def life_scan(user: dict = Depends(owner_only)):
    need_db()
    try:
        r = await life.scan(user["id"])
    except Exception as e:
        _gerr(e)
    return {**r, "items": await run_in_threadpool(store.life, user["id"])}


@app.get("/api/life")
def life_list(user: dict = Depends(owner_only)):
    need_db()
    return {"items": store.life(user["id"]), "scanned": int(store.setting("life_scanned") or 0)}


class LifeIn(BaseModel):
    status: str = Field(pattern="^(open|done|dismissed)$")


@app.post("/api/life/{lid}")
def life_update(lid: int, body: LifeIn, user: dict = Depends(owner_only)):
    need_db()
    store.set_life(user["id"], lid, body.status)
    return {"items": store.life(user["id"])}


@app.post("/api/life/{lid}/calendar")
async def life_to_calendar(lid: int, user: dict = Depends(owner_only)):
    """Runs only when you press Add to calendar (SAARTHI never writes to Google on its own)."""
    need_db()
    it = await run_in_threadpool(store.get_life, user["id"], lid)
    if not it or not it["due"]:
        raise HTTPException(400, "This item has no due date")
    label = {"bill": "Pay", "renewal": "Renew", "promise_mine": "Promised", "promise_theirs": "Follow up"}.get(it["kind"], "Due")
    title = f"{label}: {it['title']}" + (f" ({it['amount']})" if it["amount"] else "")
    try:
        link = await google_link.add_event(title, it["due"], "Added by SAARTHI from your Gmail. Reminders 7, 3 and 1 days before.")
    except Exception as e:
        _gerr(e)
    return {"ok": True, "link": link}


@app.get("/api/calendar")
async def calendar_today(user: dict = Depends(owner_only)):
    need_db()
    if not google_link.status()["connected"]:
        return {"connected": False, "events": []}
    try:
        return {"connected": True, "events": await google_link.events(1)}
    except Exception as e:
        _gerr(e)


class BriefIn(BaseModel):
    lang: str = "hinglish"


@app.post("/api/brief")
async def brief(body: BriefIn, user: dict = Depends(current_user)):
    return await life.brief(user, body.lang)


# ------------------------------------------------------------------ RAASTA: routes and family trips

class Pt(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class SearchIn(BaseModel):
    q: str = Field(min_length=2, max_length=120)
    near: Pt | None = None


class Dest(Pt):
    name: str = Field(max_length=120)


class RouteIn(BaseModel):
    frm: Pt = Field(alias="from")
    to: Dest
    mode: str = Field(default="drive", pattern="^(drive|bike|walk)$")


def _sharing(user: dict) -> bool:
    return user["role"] == "family" and care.consented(user["id"])


def _mins(s: float) -> str:
    m = max(1, round(s / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min"


@app.post("/api/raasta/search")
async def raasta_search(body: SearchIn, user: dict = Depends(current_user)):
    near = body.near
    home = await run_in_threadpool(_quiet, store.uget, user["id"], "home")
    places = []
    if home and body.q.strip().lower() in ("ghar", "home", "ghara", "ଘର", "घर", "my home"):
        h = json.loads(home)
        places.append({"name": "Home", "where": "Saved home", "lat": h["lat"], "lng": h["lng"]})
    places += await raasta.search(body.q, near.lat if near else None, near.lng if near else None)
    return {"places": places}


@app.post("/api/raasta/route")
async def raasta_route(body: RouteIn, user: dict = Depends(current_user)):
    try:
        r = await raasta.route((body.frm.lat, body.frm.lng), (body.to.lat, body.to.lng), body.mode)
    except raasta.RaastaError as e:
        raise HTTPException(404, str(e))
    except httpx.HTTPError:
        raise HTTPException(502, "The route service didn't answer. Try again in a moment.")
    if body.mode in ("drive", "bike"):
        r["fare"] = await run_in_threadpool(_quiet, raasta.fare, r["distance"] / 1000, default=None)
    r["google"] = (f"https://www.google.com/maps/dir/?api=1&origin={body.frm.lat},{body.frm.lng}&destination="
                   f"{body.to.lat},{body.to.lng}&travelmode={'walking' if body.mode == 'walk' else 'two-wheeler' if body.mode == 'bike' else 'driving'}")
    return r


class TripIn(BaseModel):
    dest: Dest
    mode: str = Field(default="drive", pattern="^(drive|bike|walk)$")
    distance: float = Field(ge=0)
    duration: float = Field(ge=0)


@app.post("/api/raasta/trip")
def raasta_trip(body: TripIn, user: dict = Depends(current_user)):
    need_db()
    t = raasta.start_trip(user["id"], body.dest.model_dump(), body.mode, body.distance, body.duration)
    if _sharing(user):
        how = {"drive": "by car", "bike": "on two-wheeler", "walk": "on foot"}[body.mode]
        push.send_to_owner(f"{user['name']} is heading to {body.dest.name}",
                           f"{how} · {body.distance / 1000:.1f} km · about {_mins(body.duration)}. You'll hear when they reach.",
                           url=f"/?watch={t['id']}")
    return {"id": t["id"], "shared": _sharing(user)}


class PingIn(Pt):
    speed: float | None = None
    remaining: float | None = None
    eta: float | None = None


def _my_trip(tid: str, user: dict) -> dict:
    t = raasta.trip(tid)
    if not t or t["user_id"] != user["id"]:
        raise HTTPException(404, "No such trip")
    return t


@app.post("/api/raasta/trip/{tid}/ping")
def raasta_ping(tid: str, body: PingIn, user: dict = Depends(current_user)):
    need_db()
    _my_trip(tid, user)
    t = raasta.ping(tid, body.lat, body.lng, body.speed, body.remaining, body.eta)
    return {"status": t.get("status")}


class EndIn(BaseModel):
    arrived: bool = False


@app.post("/api/raasta/trip/{tid}/end")
def raasta_end(tid: str, body: EndIn, user: dict = Depends(current_user)):
    need_db()
    t = _my_trip(tid, user)
    if t["status"] == "active":
        raasta.finish(tid, "arrived" if body.arrived else "ended")
        if _sharing(user) and body.arrived:
            push.send_to_owner(f"{user['name']} reached {t['dest']} ✓",
                               f"Arrived safely after {_mins(time.time() - t['started'])}.", url="/?alerts=1")
    return {"ok": True}


@app.post("/api/raasta/lost")
def raasta_lost(body: Pt, user: dict = Depends(current_user)):
    """The big 'I'm lost' button: sends the owner a map link to exactly where they are."""
    need_db()
    if user["role"] != "family":
        return {"sent": 0, "link": raasta.maps_link(body.lat, body.lng)}
    if not care.consented(user["id"]):
        raise HTTPException(403, "consent")
    n = push.send_to_owner(f"{user['name']} needs help finding the way",
                           f"Tap to see where {user['name']} is: {raasta.maps_link(body.lat, body.lng)}",
                           url=raasta.maps_link(body.lat, body.lng))
    return {"sent": n}


@app.get("/api/raasta/live")
def raasta_live(user: dict = Depends(owner_only)):
    need_db()
    out = []
    for t in raasta.active("family"):
        if not care.consented(t["user_id"]):
            continue
        out.append({k: t[k] for k in ("id", "name", "dest", "dest_lat", "dest_lng", "mode", "lat", "lng", "speed",
                                       "remaining", "eta", "started", "updated")})
    return {"trips": out}


def _trip_watch() -> dict:
    """From the reminder clock: notice a family trip that went silent or stopped moving."""
    now, out = time.time(), {"silent": 0, "stuck": 0, "closed": 0}
    for t in raasta.active():
        if now - t["started"] > 6 * 3600:
            raasta.finish(t["id"], "ended"); out["closed"] += 1
            continue
        if t["role"] != "family" or not care.consented(t["user_id"]):
            continue
        last = f" Last seen: {raasta.maps_link(t['lat'], t['lng'])}" if t["lat"] is not None else ""
        if now - t["updated"] > 30 * 60 and raasta.flag(t["id"], "silent"):
            push.send_to_owner(f"No signal from {t['name']}'s trip", f"Heading to {t['dest']}; nothing for 30 minutes.{last}")
            out["silent"] += 1
        elif now - t["moved_at"] > 25 * 60 and (t["remaining"] or 9999) > 250 and raasta.flag(t["id"], "stuck"):
            push.send_to_owner(f"{t['name']} hasn't moved for 25 minutes",
                               f"Still {(t['remaining'] or 0) / 1000:.1f} km from {t['dest']}.{last}")
            out["stuck"] += 1
    return out


@app.post("/api/raasta/home")
def raasta_home(body: Pt, user: dict = Depends(current_user)):
    need_db()
    store.uset(user["id"], "home", json.dumps({"lat": body.lat, "lng": body.lng}))
    return {"ok": True}


@app.get("/api/raasta/settings")
def raasta_settings(user: dict = Depends(owner_only)):
    need_db()
    return {"ors": bool(raasta.ors_key()), "fare": (store.setting("fare_rates") or "15,22,40")}


class RaastaCfgIn(BaseModel):
    ors_key: str | None = Field(default=None, max_length=300)
    fare: str | None = Field(default=None, pattern=r"^\d{1,3}(\.\d)?,\d{1,3}(\.\d)?,\d{1,4}$")


@app.post("/api/raasta/settings")
def raasta_set(body: RaastaCfgIn, user: dict = Depends(owner_only)):
    need_db()
    if body.ors_key is not None:
        raasta.save_key(body.ors_key or None)
    if body.fare:
        store.set_setting("fare_rates", body.fare)
    return raasta_settings(user)


# ------------------------------------------------------------------ Telegram

class TgSetupIn(BaseModel):
    token: str = Field(pattern=r"^\d{5,15}:[\w-]{30,60}$")
    origin: str = Field(max_length=200)


@app.get("/api/telegram")
def tg_status(user: dict = Depends(owner_only)):
    need_db()
    people = [{"id": u["id"], "name": u["name"], "role": u["role"], "linked": bool(tg.chat_of(u["id"]))}
              for u in [{**store.owner(brain.OWNER), "role": "owner"}] + [{**f, "role": "family"} for f in store.family()]]
    return {**tg.status(), "people": people}


@app.post("/api/telegram/setup")
def tg_setup(body: TgSetupIn, user: dict = Depends(owner_only)):
    need_db()
    if not body.origin.startswith("https://"):
        raise HTTPException(400, "Telegram needs SAARTHI's https address (your Render link), not localhost")
    try:
        return tg.setup(body.token, body.origin)
    except ValueError as e:
        raise HTTPException(400, str(e))


class TgLinkIn(BaseModel):
    user_id: int


@app.post("/api/telegram/link")
def tg_link(body: TgLinkIn, user: dict = Depends(owner_only)):
    need_db()
    if not tg.conf():
        raise HTTPException(400, "Connect the bot first")
    return {"url": tg.link_url(body.user_id)}


@app.post("/api/telegram/unlink")
def tg_unlink(body: TgLinkIn, user: dict = Depends(owner_only)):
    need_db()
    tg.unlink(body.user_id)
    return {"ok": True}


@app.post("/api/telegram/disconnect")
def tg_disconnect(user: dict = Depends(owner_only)):
    need_db()
    tg.disconnect()
    return tg.status()


@app.post("/tg/{path}")
async def tg_webhook(path: str, request: Request, background: BackgroundTasks,
                     x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    """Telegram delivers messages here. Both the secret path and Telegram's secret header must match."""
    c = tg.conf() if DB["ok"] else None
    if not c or not hmac.compare_digest(path, c["path"]) or not hmac.compare_digest(x_telegram_bot_api_secret_token or "", c["header"]):
        raise HTTPException(404)
    background.add_task(tg_handle, await request.json())
    return {"ok": True}


TG_HELP = ("I'm SAARTHI. Here's what I can do on Telegram:\n"
           "• Talk to me, or send a <b>voice note</b> (Hinglish, Hindi, English)\n"
           "• <b>Forward</b> any doubtful message, or send a <b>screenshot</b>: Kavach checks it for scams\n"
           "• /brief: your brief  • /bills: bills, renewals, promises")


def _tg_lang(user: dict) -> str:
    return care.lang_of(user["id"]) if user["role"] == "family" else (store.uget(user["id"], "lang") or "hinglish")


async def tg_handle(update: dict) -> None:
    try:
        await _tg_handle(update)
    except Exception as e:
        log.exception("telegram update failed: %s", e)


async def _tg_handle(update: dict) -> None:
    cq = update.get("callback_query")
    if cq:
        kind, _, rest = (cq.get("data") or "").partition(":")
        if kind == "care":
            what, _, token = rest.partition(":")
            r = await run_in_threadpool(care.answer, token, what)
            await run_in_threadpool(tg.call, "answerCallbackQuery", callback_query_id=cq["id"],
                                    text="✓" if r.get("ok") else "This reminder has expired")
            m = cq.get("message") or {}
            if m:
                await run_in_threadpool(tg.call, "editMessageReplyMarkup", chat_id=m["chat"]["id"], message_id=m["message_id"],
                                        reply_markup={"inline_keyboard": []})
                if r.get("ok") and what == "taken":
                    await run_in_threadpool(tg.say, m["chat"]["id"], f"✓ {tg.esc(r.get('label', ''))}")
        return
    msg = update.get("message") or {}
    chat = (msg.get("chat") or {})
    if chat.get("type") != "private":
        return
    cid = chat["id"]
    text = (msg.get("text") or msg.get("caption") or "").strip()
    reply = lambda t, b=None: run_in_threadpool(tg.say, cid, t, b)  # noqa: E731

    if text.startswith("/start"):
        code = text.partition(" ")[2].strip()
        uid = await run_in_threadpool(tg.redeem, code, cid) if code else None
        if not uid:
            u = await run_in_threadpool(tg.user_for_chat, cid)
            await reply(f"Namaste {tg.esc(u['name'])}! " + TG_HELP if u else
                        f"This is a private assistant. Ask {tg.esc(brain.OWNER)} for your personal link.")
            return
        u = await run_in_threadpool(lambda: store.q("SELECT name FROM users WHERE id = ?", (uid,), one=True))
        await reply(f"✓ Linked. Namaste {tg.esc(u['name'])}!\n\n" + TG_HELP)
        return
    user = await run_in_threadpool(tg.user_for_chat, cid)
    if not user:
        await reply(f"This is a private assistant. Ask {tg.esc(brain.OWNER)} for your personal link.")
        return
    lang = await run_in_threadpool(_tg_lang, user)
    await run_in_threadpool(tg.call, "sendChatAction", chat_id=cid, action="typing")

    # voice note -> text
    vfile = (msg.get("voice") or msg.get("audio") or {}).get("file_id")
    if vfile:
        raw = await run_in_threadpool(tg.download, vfile)
        try:
            text = await ears.transcribe(raw, "voice.ogg", "audio/ogg", lang if lang != "or-IN" else "hinglish") if raw else ""
        except Exception as e:
            log.warning("voice note failed: %s", e)
            text = ""
        if not text:
            await reply("Sorry, I couldn't hear that clearly. Try again, or type it.")
            return
        await reply(f"🎙 <i>{tg.esc(text)}</i>")

    # screenshot -> Kavach
    if msg.get("photo"):
        raw = await run_in_threadpool(tg.download, msg["photo"][-1]["file_id"])
        image = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
        v = await kavach.check(text=text, image=image, lang=lang)
        await run_in_threadpool(_quiet, _alert_owner, user, v)
        await reply(tg.verdict_text(v))
        return

    forwarded = bool(msg.get("forward_origin") or msg.get("forward_date"))
    low = text.lower()
    if forwarded or low.startswith("kavach ") or low.startswith("/kavach "):
        body = text if forwarded else text.split(" ", 1)[1]
        v = await kavach.check(text=body, image=None, lang=lang)
        await run_in_threadpool(_quiet, _alert_owner, user, v)
        await reply(tg.verdict_text(v))
        return
    if low in ("/kavach", "kavach"):
        await reply("🛡 Forward me the doubtful message (long-press → Forward → SAARTHI), or send a screenshot.")
        return
    if low in ("/help", "help"):
        await reply(TG_HELP)
        return
    if low in ("/brief", "brief", "brief me"):
        b = await life.brief(user, lang)
        await reply(f"☀️ {tg.esc(b['text'])}")
        return
    if low in ("/bills", "bills"):
        if user["role"] != "owner":
            await reply("That list is only for " + tg.esc(brain.OWNER) + ".")
            return
        items = await run_in_threadpool(store.life, user["id"])
        lines = [f"• {tg.esc(i['title'])}{' · ' + tg.esc(i['amount']) if i['amount'] else ''}{' · due ' + i['due'] if i['due'] else ''}" for i in items[:15]]
        await reply("<b>Kaagaz &amp; Vachan</b>\n" + ("\n".join(lines) if lines else "Nothing open. Scan Gmail from the console."))
        return
    if not text:
        await reply(TG_HELP)
        return

    # a normal chat turn, with the same memory as the console
    day = time.strftime("%Y-%m-%d")
    if _usage[day] >= DAILY_LIMIT:
        await reply("Daily limit reached. Try again tomorrow.")
        return
    _usage[day] += 1
    uid, family = user["id"], user["role"] == "family"
    hist = (await run_in_threadpool(_quiet, store.history, uid, 20, default=[])) or []
    hist = hist + [{"role": "user", "content": text[:6000]}]
    saved = await run_in_threadpool(_quiet, store.notes, uid, default=[]) or []
    await run_in_threadpool(_quiet, store.add_message, uid, "user", text[:6000])
    out, extra = [], []
    async for ev in brain.respond(hist, [n["text"] for n in saved], lang, who=user["name"], family=family):
        if ev["type"] == "delta":
            out.append(ev["text"])
        elif ev["type"] == "action":
            if ev["name"] == "remember":
                await run_in_threadpool(_quiet, store.add_note, uid, ev["arg"][:300])
                extra.append("📝 Saved to memory")
            elif ev["name"] == "open":
                extra.append(f"🔗 {tg.esc(ev['arg'])}")
            elif ev["name"] == "search":
                from urllib.parse import quote_plus
                extra.append(f"🔎 https://www.google.com/search?q={quote_plus(ev['arg'])}")
        elif ev["type"] == "error":
            out.append("\n(" + ev["message"][:200] + ")")
    answer = "".join(out).strip()
    if answer:
        await run_in_threadpool(_quiet, store.add_message, uid, "assistant", answer)
    await reply("\n".join([tg.esc(answer) or "…"] + extra))


# ------------------------------------------------------------------ app install bits

@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "SAARTHI", "short_name": "SAARTHI", "start_url": "/", "display": "standalone",
        "background_color": "#03060C", "theme_color": "#03060C",
        "description": "Babrit's personal assistant and family scam shield",
        "icons": [{"src": "/assets/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/assets/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
        "share_target": {"action": "/share", "method": "POST", "enctype": "multipart/form-data",
                         "params": {"title": "title", "text": "text", "url": "url",
                                    "files": [{"name": "media", "accept": ["image/*"]}]}},
    }, media_type="application/manifest+json")


SW = """
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
// map tiles, fonts and the map library: cache-first, so a trip prepared online keeps working offline
self.addEventListener('fetch', e => {
  const h = new URL(e.request.url).hostname;
  if (h !== 'tiles.openfreemap.org' && h !== 'unpkg.com') return;
  e.respondWith(caches.open('raasta-tiles').then(c => c.match(e.request).then(hit => hit || fetch(e.request).then(r => {
    if (r.ok || r.type === 'opaque') c.put(e.request, r.clone());
    return r;
  }))));
});
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (_) { d = { title: 'SAARTHI', body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'SAARTHI', {
    body: d.body || '', icon: '/assets/icon-192.png', badge: '/assets/icon-192.png',
    tag: d.tag || 'kavach', renotify: true, requireInteraction: true, vibrate: [200, 100, 200],
    actions: d.actions || [], data: Object.assign({ url: d.url || '/' }, d.data || {})
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const nd = e.notification.data || {};
  if (nd.care && (e.action === 'taken' || e.action === 'later')) { // answered right on the notification
    e.waitUntil(fetch('/api/care/answer', { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ token: nd.care, what: e.action }) }));
    return;
  }
  const url = nd.url || '/';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    for (const c of list) { if ('focus' in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
"""


@app.get("/sw.js")
def service_worker():
    # No caching (always fresh); it only makes the app installable and shows Kavach alerts.
    return Response(SW, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ voice

@app.post("/api/listen")
async def listen(audio: UploadFile = File(...), lang: str = Form(default="hinglish"), user: dict = Depends(current_user)):
    """A voice clip from the console's mic -> text, via Whisper on Groq."""
    if not ears.available():
        raise HTTPException(503, "Whisper listening isn't set up (needs GROQ_API_KEY)")
    raw = await audio.read(10_000_000)
    if len(raw) < 800:
        return {"text": ""}
    ctype = (audio.content_type or "audio/webm").split(";")[0]
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav",
           "audio/x-m4a": "m4a", "audio/aac": "m4a"}.get(ctype, "webm")
    try:
        text = await ears.transcribe(raw, f"clip.{ext}", ctype, lang)
    except Exception as e:  # the console falls back to the browser's own listening
        raise HTTPException(502, f"Listening failed: {e}")
    return {"text": text}


class SpeakIn(BaseModel):
    text: str = Field(max_length=800)
    voice: str = "en-IN-PrabhatNeural"


@app.get("/api/voices")
def voices():
    return {"provider": voice.PROVIDER, "voices": voice.VOICES}


@app.post("/api/speak")
async def speak(body: SpeakIn, user: dict = Depends(current_user)):
    try:
        audio = await voice.speak(body.text, body.voice)
    except Exception as e:  # the console falls back to the browser's own voice
        raise HTTPException(502, f"Voice unavailable: {e}")
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
