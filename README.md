# SAARTHI

Babrit's personal AI assistant, in the spirit of JARVIS. Version 0.2 gives the console a brain.

## What it does now

- **Talks back, live.** Replies stream in word by word and are spoken sentence by sentence while the
  rest is still arriving. Press `Esc` to stop it mid-sentence.
- **Knows what's happening.** Live tools with no API keys: weather (Open-Meteo), Indian headlines
  (Google News), Wikipedia, and a quick web lookup. Every lookup shows in Activity.
- **Asks before acting.** It can offer to open a site or run a search; nothing happens until you press
  Approve. "Remember …" saves a note in your browser only, and SAARTHI uses those notes as memory.
- **Speaks your languages.** English, Hindi, Hinglish and Odia. Pick the language you're speaking under
  Display & voice so the microphone listens for it. Replies are read aloud when your computer has a
  voice for that language (Windows has English India and Hindi; Odia replies show as text).
- **Locked to you.** A passcode protects the brain, so nobody else can use your API quota.
- **Works offline too.** If the server is down, notes, open and search still work on the device.

## Run it on your PC (Windows)

1. Get a free key at openrouter.ai/keys.
2. In this folder run: `powershell -ExecutionPolicy Bypass -File .\run.ps1`
   The first time, Notepad opens `.env`: paste the key after `OPENROUTER_API_KEY=`, choose a
   `SAARTHI_PASSCODE`, save, close, and run the same command again.
3. The browser opens http://localhost:8000. Type or hold **Space** to talk (Chrome or Edge).

## Put it online (Render, free)

New → Blueprint → pick this repo. Render reads `render.yaml` and asks for two secrets:
`OPENROUTER_API_KEY` and `SAARTHI_PASSCODE`. The free plan sleeps after 15 minutes idle, so the first
reply after a break takes about a minute.

## How the brain works

`app.py` serves the console and `/api/chat`. `brain.py` holds SAARTHI's personality, the live tools,
and a streaming client that tries free OpenRouter models in turn until one answers. Models signal tools
and actions with tags like `[[weather: Puri]]` or `[[open: https://…]]`, which works with any model,
even ones without native tool calling. Set `MODELS` to a paid model (for example a Claude model on
OpenRouter) later for sharper answers; nothing else changes.

Test without a key: set `MOCK_LLM=1` in `.env`.

## Next steps

Calendar and Gmail, a wake word ("Saarthi"), better voices (neural text-to-speech), and real device
actions through a small helper app on the PC.
