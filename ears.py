"""SAARTHI's ears: Whisper on Groq turns a short voice clip into text.

Better than the browser's own listening for Hinglish (mixed Hindi + English), works the same on every
phone and browser, and lets the console use the microphone for the live wheel at the same time.
Free on Groq (about 2,000 clips a day). Odia isn't a Whisper language, so Odia keeps the browser's listening.
"""

from __future__ import annotations

import os
import re

import httpx

GROQ_KEY = os.getenv("GROQ_API_KEY", "")
MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")
URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MOCK = os.getenv("MOCK_LLM", "0") == "1"

# A short example in the style we want steers Whisper's spelling and script (max 224 tokens).
PROMPTS = {
    "hinglish": "Haan SAARTHI, aaj Bhubaneswar ka weather batao. Kal subah 7 baje meeting hai, yaad dila dena. "
                "Mummy ko call karna hai. Theek hai, thank you.",
    "en-IN": "Hello SAARTHI, what's the weather in Bhubaneswar today? Remind me about tomorrow's meeting.",
    "hi-IN": "नमस्ते सारथी, आज भुवनेश्वर का मौसम कैसा है? कल सुबह की मीटिंग याद दिला देना।",
}
LANG = {"hinglish": None, "en-IN": "en", "hi-IN": "hi"}
URDU = re.compile(r"[؀-ۿ]")
# What Whisper "hears" in silence or noise; never treat these as a request.
GHOSTS = {"thank you.", "thanks for watching!", "thank you for watching.", "you", "bye.", ".", "subtitles by the amara.org community",
          "please subscribe.", "धन्यवाद।", "शुक्रिया।"}


class EarsError(Exception):
    pass


def available() -> bool:
    return bool(GROQ_KEY) or MOCK


async def _ask(audio: bytes, filename: str, ctype: str, lang: str, force: str | None) -> dict:
    data = {"model": MODEL, "response_format": "verbose_json", "temperature": "0"}
    language = force or LANG.get(lang)
    if language:
        data["language"] = language
    prompt = PROMPTS.get(lang) if not force else PROMPTS["hi-IN"]
    if prompt:
        data["prompt"] = prompt
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(URL, headers={"Authorization": f"Bearer {GROQ_KEY}"}, data=data,
                         files={"file": (filename, audio, ctype)})
    if r.status_code != 200:
        raise EarsError(f"Whisper HTTP {r.status_code}: {r.text[:160]}")
    return r.json()


def _clean(j: dict) -> str:
    segs = j.get("segments") or []
    if segs:  # drop pieces Whisper itself thinks were silence
        kept = [s["text"] for s in segs if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.8)]
        text = " ".join(t.strip() for t in kept)
    else:
        text = j.get("text", "")
    text = " ".join(text.split())
    return "" if text.lower() in GHOSTS else text


async def transcribe(audio: bytes, filename: str, ctype: str, lang: str) -> str:
    if MOCK and not GROQ_KEY:
        return "MOCK: aaj ka weather batao"
    if not GROQ_KEY:
        raise EarsError("GROQ_API_KEY is not set")
    text = _clean(await _ask(audio, filename, ctype, lang, None))
    if lang == "hinglish" and URDU.search(text):  # mixed Hindi sometimes comes back in Urdu script
        text = _clean(await _ask(audio, filename, ctype, lang, "hi"))
    return text
