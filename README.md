# SAARTHI

Babrit's personal AI assistant, in the spirit of JARVIS: *Parivaar ka JARVIS*. Version 0.4 adds family logins, memory that syncs between your phone and PC, and Kavach alerts to your phone when family gets a risky message.

## What it does now

- **Talks back, live.** Replies stream in word by word and are spoken sentence by sentence while the
  rest is still arriving. Press `Esc` to stop it mid-sentence.
- **Knows what's happening.** Live tools with no API keys: weather (Open-Meteo), Indian headlines
  (Google News), Wikipedia, and a quick web lookup. Every lookup shows in Activity.
- **Asks before acting.** It can offer to open a site or run a search; nothing happens until you press
  Approve. "Remember …" saves a note to your memory, which syncs to every device you log in on.
- **Speaks your languages.** English, Hindi, Hinglish and Odia. Pick the language you're speaking under
  Display & voice so the microphone listens for it. Replies are read aloud when your computer has a
  voice for that language (Windows has English India and Hindi; Odia replies show as text).
- **Logins for the family.** You log in with your passcode; Maa and Bapa log in with their name and a PIN you set.
  Each person has their own notes and conversation. PINs are stored only as scrypt hashes.
- **Works offline too.** If the server is down, notes, open and search still work on the device.

## Kavach: is this a scam?

Type `kavach` (or press **K** in Quick commands), paste the suspicious SMS, WhatsApp message, email or link, or
add/paste a screenshot. Kavach gives **High risk / Suspicious / Low risk (still verify)** with the reasons, what to
do now, a one-tap **Call 1930**, a ready-to-paste report for cybercrime.gov.in, and a warning to forward to family.

- Two layers: rules for known Indian scam scripts (digital arrest, KYC block, electricity cut, courier/customs,
  task jobs, investment groups, lottery, UPI PIN tricks, OTP requests, remote-access apps, APKs, sextortion,
  fake bank/government links) plus the AI's explanation. The AI can raise the risk but never lower it.
- Tests: `python tests/test_kavach.py` (40 real-style messages; the rules get all 40 right today).
- On an Android phone (after deploying to Render): open your SAARTHI address in Chrome, menu > **Install app**.
  Then in WhatsApp/SMS, long-press a message > **Share** > **SAARTHI** and Kavach checks it straight away.

## RAASTA: the way, with the family in the loop (v0.9)

