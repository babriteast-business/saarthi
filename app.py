"""SAARTHI server: serves the console and its brain.

Run locally:   uvicorn app:app --reload   (see run.ps1 on Windows)
Environment:   see .env.example
"""

from __future__ import annotations

import hmac
import json
import os
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Header, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import brain  # noqa: E402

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
    return {"brain": bool(brain.API_KEY) or brain.MOCK, "mock": brain.MOCK,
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
