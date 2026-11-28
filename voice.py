"""SAARTHI's voice: natural Microsoft neural voices, made on the server so they sound the same
in every browser and on every device.

Two ways to reach the same voices:
- "azure" (official): set AZURE_SPEECH_KEY + AZURE_SPEECH_REGION. Free tier = 0.5 million characters/month.
- "edge" (no key, default): the free read-aloud service the Edge browser uses, via the edge-tts library.
  It's unofficial: fine for personal testing, but switch to Azure before sharing SAARTHI with others.
"""

from __future__ import annotations

import hashlib
import os
from collections import OrderedDict
from xml.sax.saxutils import escape

import httpx

AZURE_KEY = os.getenv("AZURE_SPEECH_KEY", "")
AZURE_REGION = os.getenv("AZURE_SPEECH_REGION", "centralindia")
PROVIDER = os.getenv("TTS_PROVIDER", "azure" if AZURE_KEY else "edge")

# Male voices first: SAARTHI's own voice is a calm Indian male, speaking Hinglish.
VOICES = [
    {"id": "en-IN-PrabhatNeural", "name": "Prabhat", "gender": "male", "use": "Hinglish & English"},
    {"id": "hi-IN-MadhurNeural", "name": "Madhur", "gender": "male", "use": "Hindi"},
    {"id": "or-IN-SukantNeural", "name": "Sukant", "gender": "male", "use": "Odia"},
    {"id": "en-IN-NeerjaNeural", "name": "Neerja", "gender": "female", "use": "Hinglish & English"},
    {"id": "hi-IN-SwaraNeural", "name": "Swara", "gender": "female", "use": "Hindi"},
    {"id": "or-IN-SubhasiniNeural", "name": "Subhasini", "gender": "female", "use": "Odia"},
]
IDS = {v["id"] for v in VOICES}
_cache: OrderedDict[str, bytes] = OrderedDict()  # repeated phrases ("Namaste Babrit…") come back instantly


class VoiceError(Exception):
    pass


async def _edge(text: str, voice: str, rate: str) -> bytes:
    try:
        import edge_tts
    except ImportError as e:
        raise VoiceError("edge-tts is not installed (pip install edge-tts)") from e
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
        if chunk.get("type") == "audio":
            audio += chunk["data"]
    if not audio:
        raise VoiceError("the voice service returned no audio")
    return bytes(audio)


async def _azure(text: str, voice: str, rate: str) -> bytes:
    lang = voice[:5]
    ssml = (f"<speak version='1.0' xml:lang='{lang}'><voice name='{voice}'>"
            f"<prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"https://{AZURE_REGION}.tts.speech.microsoft.com/cognitiveservices/v1",
                         headers={"Ocp-Apim-Subscription-Key": AZURE_KEY, "Content-Type": "application/ssml+xml",
                                  "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "SAARTHI"},
                         content=ssml.encode("utf-8"))
    if r.status_code != 200:
        raise VoiceError(f"Azure speech HTTP {r.status_code}")
    return r.content


async def speak(text: str, voice: str, rate: str = "+0%") -> bytes:
    text = " ".join(text.split())[:600]
    if not text:
        raise VoiceError("nothing to say")
    if voice not in IDS:
        voice = VOICES[0]["id"]
    key = hashlib.sha1(f"{PROVIDER}|{voice}|{rate}|{text}".encode()).hexdigest()
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    audio = await (_azure if PROVIDER == "azure" else _edge)(text, voice, rate)
    _cache[key] = audio
    while len(_cache) > 200:
        _cache.popitem(last=False)
    return audio
