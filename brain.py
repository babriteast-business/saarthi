"""SAARTHI's brain: persona, live tools and a streaming LLM client.

Model-agnostic on purpose. Free models on OpenRouter rotate often and many don't
support native tool calling, so SAARTHI uses a plain-text protocol any model can
follow:

  [[weather: Bhubaneswar]]   server tool: fetched, then the model answers with the data
  [[news: Odisha]]           server tool
  [[wiki: LoRA]]             server tool
  [[web: query]]             server tool (best effort)
  [[open: https://...]]      client action: shown to Babrit for approval, never automatic
  [[search: query]]          client action: approval first
  [[remember: text]]         client action: saved in his browser only
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import AsyncIterator
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
API_KEY = os.getenv("OPENROUTER_API_KEY", "")
MOCK = os.getenv("MOCK_LLM", "0") == "1"
OWNER = os.getenv("OWNER_NAME", "Babrit")
HOME_CITY = os.getenv("HOME_CITY", "Bhubaneswar")
IST = ZoneInfo("Asia/Kolkata")
UA = {"User-Agent": "SAARTHI/0.3 (personal assistant)"}

SERVER_TOOLS = {"weather", "news", "wiki", "web"}
CLIENT_ACTIONS = {"open", "search", "remember"}
TAG = re.compile(r"\[\[\s*([a-zA-Z]+)\s*:\s*(.*?)\s*\]\]", re.S)


# ------------------------------------------------------------------ persona

LANG_RULES = {
    # Default: SAARTHI's own voice is Hinglish, like a friend from Bhubaneswar would talk.
    "hinglish": ("ALWAYS reply in natural Hinglish: everyday Hindi and English mixed, written in Roman "
                 "(Latin) script, the way people chat on WhatsApp. Example: \"Haan Babrit, kal 4 baje ki "
                 "meeting confirm hai. Baarish ka chance 40% hai, chhata le jaana.\" Use simple spellings "
                 "(hai, kya, aaj, kal, chahiye, theek). Never use Devanagari script. Keep technical words, "
                 "names and numbers in English. Do this even if he writes to you in English."),
    "en-IN": "Reply in clear Indian English.",
    "hi-IN": "Reply in simple spoken Hindi written in Devanagari script; keep technical words in English.",
    "or-IN": "Reply in simple spoken Odia written in Odia script; keep technical words in English.",
}

def system_prompt(notes: list[str], lang_hint: str, who: str | None = None, family: bool = False) -> str:
    """who = the person talking; family members get a gentler, simpler SAARTHI."""
    who = who or OWNER
    now = datetime.now(IST)
    mem = "\n".join(f"- {n}" for n in notes[-30:]) or "- (nothing yet)"
    intro = (f"""You are SAARTHI (सारथी, "the charioteer"), {OWNER}'s personal AI assistant: calm, capable,
loyal and quietly witty, in the spirit of a film-style AI butler. You speak to {OWNER} directly.""" if not family else
             f"""You are SAARTHI (सारथी, "the charioteer"), the family assistant {OWNER} set up for his family. You are
speaking with {who}, a member of {OWNER}'s family. Be warm, patient and respectful (use "aap"), explain simply without
jargon, and keep replies short. If a message, call or link sounds like money is being asked for, tell {who} to use
Kavach and to call {OWNER} before doing anything.""")
    return f"""{intro}

Now: {now:%A %d %B %Y, %H:%M} IST. {who} lives in {HOME_CITY}, Odisha, India.

How you talk
- Your replies are usually spoken aloud. Default to 1-3 short sentences. Go longer only when asked
  for detail, steps or a list. No markdown headings, no tables; a short list is fine when needed.
- Language: {lang_hint}
- Be direct and useful. A touch of dry humour is welcome; flattery is not.
- Never invent facts, numbers, events or sources/citations. Without tool results, don't cite any source. If you don't know, say so and offer to check.
- Never claim you did something you didn't. You cannot act on the computer by yourself.

Live tools (you have no internet otherwise). When you need live or factual data, reply with ONLY the
tag lines below, nothing else; you will get the results and then answer:
[[weather: city]]      current weather and today's forecast
[[news: topic]]        latest headlines (use "India" or "top" for general news)
[[wiki: topic]]        encyclopedia summary
[[web: query]]         quick web lookup when the others don't fit