- Say **"Capital Hospital le chalo"**, "take me to AIIMS", "ଘର ଚାଲ", or tap **Raasta** (press R, or the Ghar tile).
- A neon night map (MapLibre + OpenFreeMap, no key), route line, distance, ETA, live speed, heading-up 3D view.
- **Voice turn-by-turn** in Odia, Hindi, Hinglish or English. Reroutes if you go off the line. Says when you arrive.
- **Works with weak or no internet:** on Start, SAARTHI saves the map along the route and every spoken instruction;
  GPS needs no internet. (Phone browsers don't expose cell-tower IDs, so GPS is used instead.)
- **Family:** when Maa or Bapa start a trip you get "heading to …", then "reached ✓". Their **I'm lost** button sends
  you a map link. The reminder clock tells you if a trip goes silent for 30 min or stops moving for 25 min.
  You can **Watch live** from Family & alerts. Only the latest point of an active trip is kept; it's wiped at the end.
- **Traffic:** one tap hands the same route to Google Maps (live traffic). **Auto fare guide** from your city's rates.
- Routes: free OpenStreetMap routers by default; add a free openrouteservice key in Family & alerts → Raasta for
  better walking and two-wheeler routes. Place search: Photon / Nominatim (OpenStreetMap).

## Telegram + the 7 AM brief (v0.8)

- **Your private SAARTHI bot.** Create a bot with @BotFather, paste its token in the Telegram panel (on your Render
  address). Then tap **Get link** for yourself and each family member; one tap in Telegram links them.
- **On Telegram:** chat with the same memory as the console, send **voice notes** (Whisper), **forward** any doubtful
  message or send a **screenshot** for a Kavach check, `/brief`, `/bills`.
- **Alerts reach Telegram too:** family scam alerts, missed medicines, "not feeling well".
  Family members linked on Telegram get their medicine check-ins there, with tap-to-answer buttons.
- **Morning brief at 7:00 IST** (change with `BRIEF_AT`), sent by the reminder clock to your phone and Telegram.
- Security: Telegram must present both the secret webhook path and a secret header; unknown chats get "private assistant".

## SAARTHI Ghar: the Maa-Papa loop (v0.7)

- When a family member logs in, SAARTHI becomes **Ghar**: big tiles in Odia, Hindi, Hinglish or English for
  Scam check, Call (your number), "I took my medicine" and "Not feeling well", plus today's medicines.
- **Consent first:** the first screen explains, in their language, exactly what you will see (medicine yes/no, scam
  alerts, not-well). Nothing is shared until they agree.
- **Medicine check-ins:** add times per person under Family & alerts. At each time their phone asks
  ("BP tablet khaileni ki?") with **Taken / Later** buttons on the notification; a second nudge after 45 minutes; no
  answer in 2 hours counts as missed; **two misses in a row alert you**. "Not feeling well" alerts you at once.
- **The clock:** Render's free plan sleeps, so a free scheduler (cron-job.org) calls `/api/cron?key=…` every 5 minutes.
  The panel shows the exact link to paste. It also keeps SAARTHI awake.
- Your morning Brief now says who took or missed their medicines.

## Kaagaz, Vachan and the morning Brief (v0.6)

- **Connect Google** (owner only): a 5-step wizard inside SAARTHI (Kaagaz & Vachan panel). It uses a Google Cloud
  project in *Personal mode*, so only your own Google account can connect, with no "unverified app" warning and no
  weekly logout. The Client ID/secret and login token are stored encrypted (key derived from `SAARTHI_PASSCODE`, plus
  `TOKEN_SECRET` if you set one; changing the passcode means connecting Google again).
- **Kaagaz:** reads recent Gmail (read-only) and lists bills and renewals with amount and due date.
  **Vachan:** promises you made in sent mail, and promises others made to you.
  OTP codes, account/card/phone numbers and links are masked before the AI sees an email; only one line per item is kept.
- **Add to calendar** (only when you press it): an all-day event with reminders 7, 3 and 1 days before.
- **Today** shows your real Google Calendar. **Brief me** (or press B) speaks the morning paragraph: calendar,
  money due, promises, family alerts, weather.

## Voice (v0.5)

- **Whisper listening.** Tap the mic and talk; SAARTHI records a short clip, stops by itself about a second after you
  pause, and Whisper on Groq writes it down (much better at Hinglish than the browser). Uses the same `GROQ_API_KEY`,
  free for about 2,000 clips a day. Odia uses the browser's listening, because Whisper doesn't cover Odia.
- **Conversation mode** (Display & voice): after each spoken reply the mic opens again, so you can talk back and forth
  without touching anything. Say "bas" or "stop", or stay quiet for a few seconds, to end it.
- **The wheel follows the voice**, yours while you talk (now on phones too) and SAARTHI's while it speaks.
- **Official voice:** set `AZURE_SPEECH_KEY` (Azure Speech, free F0 tier, region Central India) to switch from the
  unofficial Edge voice to Azure's own service. Same voices, including Odia (Sukant, Subhasini).

## Family and alerts (v0.4)

1. Log in as yourself. In **Family & alerts**, add each family member with a name and a 4-8 digit PIN.
2. On their phone: open your SAARTHI address in Chrome, menu > **Install app**, then tap **Family** and log in. It stays
   logged in for 90 days.
3. On your own phone, tap **Get Kavach alerts on this device** and allow notifications.
4. When they check a message with Kavach and it comes out High risk or Suspicious, your phone gets a notification and the
   alert shows in the panel. Only the verdict is stored (risk, scam type, one line), never the message itself.

Memory lives in a free Neon Postgres database (`DATABASE_URL`). Without it, SAARTHI uses a local file `saarthi.db`
on your PC, and if the database can't be reached it still answers, with notes kept in the browser.

## Run it on your PC (Windows)

1. Get free keys at console.groq.com/keys (main brain) and openrouter.ai/keys (backup).
2. In this folder run: `powershell -ExecutionPolicy Bypass -File .\run.ps1`
   The first time, Notepad opens `.env`: paste the keys after `GROQ_API_KEY=` and `OPENROUTER_API_KEY=`, choose a
   `SAARTHI_PASSCODE`, save, close, and run the same command again.
3. The browser opens http://localhost:8000. Type or hold **Space** to talk (Chrome or Edge).

## Put it online (Render, free)

New → Blueprint → pick this repo. Render reads `render.yaml` and asks for three secrets:
`GROQ_API_KEY`, `OPENROUTER_API_KEY`, `SAARTHI_PASSCODE` and `DATABASE_URL` (your Neon connection string). The free plan sleeps after 15 minutes idle, so the first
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
