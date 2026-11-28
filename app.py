"""SAARTHI server: serves the console and its brain.

Run locally:   uvicorn app:app --reload   (see run.ps1 on Windows)
Environment:   see .env.example
"""

from __future__ import annotations

import base64
import hmac
import secrets
import json
import os
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import brain  # noqa: E402
import kavach  # noqa: E402
import voice  # noqa: E402

HERE = Path(__file__).resolve().parent
PASSCODE = os.getenv("SAARTHI_PASSCODE", "")
DAILY_LIMIT = int(os.getenv("CHAT_LIMIT_PER_DAY", "300"))

app = FastAPI(title="SAARTHI", docs_url=None, redoc_url=None)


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


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=6000)


class ChatIn(BaseModel):
    messages: list[Turn] = Field(min_length=1, max_length=40)
    notes: list[str] = Field(default_factory=list, max_length=100)
    lang: str = "en-IN"


def _check_key(request: Request, key: str | None) -> None:
    """Personal assistant: only someone with the passcode may use the brain (and the API credit)."""
    if not PASSCODE:
        return
    ip = request.client.host if request.client else "?"
    recent = [t for t in _fails[ip] if time.time() - t < 600]
    _fails[ip] = recent
    if len(recent) >= 8:
        raise HTTPException(429, "Too many wrong passcodes. Wait 10 minutes.")
    if not key or not hmac.compare_digest(key.encode(), PASSCODE.encode()):
        _fails[ip].append(time.time())
        raise HTTPException(401, "Passcode needed")


@app.get("/")
def index():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"brain": brain.has_brain(), "mock": brain.MOCK,
            "locked": bool(PASSCODE), "owner": brain.OWNER}


@app.post("/api/unlock")
def unlock(request: Request, x_saarthi_key: str | None = Header(default=None)):
    _check_key(request, x_saarthi_key)
    return {"ok": True}


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request, x_saarthi_key: str | None = Header(default=None)):
    _check_key(request, x_saarthi_key)
    day = time.strftime("%Y-%m-%d")
    if _usage[day] >= DAILY_LIMIT:
        return JSONResponse({"detail": f"Daily limit of {DAILY_LIMIT} replies reached."}, status_code=429)
    _usage[day] += 1
    history = [t.model_dump() for t in body.messages]
    notes = [n[:300] for n in body.notes]

    async def events():
        async for ev in brain.respond(history, notes, body.lang):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ Kavach (scam shield)

class KavachIn(BaseModel):
    text: str = Field(default="", max_length=8000)
    image: str | None = Field(default=None, max_length=8_000_000)  # data:image/...;base64,...
    share_id: str | None = None
    lang: str = "hinglish"


_shared: dict[str, tuple[float, dict]] = {}  # things shared from other apps, kept 10 minutes


@app.post("/api/kavach")
async def kavach_check(body: KavachIn, request: Request, x_saarthi_key: str | None = Header(default=None)):
    _check_key(request, x_saarthi_key)
    text, image = body.text, body.image
    if body.share_id:
        item = _shared.pop(body.share_id, None)
        if not item or time.time() - item[0] > 600:
            raise HTTPException(404, "That shared item expired. Share it again.")
        text, image = item[1]["text"], item[1]["image"]
    if image and not image.startswith("data:image/"):
        raise HTTPException(400, "Only images can be checked.")
    return await kavach.check(text=text, image=image, lang=body.lang)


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


@app.get("/sw.js")
def service_worker():
    # Minimal worker so Android offers "Install app"; it doesn't cache anything (always fresh).
    js = "self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>self.clients.claim());self.addEventListener('fetch',()=>{});"
    return Response(js, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ voice

class SpeakIn(BaseModel):
    text: str = Field(max_length=800)
    voice: str = "en-IN-PrabhatNeural"


@app.get("/api/voices")
def voices():
    return {"provider": voice.PROVIDER, "voices": voice.VOICES}


@app.post("/api/speak")
async def speak(body: SpeakIn, request: Request, x_saarthi_key: str | None = Header(default=None)):
    _check_key(request, x_saarthi_key)
    try:
        audio = await voice.speak(body.text, body.voice)
    except Exception as e:  # the console falls back to the browser's own voice
        raise HTTPException(502, f"Voice unavailable: {e}")
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