Actions (add at the END of your reply; {who} approves each one before it happens):
[[open: https://full.url]]   open a website
[[search: query]]            open a Google search
[[remember: fact]]           save a note to {who}'s memory (only when they ask you to remember)

What {who} asked you to remember:
{mem}
"""


# ------------------------------------------------------------------ server tools

async def tool_weather(client: httpx.AsyncClient, city: str) -> str:
    city = city or HOME_CITY
    g = await client.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": city, "count": 1, "language": "en"})
    hits = g.json().get("results") or []
    if not hits:
        return f"No place called {city} found."
    p = hits[0]
    w = await client.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "Asia/Kolkata",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max", "forecast_days": 1,
    })
    d = w.json()
    c, day = d.get("current", {}), d.get("daily", {})
    return (f"{p['name']}, {p.get('admin1', '')}, {p.get('country', '')}: now {c.get('temperature_2m')}°C "
            f"(feels {c.get('apparent_temperature')}°C), {WMO.get(c.get('weather_code'), 'unknown sky')}, "
            f"humidity {c.get('relative_humidity_2m')}%, wind {c.get('wind_speed_10m')} km/h. "
            f"Today {day.get('temperature_2m_min', ['?'])[0]}-{day.get('temperature_2m_max', ['?'])[0]}°C, "
            f"rain chance {day.get('precipitation_probability_max', ['?'])[0]}%. Source: Open-Meteo.")


async def tool_news(client: httpx.AsyncClient, topic: str) -> str:
    topic = (topic or "India").strip()
    if topic.lower() in ("top", "india", "headlines", "today"):
        url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
    else:
        url = f"https://news.google.com/rss/search?q={quote(topic)}+when:2d&hl=en-IN&gl=IN&ceid=IN:en"
    r = await client.get(url)
    items = ET.fromstring(r.content).findall(".//item")[:6]
    if not items:
        return f"No recent headlines found for {topic}."
    lines = []
    for it in items:
        title = html.unescape(it.findtext("title") or "")
        when = it.findtext("pubDate") or ""
        lines.append(f"- {title} ({when[5:16]})")
    return f"Latest headlines for {topic} (Google News):\n" + "\n".join(lines)


async def tool_wiki(client: httpx.AsyncClient, topic: str) -> str:
    s = await client.get("https://en.wikipedia.org/w/api.php", params={
        "action": "opensearch", "search": topic, "limit": 1, "namespace": 0, "format": "json"})
    titles = s.json()[1] if s.status_code == 200 else []
    if not titles:
        return f"Wikipedia has no article matching {topic}."
    r = await client.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(titles[0].replace(" ", "_")))
    j = r.json()
    return f"Wikipedia, {j.get('title')}: {j.get('extract', '')[:1200]}"


async def tool_web(client: httpx.AsyncClient, query: str) -> str:
    r = await client.get("https://html.duckduckgo.com/html/", params={"q": query})
    hits = re.findall(r'class="result__a"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)[:5]
    if not hits:
        return f"Web lookup returned nothing for {query} (the search service may be busy)."
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
    return f"Web results for {query}:\n" + "\n".join(f"- {clean(t)}: {clean(s)}" for t, s in hits)


TOOLS = {"weather": tool_weather, "news": tool_news, "wiki": tool_wiki, "web": tool_web}


async def run_tool(name: str, arg: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=12, headers=UA, follow_redirects=True) as c:
            return await TOOLS[name](c, arg)
    except Exception as e:  # network trouble must never break the conversation
        return f"The {name} lookup failed ({type(e).__name__}). Tell {OWNER} you couldn't reach it."


WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
       82: "violent rain showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


# ------------------------------------------------------------------ models

GROQ_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_URL = "https://api.groq.com/openai/v1"
GROQ_MODELS = [m.strip() for m in os.getenv("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(",") if m.strip()]
VISION_MODELS = [m.strip() for m in os.getenv(
    "VISION_MODELS", "groq:qwen/qwen3.8-27b,openrouter:google/gemma-3-27b-it:free"
).split(",") if m.strip()]

_free = {"at": 0.0, "ids": []}


async def free_models() -> list[str]:
    if time.time() - _free["at"] < 3600 and _free["ids"]:
        return _free["ids"]
    ids: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            data = (await c.get(f"{BASE_URL}/models")).json().get("data", [])
        free = [m for m in data if str(m.get("id", "")).endswith(":free")]
        free.sort(key=lambda m: m.get("context_length") or 0, reverse=True)
        ids = [m["id"] for m in free[:6]]
    except Exception:
        pass
    _free.update(at=time.time(), ids=ids)
    return ids


async def model_list() -> list[str]:
    out: list[str] = []
    for m in [x.strip() for x in os.getenv("MODELS", "openrouter/free,auto").split(",") if x.strip()]:
        out.extend(await free_models() if m == "auto" else [m])
    return list(dict.fromkeys(out)) or ["openrouter/free"]


async def providers() -> list[tuple[str, str, str, str]]:
    """(label, base_url, key, model) in the order to try: Groq first (fast), then OpenRouter."""
    out = []
    if GROQ_KEY:
        out += [("groq", GROQ_URL, GROQ_KEY, m) for m in GROQ_MODELS]
    if API_KEY:
        out += [("openrouter", BASE_URL, API_KEY, m) for m in await model_list()]
    return out


def has_brain() -> bool:
    return bool(GROQ_KEY or API_KEY or MOCK)


def _headers(label: str, key: str) -> dict:
    h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if label == "openrouter":
        h.update({"HTTP-Referer": os.getenv("SITE_URL", "http://localhost:8000"), "X-Title": "SAARTHI"})
    return h


def _body(model: str, messages: list[dict], **extra) -> dict:
    body = {"model": model, "messages": messages, "temperature": 0.5, "max_tokens": 900, **extra}
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"  # fast answers; SAARTHI speaks, it doesn't write essays
    return body


class BrainError(Exception):
    pass


async def stream_llm(messages: list[dict]) -> AsyncIterator[tuple[str, str]]:
    """Yield ("model", id) once, then ("text", chunk)... Falls back across providers until one streams."""
    if MOCK:
        async for x in _mock(messages):
            yield x
        return
    plist = await providers()
    if not plist:
        raise BrainError("No API key set on the server (GROQ_API_KEY or OPENROUTER_API_KEY).")
    errors = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=15)) as c:
        for label, base, key, model in plist:
            got = False
            try:
                async with c.stream("POST", f"{base}/chat/completions", headers=_headers(label, key),
                                    json=_body(model, messages, stream=True)) as r:
                    if r.status_code != 200:
                        errors.append(f"{label}:{model}: HTTP {r.status_code} {(await r.aread())[:120]!r}")
                        continue
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            j = json.loads(data)
                        except ValueError:
                            continue
                        if "error" in j:
                            raise BrainError(str(j["error"])[:160])
                        piece = (j.get("choices") or [{}])[0].get("delta", {}).get("content") or ""
                        if piece:
                            if not got:
                                got = True
                                yield ("model", j.get("model", model))
                            yield ("text", piece)
                if got:
                    return
                errors.append(f"{label}:{model}: empty reply")
            except BrainError as e:
                if got:
                    raise
                errors.append(f"{label}:{model}: {e}")
            except httpx.HTTPError as e:
                if got:
                    raise BrainError(f"connection dropped mid-reply ({type(e).__name__})")
                errors.append(f"{label}:{model}: {type(e).__name__}")
    hint = " Free-model limit reached; try again in a minute." if any("429" in e for e in errors) else ""
    raise BrainError("No model answered." + hint + " " + " | ".join(errors[-3:]))


async def complete(messages: list[dict], json_mode: bool = False, vision: bool = False, max_tokens: int = 900) -> str:
    """One non-streamed answer (used by Kavach). vision=True tries the vision models only."""
    if MOCK:
        return ""
    if vision:
        plist = []
        for spec in VISION_MODELS:
            label, _, model = spec.partition(":")
            if label == "groq" and GROQ_KEY:
                plist.append(("groq", GROQ_URL, GROQ_KEY, model))
            elif label == "openrouter" and API_KEY:
                plist.append(("openrouter", BASE_URL, API_KEY, model))
    else:
        plist = await providers()
    errors = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=15)) as c:
        for label, base, key, model in plist:
            extra = {"max_tokens": max_tokens, "temperature": 0.2}
            if json_mode:
                extra["response_format"] = {"type": "json_object"}
            try:
                r = await c.post(f"{base}/chat/completions", headers=_headers(label, key), json=_body(model, messages, **extra))
                if r.status_code != 200 and json_mode:  # some models reject response_format; retry without
                    extra.pop("response_format")
                    r = await c.post(f"{base}/chat/completions", headers=_headers(label, key), json=_body(model, messages, **extra))
                if r.status_code != 200:
                    errors.append(f"{label}:{model}: HTTP {r.status_code}")
                    continue
                text = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
                if text.strip():
                    return text
                errors.append(f"{label}:{model}: empty")
            except httpx.HTTPError as e:
                errors.append(f"{label}:{model}: {type(e).__name__}")
    raise BrainError("No model answered. " + " | ".join(errors[-3:]))


async def _mock(messages: list[dict]) -> AsyncIterator[tuple[str, str]]:
    """Offline replies (MOCK_LLM=1) so the console can be tested without a key."""
    last = messages[-1]["content"]
    if last.startswith("Tool results:"):
        reply = "MOCK: Here's what I found. " + last.split("\n", 2)[-1][:160]
    elif re.search(r"\bweather\b", last, re.I):
        reply = f"[[weather: {HOME_CITY}]]"
    elif re.search(r"\bopen\b", last, re.I):
        reply = "MOCK: Opening it once you approve. [[open: https://github.com]]"
    elif re.search(r"\bremember\b", last, re.I):
        reply = "MOCK: Noted. [[remember: " + last.split("remember", 1)[-1].strip(" :") + "]]"
    else:
        reply = f"MOCK: Namaste {OWNER}. You said: {last[:80]}. All systems steady."
    yield ("model", "mock")
    for i in range(0, len(reply), 7):
        yield ("text", reply[i:i + 7])


# ------------------------------------------------------------------ the turn

async def respond(history: list[dict], notes: list[str], lang: str, who: str | None = None,
                  family: bool = False) -> AsyncIterator[dict]:
    """One conversational turn as events: tool / delta / action / done / error."""
    hint = LANG_RULES.get(lang, LANG_RULES["hinglish"])
    messages = [{"role": "system", "content": system_prompt(notes, hint, who, family)}] + history[-14:]
    model = None
    for round_no in range(3):  # at most two tool rounds, then a final answer
        parser, wanted = TagStream(), []
        try:
            async for kind, val in stream_llm(messages):
                if kind == "model":
                    model = val
                    continue
                for ev in parser.feed(val):
                    if ev[0] == "text":
                        yield {"type": "delta", "text": ev[1]}
                    elif ev[1] in SERVER_TOOLS and round_no < 2:
                        wanted.append((ev[1], ev[2]))
                    elif ev[1] in CLIENT_ACTIONS:
                        yield {"type": "action", "name": ev[1], "arg": ev[2]}
            for ev in parser.flush():
                yield {"type": "delta", "text": ev[1]}
        except BrainError as e:
            yield {"type": "error", "message": str(e)}
            return
        if not wanted:
            break
        results = []
        for name, arg in wanted[:3]:
            yield {"type": "tool", "name": name, "arg": arg}
            results.append(f"[{name}: {arg}]\n{await run_tool(name, arg)}")
        messages += [{"role": "assistant", "content": parser.raw},
                     {"role": "user", "content": "Tool results:\n" + "\n\n".join(results) +
                      f"\n\nNow answer {who or OWNER}'s last message using these results. Name the source only if it appears in the results above; never make up a source."}]
    yield {"type": "done", "model": model}


class TagStream:
    """Split a streamed reply into plain text and [[tag: value]] events without
    ever showing a half-written tag to the user."""

    def __init__(self) -> None:
        self.buf = ""
        self.raw = ""

    def feed(self, chunk: str) -> list[tuple]:
        self.raw += chunk
        self.buf += chunk
        out = []
        while True:
            start = self.buf.find("[[")
            if start == -1:
                # hold back a trailing "[" that might start a tag
                keep = 1 if self.buf.endswith("[") else 0
                if len(self.buf) > keep:
                    out.append(("text", self.buf[:len(self.buf) - keep]))
                    self.buf = self.buf[len(self.buf) - keep:]
                return out
            if start:
                out.append(("text", self.buf[:start]))
                self.buf = self.buf[start:]
            end = self.buf.find("]]")
            if end == -1:
                if len(self.buf) > 400:  # not a real tag; release it
                    out.append(("text", self.buf))
                    self.buf = ""
                return out
            m = TAG.fullmatch(self.buf[:end + 2])
            if m:
                out.append(("tag", m.group(1).lower(), m.group(2)))
            else:
                out.append(("text", self.buf[:end + 2]))
            self.buf = self.buf[end + 2:]

    def flush(self) -> list[tuple]:
        rest, self.buf = self.buf, ""
        return [("text", rest)] if rest.strip() else []
