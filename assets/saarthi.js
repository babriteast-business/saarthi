// SAARTHI console. Talks to the brain (/api/chat, streamed) and keeps a few instant local
// skills (notes, open, search) that also work when the brain is offline.
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("saarthi:" + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("saarthi:" + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
// who is using SAARTHI: a login session (owner or family), or the older owner passcode
const auth = () => ({ "x-saarthi-session": store.get("session", ""), "x-saarthi-key": store.get("key", "") });
const api = (path, opts = {}) => fetch(path, { ...opts, headers: { "content-type": "application/json", ...auth(), ...(opts.headers || {}) } });
let me = null; // { name, role, memory } once logged in
const synced = () => !!me && me.memory !== "off";
const TZ = "Asia/Kolkata";
const fmtTime = (d, s = false) => d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", ...(s ? { second: "2-digit" } : {}), hour12: false, timeZone: TZ });
const sysReduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let motion = store.get("motion", sysReduce ? "reduced" : "full");

// ---------------- state machine ----------------
const STATES = {
  idle: { label: "Standing by", sub: /Android|iPhone|iPad/i.test(navigator.userAgent) ? "Tap the mic, then speak" : "Tap the mic or Space, then speak" },
  listening: { label: "Listening", sub: "Speak now · I stop when you pause" },
  thinking: { label: "Thinking", sub: "Working on it" },
  speaking: { label: "Speaking", sub: "Press Esc to stop" },
  error: { label: "Something went wrong", sub: "" },
};
let state = "idle";
// Conversation mode: after SAARTHI answers a spoken question, the mic opens again by itself (like talking to a person).
const convo = { on: store.get("convo", false), voice: false, timer: 0 };
function setState(s, sub) {
  const prev = state;
  state = s;
  clearTimeout(convo.timer);
  if (s === "idle" && convo.on && convo.voice && (prev === "speaking" || prev === "thinking") && !sub)
    convo.timer = setTimeout(() => { if (state === "idle" && convo.voice) startListening(true); }, 450);
  document.body.dataset.state = s;
  $("#state-label").textContent = STATES[s].label;
  $("#state-sub").textContent = sub ?? STATES[s].sub;
}

// ---------------- the core: a chariot wheel after the Konark sun wheel ----------------
// 8 thick spokes, 8 thin spokes, beads on the rim, and an outer dial that is a real 24-hour clock.
const cv = $("#core"), ctx = cv.getContext("2d");
let W = 0, H = 0, DPR = 1, t0 = performance.now(), level = 0, analyser = null, audioData = null, raf = 0, last = 0;
let AC = null, outAnalyser = null, outData = null; // one audio engine: mic level in, voice level out
function audioCtx() {
  if (!AC) {
    AC = new (window.AudioContext || window.webkitAudioContext)();
    outAnalyser = AC.createAnalyser(); outAnalyser.fftSize = 512; outData = new Uint8Array(outAnalyser.fftSize);
    outAnalyser.connect(AC.destination);
  }
  if (AC.state === "suspended") AC.resume().catch(() => {});
  return AC;
}
addEventListener("pointerdown", () => audioCtx(), { once: true });
addEventListener("keydown", () => audioCtx(), { once: true });
function size() {
  DPR = Math.min(devicePixelRatio || 1, 2);
  const r = cv.getBoundingClientRect();
  W = r.width; H = r.height;
  cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  draw(performance.now(), true);
}
const CY = "92,225,255", SA = "255,181,71";
function ring(r, w, color, a0 = 0, a1 = Math.PI * 2) { ctx.beginPath(); ctx.arc(0, 0, r, a0, a1); ctx.lineWidth = w; ctx.strokeStyle = color; ctx.stroke(); }

function draw(now, force) {
  const t = (now - t0) / 1000;
  const still = motion === "off";
  const slow = motion === "reduced";
  // audio level: from the mic while listening, simulated envelope while speaking
  if (analyser && state === "listening") {
    analyser.getByteTimeDomainData(audioData);
    let sum = 0; for (let i = 0; i < audioData.length; i++) { const v = (audioData[i] - 128) / 128; sum += v * v; }
    level += (Math.min(1, Math.sqrt(sum / audioData.length) * 4) - level) * 0.3;
  } else if (state === "speaking" && outAnalyser && speech.audio) { // SAARTHI's own voice drives the wheel
    outAnalyser.getByteTimeDomainData(outData);
    let sum = 0; for (let i = 0; i < outData.length; i++) { const v = (outData[i] - 128) / 128; sum += v * v; }
    level += (Math.min(1, Math.sqrt(sum / outData.length) * 5) - level) * 0.35;
  } else if (state === "speaking") {
    level += ((0.35 + 0.35 * Math.abs(Math.sin(t * 7.3) * Math.sin(t * 2.1))) - level) * 0.25;
  } else level += (0 - level) * 0.08;

  const R = Math.min(W * 0.42, H * 0.36);
  ctx.clearRect(0, 0, W, H);
  ctx.save(); ctx.translate(W / 2, H * 0.45);
  const speak = state === "speaking", listen = state === "listening", think = state === "thinking", err = state === "error";
  const main = err ? "255,107,122" : speak ? SA : CY;
  const spin = still ? 0 : (slow ? 0.25 : 1);

  // the lamp-light behind the hub (only the core gets light; panels stay flat)
  const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, R * 0.9);
  glow.addColorStop(0, `rgba(${main},${0.16 + level * 0.25})`); glow.addColorStop(1, `rgba(${main},0)`);
  ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(0, 0, R * 0.9, 0, Math.PI * 2); ctx.fill();

  // outer 24-hour dial: ticks every 15 min, hour numerals, a saffron hand at the current IST time
  const ist = new Date(new Date().toLocaleString("en-US", { timeZone: TZ }));
  const dayFrac = (ist.getHours() * 3600 + ist.getMinutes() * 60 + ist.getSeconds()) / 86400;
  ctx.save();
  for (let i = 0; i < 96; i++) {
    const a = (i / 96) * Math.PI * 2 - Math.PI / 2, hour = i % 4 === 0;
    const r1 = R * 1.04, r2 = R * (hour ? 1.1 : 1.07);
    ctx.beginPath(); ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1); ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
    ctx.strokeStyle = `rgba(${CY},${hour ? 0.55 : 0.22})`; ctx.lineWidth = hour ? 1.4 : 1; ctx.stroke();
  }
  ctx.font = `500 ${Math.max(9, R * 0.045)}px "JetBrains Mono", monospace`; ctx.fillStyle = `rgba(${CY},.5)`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (let h = 0; h < 24; h += 3) { const a = (h / 24) * Math.PI * 2 - Math.PI / 2; ctx.fillText(String(h).padStart(2, "0"), Math.cos(a) * R * 1.19, Math.sin(a) * R * 1.19); }
  const ha = dayFrac * Math.PI * 2 - Math.PI / 2;
  ctx.beginPath(); ctx.moveTo(Math.cos(ha) * R * 0.98, Math.sin(ha) * R * 0.98); ctx.lineTo(Math.cos(ha) * R * 1.13, Math.sin(ha) * R * 1.13);
  ctx.strokeStyle = `rgba(${SA},.95)`; ctx.lineWidth = 2.5; ctx.stroke();
  ctx.beginPath(); ctx.arc(Math.cos(ha) * R * 1.13, Math.sin(ha) * R * 1.13, 3.5, 0, Math.PI * 2); ctx.fillStyle = `rgb(${SA})`; ctx.fill();
  ctx.restore();

  // segmented instrument ring, turning slowly
  ctx.save(); ctx.rotate(t * 0.08 * spin);
  for (let i = 0; i < 12; i++) { const a = (i / 12) * Math.PI * 2; ring(R * 0.97, 2, `rgba(${CY},${i % 3 === 0 ? 0.6 : 0.25})`, a + 0.04, a + Math.PI / 6 - 0.04); }
  ctx.restore();

  // voice ring: the rim breathes with the mic or with SAARTHI's voice
  ctx.save();
  ctx.beginPath();
  const pts = 160;
  for (let i = 0; i <= pts; i++) {
    const a = (i / pts) * Math.PI * 2;
    const wob = (listen || speak) ? level * R * 0.06 * (Math.sin(a * 6 + t * 5) * 0.6 + Math.sin(a * 11 - t * 3) * 0.4) : 0;
    const breathe = state === "idle" && !still ? Math.sin(t * 1.2) * R * 0.006 : 0;
    const r = R * 0.88 + wob + breathe;
    const x = Math.cos(a) * r, y = Math.sin(a) * r;
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  }
  ctx.strokeStyle = `rgba(${main},${0.7 + level * 0.3})`; ctx.lineWidth = 2; ctx.stroke();
  ctx.restore();

  // the wheel: rim with beads, 8 thick + 8 thin spokes, turning like a chariot wheel
  const wheelSpin = think ? t * 0.9 * spin : t * 0.05 * spin;
  ctx.save(); ctx.rotate(wheelSpin);
  ring(R * 0.74, 3, `rgba(${main},.85)`);
  ring(R * 0.68, 1, `rgba(${main},.35)`);
  for (let i = 0; i < 32; i++) { const a = (i / 32) * Math.PI * 2; ctx.beginPath(); ctx.arc(Math.cos(a) * R * 0.71, Math.sin(a) * R * 0.71, R * 0.011, 0, Math.PI * 2); ctx.fillStyle = `rgba(${main},.7)`; ctx.fill(); }
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2, thick = i % 2 === 0;
    ctx.save(); ctx.rotate(a);
    if (thick) {
      ctx.beginPath(); ctx.moveTo(R * 0.17, -R * 0.022); ctx.lineTo(R * 0.67, -R * 0.034); ctx.lineTo(R * 0.67, R * 0.034); ctx.lineTo(R * 0.17, R * 0.022); ctx.closePath();
      ctx.fillStyle = `rgba(${main},.16)`; ctx.fill(); ctx.strokeStyle = `rgba(${main},.75)`; ctx.lineWidth = 1.2; ctx.stroke();
      ctx.beginPath(); ctx.arc(R * 0.45, 0, R * 0.03, 0, Math.PI * 2); ctx.strokeStyle = `rgba(${main},.6)`; ctx.stroke(); // carved medallion
    } else {
      ctx.beginPath(); ctx.moveTo(R * 0.2, 0); ctx.lineTo(R * 0.67, 0); ctx.strokeStyle = `rgba(${main},.45)`; ctx.lineWidth = 1; ctx.stroke();
    }
    ctx.restore();
  }
  ctx.restore();

  // thinking: a saffron bead orbiting the hub, like a charioteer's glance
  if (think) {
    const oa = t * 2.4 * Math.max(spin, 0.4);
    ctx.beginPath(); ctx.arc(Math.cos(oa) * R * 0.8, Math.sin(oa) * R * 0.8, 4, 0, Math.PI * 2); ctx.fillStyle = `rgb(${SA})`; ctx.fill();
    ring(R * 0.8, 1.5, `rgba(${SA},.5)`, oa - 0.9, oa);
  }

  // hub
  ring(R * 0.16, 2, `rgba(${main},.9)`);
  const hub = ctx.createRadialGradient(0, 0, 0, 0, 0, R * 0.15);
  hub.addColorStop(0, `rgba(${speak ? "255,236,200" : "220,250,255"},${0.9})`); hub.addColorStop(0.5, `rgba(${main},${0.55 + level * 0.4})`); hub.addColorStop(1, `rgba(${main},.08)`);
  ctx.fillStyle = hub; ctx.beginPath(); ctx.arc(0, 0, R * (0.13 + level * 0.025), 0, Math.PI * 2); ctx.fill();
  ctx.restore();
}
function loop(now) {
  raf = requestAnimationFrame(loop);
  const idleSlow = state === "idle" && motion !== "full";
  const minGap = motion === "off" ? 1000 : idleSlow ? 66 : (state === "idle" ? 33 : 16); // ~30fps when idle, ~60 when active
  if (now - last < minGap) return;
  last = now; draw(now);
}
document.addEventListener("visibilitychange", () => { if (document.hidden) cancelAnimationFrame(raf); else raf = requestAnimationFrame(loop); });
new ResizeObserver(() => size()).observe($(".core-wrap"));

// ---------------- top bar + side panels ----------------
function tick() {
  const d = new Date();
  $("#clock-time").textContent = fmtTime(d, true);
  $("#clock-date").textContent = d.toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short", timeZone: TZ }) + " · IST";
}
function net() {
  const on = navigator.onLine, c = navigator.connection;
  $("#chip-net i").className = on ? "ok" : "err";
  $("#chip-net em").textContent = on ? (c?.effectiveType ? c.effectiveType.toUpperCase() : "Online") : "Offline";
}
const session = Date.now();
async function system() {
  const rows = [];
  rows.push(["Platform", navigator.userAgentData?.platform || (navigator.platform || "—")]);
  rows.push(["CPU threads", navigator.hardwareConcurrency || "—"]);
  if (navigator.deviceMemory) rows.push(["Memory", `${navigator.deviceMemory} GB+`]);
  rows.push(["Screen", `${screen.width}×${screen.height} @${(devicePixelRatio || 1).toFixed(1)}x`]);
  let bat = null;
  try { bat = await navigator.getBattery?.(); } catch { /* not available */ }
  if (bat) rows.push(["Battery", `${Math.round(bat.level * 100)}%${bat.charging ? " · charging" : ""}`, bat.level]);
  const up = Math.floor((Date.now() - session) / 1000);
  rows.push(["Session", `${String(Math.floor(up / 3600)).padStart(2, "0")}:${String(Math.floor(up / 60) % 60).padStart(2, "0")}:${String(up % 60).padStart(2, "0")}`]);
  rows.push(["Language", navigator.language]);
  $("#sys").innerHTML = rows.map(([k, v, m]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>${m != null ? `<div class="meter"><i style="width:${Math.round(m * 100)}%"></i></div>` : ""}`).join("");
}
let realAgenda = null; // today's events from Google Calendar, once connected
function agenda() {
  const now = new Date(new Date().toLocaleString("en-US", { timeZone: TZ }));
  if (realAgenda) {
    const today = now.toLocaleDateString("en-CA");
    const ev = realAgenda.filter((e) => (e.start || "").slice(0, 10) === today);
    const mins = now.getHours() * 60 + now.getMinutes();
    const items2 = ev.map((e) => [e.all_day ? "All day" : e.start.slice(11, 16), e.title]);
    const next2 = items2.findIndex(([t]) => t === "All day" || (+t.slice(0, 2) * 60 + +t.slice(3)) >= mins);
    $("#today-label").textContent = now.toLocaleDateString("en-IN", { weekday: "long" });
    $("#agenda").innerHTML = items2.length ? items2.map(([t, txt], i) => `<li class="${i < next2 || next2 === -1 ? "past" : i === next2 ? "now" : ""}"><time>${t}</time><span>${esc(txt)}</span></li>`).join("") : `<li><time>—</time><span>Nothing on your calendar today</span></li>`;
    $("#agenda-hint").textContent = "From your Google Calendar.";
    return;
  }
  const items = [["07:30", "Morning run"], ["10:00", "Gravrel standup"], ["13:00", "Lunch"], ["15:30", "Interview practice: RAG"], ["19:00", "Read: LoRA & QLoRA"], ["22:30", "Plan tomorrow"]];
  const mins = now.getHours() * 60 + now.getMinutes();
  let next = items.findIndex(([t]) => { const [h, m] = t.split(":").map(Number); return h * 60 + m >= mins; });
  $("#today-label").textContent = now.toLocaleDateString("en-IN", { weekday: "long" });
  $("#agenda").innerHTML = items.map(([t, txt], i) => `<li class="${i < next || next === -1 ? "past" : i === next ? "now" : ""}"><time>${t}</time><span>${esc(txt)}</span></li>`).join("");
}
function memory() {
  const notes = store.get("notes", []);
  $("#mem-count").textContent = `${notes.length} note${notes.length === 1 ? "" : "s"}`;
  $("#memory").innerHTML = notes.length ? notes.slice().reverse().map((n, i) => `<li><span>${esc(n.text)}</span><button data-del="${notes.length - 1 - i}" aria-label="Forget this note">Forget</button></li>`).join("") : `<li class="empty">Nothing yet</li>`;
  $("#mem-hint").textContent = synced() ? `Say or type "remember …". Synced to every device ${me.role === "owner" ? "you" : me.name} log${me.role === "owner" ? "" : "s"} in on.` : `Say or type "remember …". Saved in this browser only.`;
}
async function refreshNotes() {
  if (!synced()) return;
  try { const r = await api("/api/notes"); if (r.ok) { store.set("notes", (await r.json()).notes); memory(); } } catch { /* offline: keep the copy we have */ }
}
$("#memory").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-del]"); if (!b) return;
  const n = store.get("notes", []); const [gone] = n.splice(+b.dataset.del, 1); store.set("notes", n); memory();
  if (synced() && gone?.id) { const r = await api(`/api/notes/${gone.id}`, { method: "DELETE" }).catch(() => null); if (r?.ok) { store.set("notes", (await r.json()).notes); memory(); } }
  log("Forgot a note", "local", gone?.text);
});

// activity log: every action, with whether it only read, wrote, or stayed on this device
function log(what, kind = "read", detail = "") {
  const li = document.createElement("li");
  li.innerHTML = `<time>${fmtTime(new Date())}</time><div><b>${esc(what)}</b><span class="tag ${kind}">${{ read: "read", write: "needs approval", local: "on device" }[kind]}</span></div>${detail ? `<p>${esc(detail)}</p>` : ""}`;
  $("#activity").prepend(li);
  while ($("#activity").children.length > 30) $("#activity").lastChild.remove();
}

// ---------------- conversation ----------------
function say(role, html, extra = "") {
  const d = document.createElement("div");
  d.className = `msg ${role === "you" ? "you" : "sa"}`;
  d.innerHTML = role === "you" ? esc(html) : `<span class="who">SAARTHI</span>${html}${extra}`;
  $("#convo").appendChild(d);
  $("#convo").scrollTop = $("#convo").scrollHeight;
  return d;
}
let voiceOut = store.get("voiceOut", true);
$("#voice-out").checked = voiceOut;
$("#voice-out").onchange = (e) => { voiceOut = e.target.checked; store.set("voiceOut", voiceOut); if (!voiceOut) stopSpeaking(); };

// ---------------- language ----------------
let lang = store.get("lang", "hinglish");
if (!["hinglish", "en-IN", "hi-IN", "or-IN"].includes(lang)) lang = "hinglish";
// what the microphone listens for: Hinglish is best caught by the Hindi recogniser
let MIC_LANG = { hinglish: "hi-IN", "en-IN": "en-IN", "hi-IN": "hi-IN", "or-IN": "or-IN" };
function setLang(l) {
  lang = l; store.set("lang", l);
  $$(".seg [data-lang]").forEach((b) => b.setAttribute("aria-checked", b.dataset.lang === l));
  if (rec) rec.lang = MIC_LANG[l];
  if (typeof earsLabel === "function" && $("#ears")) try { earsLabel(); } catch { /* before start-up */ }
}
$$(".seg [data-lang]").forEach((b) => (b.onclick = () => setLang(b.dataset.lang)));

// ---------------- voice out ----------------
// SAARTHI's own voices are neural voices made on the server (male Prabhat for Hinglish by default),
// so they sound the same in every browser. Browser voices remain as an offline fallback.
const SCRIPT = (t) => /[଀-୿]/.test(t) ? "or" : /[ऀ-ॿ]/.test(t) ? "hi" : "en";
const MALE = /\b(male|prabhat|madhur|ravi|hemant|sukant|david|mark)\b/i;
const FEMALE = /\b(female|neerja|swara|heera|kalpana|subhasini|zira)\b/i;
let serverVoices = []; // from /api/voices
function voices() { return speechSynthesis?.getVoices?.() || []; }
function browserVoice(text) {
  const vs = voices(), sc = SCRIPT(text), want = sc === "or" ? "or" : sc === "hi" ? "hi" : "en-IN";
  const pool = vs.filter((v) => v.lang.replace("_", "-").startsWith(want));
  const score = (v) => (FEMALE.test(v.name) ? 0 : MALE.test(v.name) ? 4 : 2) + (/natural|online|neural/i.test(v.name) ? 2 : 0);
  const chosen = vs.find((v) => "web:" + v.name === store.get("voice", ""));
  if (chosen && sc === "en") return chosen;
  return pool.sort((x, y) => score(y) - score(x))[0] || (sc === "en" ? vs.find((v) => v.lang.startsWith("en")) : null) || null;
}
function serverVoiceFor(text) { // keep the chosen gender, switch language by script
  const sel = store.get("voice", "srv:en-IN-PrabhatNeural");
  if (!sel.startsWith("srv:") || !serverVoices.length) return null;
  const chosen = serverVoices.find((v) => "srv:" + v.id === sel) || serverVoices[0];
  const prefix = { or: "or-IN", hi: "hi-IN", en: "en-IN" }[SCRIPT(text)];
  return serverVoices.find((v) => v.id.startsWith(prefix) && v.gender === chosen.gender)?.id || chosen.id;
}
function fillVoices() {
  const sel = $("#voice-pick"); if (!sel) return;
  const cur = store.get("voice", serverVoices.length ? "srv:en-IN-PrabhatNeural" : "");
  const web = voices().filter((v) => /^(en|hi|or)/.test(v.lang));
  const srv = serverVoices.map((v) => `<option value="srv:${esc(v.id)}">${esc(v.name)} · ${esc(v.gender)} · ${esc(v.use)}</option>`).join("");
  const br = web.map((v) => `<option value="web:${esc(v.name)}">${esc(v.name.replace(/^Microsoft /, "").replace(/ - .*$/, ""))} · ${esc(v.lang)}</option>`).join("");
  sel.innerHTML = (srv ? `<optgroup label="SAARTHI voices (natural)">${srv}</optgroup>` : "") + (br ? `<optgroup label="Browser voices (offline)">${br}</optgroup>` : "") || `<option>Loading voices…</option>`;
  if ([...sel.options].some((o) => o.value === cur)) sel.value = cur;
}
async function loadServerVoices() {
  try { const r = await fetch("/api/voices"); if (r.ok) { serverVoices = (await r.json()).voices || []; if (!store.get("voice", "")) store.set("voice", "srv:en-IN-PrabhatNeural"); } } catch { /* offline: browser voices */ }
  fillVoices();
}
if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = fillVoices;
$("#voice-pick")?.addEventListener("change", (e) => { store.set("voice", e.target.value); log("Changed voice", "local", e.target.selectedOptions[0]?.text); });
$("#voice-test")?.addEventListener("click", () => { stopSpeaking(); speakPart("Namaste Babrit, main SAARTHI hoon. Aaj ka din kaisa chal raha hai?"); });

// Sentences are fetched in parallel but always played in order.
const speech = { queue: 0, warned: false, chain: Promise.resolve(), gen: 0, audio: null, fellBack: false };
function speakBrowser(text, gen) {
  return new Promise((done) => {
    if (gen !== speech.gen || !("speechSynthesis" in window)) return done();
    const v = browserVoice(text);
    if (!v && SCRIPT(text) !== "en") {
      if (!speech.warned) { speech.warned = true; log(SCRIPT(text) === "or" ? "No Odia voice on this device" : "No Hindi voice on this device", "local"); }
      return done();
    }
    const u = new SpeechSynthesisUtterance(text);
    if (v) { u.voice = v; u.lang = v.lang; }
    u.rate = 1.03; u.pitch = 0.95;
    u.onend = u.onerror = () => done();
    speechSynthesis.speak(u);
  });
}
function playBlob(blob, gen) {
  return new Promise((done) => {
    if (gen !== speech.gen) return done();
    const url = URL.createObjectURL(blob), a = new Audio(url);
    speech.audio = a;
    if (AC && AC.state === "running") { try { AC.createMediaElementSource(a).connect(outAnalyser); } catch { /* plays normally */ } }
    a.onended = a.onerror = () => { URL.revokeObjectURL(url); speech.audio = null; done(); };
    a.play().catch(() => done());
  });
}
function speakPart(text) {
  text = text.replace(/<[^>]+>/g, "").replace(/[*_`#]/g, "").trim();
  if (!text || !voiceOut) return;
  const gen = speech.gen, sv = serverVoiceFor(text), hit = sv && voiceCache.get(sv + "|" + text);
  const audio = hit ? Promise.resolve(hit) : sv ? fetch("/api/speak", { method: "POST", headers: { "content-type": "application/json", ...auth() }, body: JSON.stringify({ text, voice: sv }) })
    .then((r) => (r.ok ? r.blob() : null)).catch(() => null) : Promise.resolve(null);
  speech.queue++;
  setState("speaking");
  speech.chain = speech.chain.then(async () => {
    const blob = await audio;
    if (blob) await playBlob(blob, gen);
    else {
      if (sv && !speech.fellBack) { speech.fellBack = true; log("Natural voice unavailable, using browser voice", "local"); }
      await speakBrowser(text, gen);
    }
    if (gen === speech.gen) { speech.queue = Math.max(0, speech.queue - 1); if (!speech.queue && !turn) setState("idle"); }
  });
}
// voice lines fetched ahead of time (Raasta prepares every turn before you leave, so guidance works offline)
const voiceCache = new Map();
async function prefetchVoice(texts) {
  for (const raw of texts) {
    const text = raw.replace(/<[^>]+>/g, "").trim(), sv = serverVoiceFor(text);
    if (!sv || voiceCache.has(sv + "|" + text)) continue;
    const r = await fetch("/api/speak", { method: "POST", headers: { "content-type": "application/json", ...auth() }, body: JSON.stringify({ text, voice: sv }) }).catch(() => null);
    if (r?.ok) voiceCache.set(sv + "|" + text, await r.blob());
    if (voiceCache.size > 400) voiceCache.delete(voiceCache.keys().next().value);
  }
}
function speak(text) { speakPart(text); if (!speech.queue && !turn) setState("idle"); }
function stopSpeaking() { speech.gen++; speech.queue = 0; speech.chain = Promise.resolve(); speech.audio?.pause(); speech.audio = null; speechSynthesis?.cancel(); }

// tiny safe formatter for replies: escape first, then bold, inline code, bullet lists, line breaks
function fmt(t) {
  const lines = esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").split("\n");
  let out = "", inList = false;
  for (const l of lines) {
    const m = l.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
    if (m) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${m[1]}</li>`; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    out += l.trim() ? `<p>${l}</p>` : "";
  }
  return out + (inList ? "</ul>" : "");
}

// ---------------- brain connection ----------------
const brain = { online: false, locked: false, checked: false };
let history = store.get("history", []);
let turn = null; // AbortController of the reply in progress
function chip(cls, text) { $("#chip-brain i").className = cls; $("#chip-brain em").textContent = text; }
async function checkBrain() {
  try {
    const r = await fetch("/api/status", { cache: "no-store" });
    if (!r.ok) throw new Error();
    const j = await r.json();
    brain.online = j.brain; brain.locked = j.locked; brain.checked = true; brain.memory = j.memory; brain.stt = j.stt; brain.tts = j.tts; OWNER_NAME = j.owner || OWNER_NAME;
    if (!j.brain) chip("err", "No API key");
    else if (j.locked && !store.get("key", "") && !store.get("session", "")) chip("warn", "Locked");
    else chip("ok", j.mock ? "Mock mode" : "Online");
  } catch {
    brain.online = false; brain.checked = true;
    chip("err", "Offline");
  }
  return brain.online;
}

// ---------------- accounts: owner + family, synced memory, Kavach alerts ----------------
let OWNER_NAME = "Babrit";
function userChip() {
  const c = $("#chip-user");
  c.querySelector("i").className = me ? "ok" : "warn";
  c.querySelector("b").textContent = me ? (me.role === "owner" ? "Owner" : "Family") : "User";
  c.querySelector("em").textContent = me ? me.name : "Log in";
}
async function loadMe(fresh = false) {
  try {
    const r = await api("/api/me");
    if (r.status === 401) { me = null; store.set("session", ""); }
    else if (r.ok) me = await r.json();
  } catch { /* offline: keep going with what this device has */ }
  if (me && synced() && store.get("key", "") && !store.get("session", "")) { // upgrade an old passcode login to a session
    const r = await fetch("/api/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ passcode: store.get("key", "") }) }).catch(() => null);
    if (r?.ok) { store.set("session", (await r.json()).token); store.set("key", ""); }
  }
  userChip();
  if (me?.role === "family" && synced()) enterGhar(); else leaveGhar();
  $("#panel-family").hidden = me?.role !== "owner" || !synced();
  if (synced()) {
    const local = store.get("notes", []).filter((n) => !n.id); // notes saved before memory synced: move them up once
    for (const n of local) await api("/api/notes", { method: "POST", body: JSON.stringify({ text: n.text.slice(0, 300) }) }).catch(() => null);
    await refreshNotes();
    try {
      const r = await api("/api/history");
      if (r.ok) {
        history = (await r.json()).history; store.set("history", history);
        if (fresh || !$("#convo .msg.you")) showPast();
      }
    } catch { /* ignore */ }
    if (me.role === "owner") { loadFamily(); loadAlerts(); loadLife(); loadTg(); loadLive(); loadRaastaCfg(); }
  } else memory();
  return me;
}
function showPast() { // the last few lines from any device, so you can pick up where you left off
  const last = history.slice(-4);
  if (!last.length) return;
  const first = $("#convo").firstChild;
  const frag = document.createDocumentFragment();
  for (const t of last) {
    const d = document.createElement("div");
    d.className = `msg past ${t.role === "user" ? "you" : "sa"}`;
    d.innerHTML = t.role === "user" ? esc(t.content) : `<span class="who">SAARTHI · earlier</span><div class="body">${fmt(t.content)}</div>`;
    frag.appendChild(d);
  }
  $("#convo").insertBefore(frag, first);
}
async function logout(switchUser = false) {
  await fetch("/api/logout", { method: "POST", headers: auth() }).catch(() => {});
  ["session", "key"].forEach((k) => store.set(k, ""));
  store.set("notes", []); store.set("history", []); history = [];
  me = null; userChip(); memory();
  leaveGhar(); $("#panel-tg").hidden = true; $("#panel-family").hidden = true; $("#panel-life").hidden = true; realAgenda = null; agenda(); $("#convo").innerHTML = "";
  log("Logged out on this device", "local");
  await checkBrain();
  if (brain.locked || switchUser) unlockCard(null);
}
$("#chip-user").onclick = () => {
  if (!me) { unlockCard(null); return; }
  const box = say("sa", `You're using SAARTHI as <b>${esc(me.name)}</b>${me.role === "owner" ? " (owner)" : ""}. Memory: ${synced() ? "synced across devices" : "this browser only"}.`);
  box.insertAdjacentHTML("beforeend", `<div class="row kv-actions"><button class="btn" data-a="switch">Switch user</button><button class="btn" data-a="out">Log out</button></div>`);
  box.querySelector('[data-a="switch"]').onclick = () => logout(true);
  box.querySelector('[data-a="out"]').onclick = () => logout();
};

// owner: family logins, their medicines, your number, the reminder clock
const LANG_NAME = { "or-IN": "Odia", "hi-IN": "Hindi", hinglish: "Hinglish", "en-IN": "English" };
const ST_TXT = { taken: "✓ taken", missed: "✗ missed", sent: "asked…", upcoming: "later", unknown: "—" };
async function loadFamily() {
  const r = await api("/api/family").catch(() => null);
  if (!r?.ok) return;
  const j = await r.json(), fam = j.family;
  if (j.owner_phone && !$("#own-phone").value) $("#own-phone").value = j.owner_phone;
  $("#family").innerHTML = fam.length ? fam.map((u) => `<div class="fam" data-uid="${u.id}">
      <div class="fam-h"><b>${esc(u.name)}</b><small>${LANG_NAME[u.lang] || ""} · ${u.consent ? "agreed ✓" : "consent pending"} · ${u.phones ? `${u.phones} phone${u.phones > 1 ? "s" : ""} with reminders` : "reminders not on yet"}</small></div>
      <ul class="meds">${u.today.length ? u.today.map((m) => `<li><span>${esc(m.at)} · ${esc(m.label)}</span><span class="st-${m.status}">${ST_TXT[m.status] || m.status}</span></li>`).join("") : `<li><span>No medicine times yet</span></li>`}</ul>
      ${u.meds.length ? `<div class="hint">${u.meds.map((m) => `${esc(m.at)} ${esc(m.label)} <button class="x" data-rmmed="${m.id}" aria-label="Remove ${esc(m.label)}">✕</button>`).join(" · ")}</div>` : ""}
      <form class="med-add"><input name="label" placeholder="Medicine, e.g. BP tablet" maxlength="60" required><input name="at" type="time" required><button class="btn">Add</button></form>
      <button class="x" data-rm="${u.id}" data-name="${esc(u.name)}">Remove ${esc(u.name)}'s login</button></div>`).join("")
    : `<p class="hint">No family yet. Add Maa and Bapa below.</p>`;
  renderClock(j.clock);
}
function renderClock(c) {
  if (!c) return;
  const url = `${location.origin}/api/cron?key=${c.key}`;
  const ago = c.last ? Math.round((Date.now() / 1000 - c.last) / 60) : null;
  $("#clock-box").innerHTML = c.ok ? `<p class="clock-ok">Running ✓ · last tick ${ago} min ago</p>`
    : `<p class="clock-off">${c.last ? `Stopped · last tick ${ago} min ago` : "Not set up yet"}. Medicine reminders need it.</p>
      <ol><li>Open <a href="https://cron-job.org/en/signup/" target="_blank" rel="noopener">cron-job.org</a> (free) and sign up.</li><li><b>Create cronjob</b> → paste this URL → every <b>5 minutes</b> → Create.</li></ol>
      <div class="wz-copy"><code>${esc(url)}</code><button class="btn" type="button" data-copy="${esc(url)}">Copy</button></div>
      <p class="hint">Keep this link private. It also keeps SAARTHI awake, so replies are instant.</p>`;
}
$("#clock-box").addEventListener("click", (e) => { const c = e.target.closest("[data-copy]"); if (c) { navigator.clipboard?.writeText(c.dataset.copy); c.textContent = "Copied ✓"; } });
$("#family").addEventListener("click", async (e) => {
  const m = e.target.closest("[data-rmmed]");
  if (m) { await api(`/api/care/meds/${m.dataset.rmmed}`, { method: "DELETE" }).catch(() => null); loadFamily(); return; }
  const b = e.target.closest("[data-rm]"); if (!b) return;
  if (b.dataset.confirm !== "1") { b.dataset.confirm = "1"; b.textContent = "Tap again to remove"; return; }
  await api(`/api/family/${b.dataset.rm}`, { method: "DELETE" }).catch(() => null);
  log(`Removed ${b.dataset.name}'s login`, "local"); loadFamily();
});
$("#family").addEventListener("submit", async (e) => {
  const f = e.target.closest(".med-add"); if (!f) return;
  e.preventDefault();
  const uid = +f.closest("[data-uid]").dataset.uid, label = f.label.value.trim(), at = f.at.value;
  const r = await api("/api/care/meds", { method: "POST", body: JSON.stringify({ user_id: uid, label, at }) }).catch(() => null);
  if (r?.ok) { log(`Medicine time added: ${at} ${label}`, "local"); loadFamily(); }
});
$("#phone-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await api("/api/settings/phone", { method: "POST", body: JSON.stringify({ phone: $("#own-phone").value.trim() }) }).catch(() => null);
  e.target.querySelector("button").textContent = r?.ok ? "Saved ✓" : "Check the number";
});
$("#fam-add").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("#fam-name").value.trim(), pin = $("#fam-pin").value.trim(), flang = $("#fam-lang").value;
  const r = await api("/api/family", { method: "POST", body: JSON.stringify({ name, pin, lang: flang }) }).catch(() => null);
  if (r?.ok) {
    $("#fam-name").value = ""; $("#fam-pin").value = "";
    say("sa", `Added <b>${esc(name)}</b>. On their phone: open SAARTHI, tap <b>Family</b>, type <b>${esc(name)}</b> and the PIN. Then add their medicine times here.`);
    log(`Added ${name}'s login`, "local"); loadFamily();
  } else {
    const j = r ? await r.json().catch(() => ({})) : {};
    say("sa", `<p class="err">${esc(typeof j.detail === "string" ? j.detail : "Use a name and a 4-8 digit PIN.")}</p>`);
  }
});

// owner: Raasta settings (optional route key, auto fare guide)
async function loadRaastaCfg() {
  const r = await api("/api/raasta/settings").catch(() => null);
  if (!r?.ok) return;
  const j = await r.json();
  $("#ors-state").textContent = j.ors ? "openrouteservice key saved ✓" : "Using free OpenStreetMap routes (a free openrouteservice key gives better walking & scooty routes)";
  const [lo, hi, mn] = j.fare.split(",");
  $("#fare-lo").value = lo; $("#fare-hi").value = hi; $("#fare-min").value = mn;
}
$("#raasta-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = { fare: `${+$("#fare-lo").value || 15},${+$("#fare-hi").value || 22},${+$("#fare-min").value || 40}` };
  if ($("#ors-key").value.trim()) body.ors_key = $("#ors-key").value.trim();
  const r = await api("/api/raasta/settings", { method: "POST", body: JSON.stringify(body) }).catch(() => null);
  e.target.querySelector("button").textContent = r?.ok ? "Saved ✓" : "Check the values";
  $("#ors-key").value = ""; loadRaastaCfg();
});

// ---------------- SAARTHI Ghar: what Maa and Bapa see ----------------
const GT = {
  "or-IN": { way: "ରାସ୍ତା ଦେଖାଅ", wayS: "କହନ୍ତୁ କୁଆଡେ ଯିବେ", ph: "କହନ୍ତୁ କିମ୍ବା ଲେଖନ୍ତୁ…", hello: "ନମସ୍କାର {name}", scam: "ଠକେଇ ଯାଞ୍ଚ", scamS: "ସନ୍ଦେହଜନକ ମେସେଜ୍ ଦେଖାନ୍ତୁ", call: "{owner} କୁ କଲ୍", callS: "ଗୋଟିଏ ଟ୍ୟାପ୍ ରେ", took: "ଔଷଧ ଖାଇଲି", tookS: "ଟ୍ୟାପ୍ କରି ଜଣାନ୍ତୁ", unwell: "ଦେହ ଭଲ ଲାଗୁନି", unwellS: "{owner} ଙ୍କୁ ଜଣାଇବି",
    meds: "ଆଜିର ଔଷଧ", none: "ଆଜି କୌଣସି ଔଷଧ ସମୟ ନାହିଁ", st: { taken: "✓ ଖାଇଲେ", missed: "✗ ଛାଡ଼ିଗଲା", sent: "ଅପେକ୍ଷା", upcoming: "ବାକି ଅଛି", unknown: "—" },
    push: "ଔଷଧ ମନେ ପକାଇବା ଚାଲୁ କରନ୍ତୁ", pushOn: "✓ ମନେ ପକାଇବା ଚାଲୁ ଅଛି", unwellAsk: "{owner} ଙ୍କୁ ଜଣାଇବି କି?", yesTell: "ହଁ, ଜଣାନ୍ତୁ", no: "ନା",
    unwellSent: "{owner} ଙ୍କୁ ଜଣାଇ ଦେଲି। ସେ ଶୀଘ୍ର କଲ୍ କରିବେ।", tookDone: "ବହୁତ ଭଲ! {label} ଲେଖି ରଖିଲି।", tookNone: "ଏବେ କୌଣସି ଔଷଧ ବାକି ନାହିଁ।", ask: "{label} ଖାଇଲେଣି କି?", yes: "✓ ଖାଇଲି", later: "ପରେ ଖାଇବି",
    cT: "ଆପଣଙ୍କ ଅନୁମତି", cB: "SAARTHI ଆପଣଙ୍କ ଫୋନରୁ {owner} ଙ୍କୁ କେବଳ ଏତିକି ଜଣାଇବ: ଔଷଧ ଖାଇଲେ କି ନାହିଁ, ଠକେଇ ମେସେଜ୍ ଆସିଲେ ସତର୍କ ସୂଚନା, ଆଉ ଦେହ ଭଲ ନଥିଲେ। ଆପଣଙ୍କ ମେସେଜ୍ କିମ୍ବା କଥାବାର୍ତ୍ତା ସେ ଦେଖିପାରିବେ ନାହିଁ। ଯେତେବେଳେ ଚାହିଁବେ ବନ୍ଦ କରିପାରିବେ।", agree: "ହଁ, ଠିକ୍ ଅଛି", noCall: "{owner} ଙ୍କ ନମ୍ବର ଏପର୍ଯ୍ୟନ୍ତ ସେଭ୍ ହୋଇନାହିଁ।" },
  "hi-IN": { way: "रास्ता दिखाओ", wayS: "बताइए कहाँ जाना है", ph: "बोलिए या लिखिए…", hello: "नमस्ते {name}", scam: "धोखा जाँचें", scamS: "शक वाला मैसेज दिखाइए", call: "{owner} को कॉल", callS: "एक टैप में", took: "दवाई ले ली", tookS: "टैप करके बताइए", unwell: "तबीयत ठीक नहीं", unwellS: "{owner} को बताऊँगा",
    meds: "आज की दवाई", none: "आज कोई दवाई का समय नहीं", st: { taken: "✓ ले ली", missed: "✗ छूट गई", sent: "इंतज़ार", upcoming: "बाकी है", unknown: "—" },
    push: "दवाई की याद चालू करें", pushOn: "✓ याद दिलाना चालू है", unwellAsk: "{owner} को बता दूँ?", yesTell: "हाँ, बताइए", no: "नहीं",
    unwellSent: "{owner} को बता दिया। वो जल्दी कॉल करेंगे।", tookDone: "बहुत अच्छा! {label} लिख लिया।", tookNone: "अभी कोई दवाई बाकी नहीं है।", ask: "{label} ले ली क्या?", yes: "✓ ले ली", later: "थोड़ी देर में",
    cT: "आपकी अनुमति", cB: "SAARTHI आपके फ़ोन से {owner} को सिर्फ़ इतना बताएगा: दवाई ली या नहीं, धोखे वाला मैसेज आए तो चेतावनी, और तबीयत ठीक न हो तो। आपके मैसेज या बातचीत वो नहीं देख सकते। जब चाहें बंद कर सकते हैं।", agree: "हाँ, ठीक है", noCall: "{owner} का नंबर अभी सेव नहीं है।" },
  hinglish: { way: "Rasta dikhao", wayS: "Boliye kahan jaana hai", ph: "Boliye ya likhiye…", hello: "Namaste {name}", scam: "Scam check", scamS: "Shak wala message dikhaiye", call: "{owner} ko call", callS: "Ek tap mein", took: "Dawai le li", tookS: "Tap karke bataiye", unwell: "Tabiyat theek nahi", unwellS: "{owner} ko bataunga",
    meds: "Aaj ki dawai", none: "Aaj koi dawai ka time nahi", st: { taken: "✓ Le li", missed: "✗ Chhoot gayi", sent: "Intezaar", upcoming: "Baaki hai", unknown: "—" },
    push: "Dawai ki yaad chaalu karein", pushOn: "✓ Yaad dilana chaalu hai", unwellAsk: "{owner} ko bata doon?", yesTell: "Haan, bataiye", no: "Nahi",
    unwellSent: "{owner} ko bata diya. Woh jaldi call karenge.", tookDone: "Bahut achha! {label} likh liya.", tookNone: "Abhi koi dawai baaki nahi hai.", ask: "{label} le li kya?", yes: "✓ Le li", later: "Thodi der mein",
    cT: "Aapki anumati", cB: "SAARTHI aapke phone se {owner} ko sirf itna batayega: dawai li ya nahi, scam message aaye toh warning, aur tabiyat theek na ho toh. Aapke messages ya baatein woh nahi dekh sakte. Jab chahein band kar sakte hain.", agree: "Haan, theek hai", noCall: "{owner} ka number abhi save nahi hai." },
  "en-IN": { way: "Show the way", wayS: "Say where you want to go", ph: "Speak or type…", hello: "Hello {name}", scam: "Scam check", scamS: "Show a doubtful message", call: "Call {owner}", callS: "One tap", took: "I took my medicine", tookS: "Tap to tell", unwell: "Not feeling well", unwellS: "I'll tell {owner}",
    meds: "Today's medicines", none: "No medicine times today", st: { taken: "✓ Taken", missed: "✗ Missed", sent: "Waiting", upcoming: "Later", unknown: "—" },
    push: "Turn on medicine reminders", pushOn: "✓ Reminders are on", unwellAsk: "Shall I tell {owner}?", yesTell: "Yes, tell him", no: "No",
    unwellSent: "I've told {owner}. He'll call soon.", tookDone: "Well done! I've noted {label}.", tookNone: "No medicine is pending right now.", ask: "Have you taken your {label}?", yes: "✓ Taken", later: "Later",
    cT: "Your permission", cB: "From your phone, SAARTHI tells {owner} only this: whether you took your medicine, a warning if a scam message comes, and if you aren't feeling well. He can't see your messages or conversations. You can turn this off any time.", agree: "Yes, that's fine", noCall: "{owner}'s number isn't saved yet." },
};
const gt = (k, vars = {}) => { const t = GT[me?.lang] || GT["or-IN"]; return (t[k] ?? GT["en-IN"][k] ?? k).replace(/\{(\w+)\}/g, (_, v) => esc(vars[v] ?? (v === "owner" ? me?.owner || OWNER_NAME : v === "name" ? me?.name || "" : ""))); };
function gharRender() {
  $("#g-hello").innerHTML = gt("hello");
  $$(".ghar-lang [data-gl]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.gl === me.lang)));
  const tile = (id, k) => { $(`#${id} b`).innerHTML = gt(k); $(`#${id} span`).innerHTML = gt(k + "S"); };
  tile("g-scam", "scam"); tile("g-way", "way"); tile("g-call", "call"); tile("g-took", "took"); tile("g-unwell", "unwell");
  $("#g-call").href = me.owner_phone ? `tel:${me.owner_phone}` : "#";
  $("#g-meds-h").innerHTML = gt("meds");
  $("#g-c-title").innerHTML = gt("cT"); $("#g-c-body").innerHTML = gt("cB"); $("#g-agree").innerHTML = gt("agree"); $("#g-decline").innerHTML = gt("no");
  $("#g-consent").hidden = !!me.consent;
  $("#g-push").innerHTML = store.get("pushOn", false) ? gt("pushOn") : gt("push");
  $("#q").placeholder = (GT[me.lang] || GT["or-IN"]).ph;
}
async function gharMeds() {
  const r = await api("/api/care/me").catch(() => null);
  if (!r?.ok) return;
  const j = await r.json();
  $("#g-meds").innerHTML = j.today.length ? j.today.map((m) => `<li class="${m.status}"><span>${esc(m.at)} · ${esc(m.label)}</span><em>${((GT[me?.lang] || GT["or-IN"]).st)[m.status] || ""}</em></li>`).join("") : `<li><span>${gt("none")}</span></li>`;
}
async function enterGhar() {
  document.body.classList.add("ghar"); $("#ghar").hidden = false;
  setLang(me.lang); gharRender(); gharMeds();
}
function leaveGhar() { document.body.classList.remove("ghar"); $("#ghar").hidden = true; }
$$(".ghar-lang [data-gl]").forEach((b) => (b.onclick = async () => {
  me.lang = b.dataset.gl; setLang(me.lang); gharRender(); gharMeds();
  api("/api/care/lang", { method: "POST", body: JSON.stringify({ lang: me.lang }) }).catch(() => {});
}));
$("#g-agree").onclick = async () => { await api("/api/care/consent", { method: "POST", body: JSON.stringify({ yes: true }) }).catch(() => null); me.consent = true; gharRender(); log("Family consent given", "local"); };
$("#g-decline").onclick = async () => { await api("/api/care/consent", { method: "POST", body: JSON.stringify({ yes: false }) }).catch(() => null); $("#g-consent").hidden = true; };
$("#g-scam").onclick = () => kavachCard();
$("#g-way").onclick = () => openRaasta();
$("#g-call").onclick = (e) => { if (!me.owner_phone) { e.preventDefault(); say("sa", gt("noCall")); } };
$("#g-took").onclick = async () => {
  const r = await api("/api/care/taken", { method: "POST" }).catch(() => null);
  const j = r?.ok ? await r.json() : {};
  const msg = j.ok ? gt("tookDone", { label: j.label }) : gt("tookNone");
  say("sa", msg); speakPart(msg.replace(/<[^>]+>/g, "")); gharMeds();
};
$("#g-unwell").onclick = () => {
  const box = say("sa", gt("unwellAsk"));
  box.insertAdjacentHTML("beforeend", `<div class="row" style="margin-top:10px"><button class="btn go big" data-a="y">${gt("yesTell")}</button><button class="btn big" data-a="n">${gt("no")}</button></div>`);
  box.querySelector('[data-a="n"]').onclick = () => box.querySelector(".row").remove();
  box.querySelector('[data-a="y"]').onclick = async () => {
    box.querySelector(".row").remove();
    await api("/api/care/unwell", { method: "POST" }).catch(() => null);
    const msg = gt("unwellSent"); say("sa", msg); speakPart(msg);
  };
};
$("#g-push").onclick = () => enablePush($("#g-push"), gt("pushOn"));
async function careAsk(token) { // opened from a reminder notification
  const card = $("#g-ask");
  const label = (await (await api("/api/care/me")).json()).today.find((m) => m.status === "sent")?.label || "";
  card.hidden = false;
  card.innerHTML = `<b>${gt("ask", { label })}</b><div class="row"><button class="btn go big" data-w="taken">${gt("yes")}</button><button class="btn big" data-w="later">${gt("later")}</button></div>`;
  card.onclick = async (e) => {
    const b = e.target.closest("[data-w]"); if (!b) return;
    await fetch("/api/care/answer", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ token, what: b.dataset.w }) }).catch(() => null);
    card.hidden = true; gharMeds();
    if (b.dataset.w === "taken") { const msg = gt("tookDone", { label }); say("sa", msg); speakPart(msg); }
  };
}

// owner: Kavach alerts from family
const announced = new Set(store.get("announced", []));
async function loadAlerts() {
  if (me?.role !== "owner" || !synced()) return;
  const r = await api("/api/alerts?all=true").catch(() => null);
  if (!r?.ok) return;
  const all = (await r.json()).alerts, fresh = all.filter((a) => !a.seen);
  $("#alert-count").textContent = fresh.length ? `${fresh.length} new` : "no new alerts";
  const when = (t) => new Date(t * 1000).toLocaleString("en-IN", { timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  $("#alerts").innerHTML = all.length ? all.slice(0, 8).map((a) => `<li class="${a.risk === "high" ? "high" : ""}"><time>${when(a.created)}</time><b>${esc(a.name)}: ${a.risk === "high" ? "HIGH RISK" : "Suspicious"}${a.scam_type ? ` · ${esc(a.scam_type)}` : ""}</b><span>${esc(a.headline || "")}</span>${a.seen ? "" : `<br><button class="seen" data-seen="${a.id}">Mark as handled</button>`}</li>`).join("")
    : `<li class="empty">Nothing flagged. When family checks a risky message with Kavach, it shows here.</li>`;
  for (const a of fresh) {
    if (announced.has(a.id)) continue;
    announced.add(a.id);
    const d = say("sa", `<b>Kavach alert.</b> ${esc(a.name)} checked a ${a.risk === "high" ? "<b>high-risk</b>" : "suspicious"} message${a.scam_type ? ` (${esc(a.scam_type)})` : ""} at ${when(a.created)}. ${esc(a.headline || "")} Call ${esc(a.name)} and make sure they don't pay or share any code.`);
    d.classList.add("alert-msg");
    speakPart(`Kavach alert. ${a.name} checked a ${a.risk === "high" ? "high risk" : "suspicious"} message. Please call ${a.name}.`);
  }
  store.set("announced", [...announced].slice(-100));
}
$("#alerts").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-seen]"); if (!b) return;
  await api("/api/alerts/seen", { method: "POST", body: JSON.stringify({ ids: [+b.dataset.seen] }) }).catch(() => null);
  loadAlerts();
});
setInterval(() => { if (document.visibilityState === "visible") loadAlerts(); }, 60000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") loadAlerts(); });

// owner: phone notifications
const b64ToBytes = (b64) => { const s = atob((b64 + "=".repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(s, (c) => c.charCodeAt(0)); };
async function enablePush(btn, okText) {
  const note = (t) => { btn.textContent = t; };
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) { note("This browser can't show alerts. Use Chrome, or install SAARTHI first"); return; }
    if ((await Notification.requestPermission()) !== "granted") { note("Notifications are blocked. Allow them in site settings, then tap again"); return; }
    const reg = await navigator.serviceWorker.ready;
    const { key } = await (await fetch("/api/push/key")).json();
    if (!key) { note("Alerts aren't set up on the server yet"); return; }
    const old = await reg.pushManager.getSubscription(); if (old) await old.unsubscribe();
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(key) });
    const r = await api("/api/push/subscribe", { method: "POST", body: JSON.stringify({ subscription: sub.toJSON() }) });
    if (!r.ok) throw new Error(`server said ${r.status}`);
    const t = await (await api("/api/push/test", { method: "POST" })).json();
    note(t.sent ? okText : "Saved, but the test alert didn't go through");
    store.set("pushOn", true); log("Turned on notifications on this device", "local");
  } catch (e) { note(`Couldn't turn alerts on: ${e.message}`); }
}
$("#push-on").onclick = () => enablePush($("#push-on"), "Alerts are on ✓ (a test alert was sent)");
if (store.get("pushOn", false)) $("#push-on").textContent = "Alerts are on ✓ (tap to re-check)";


// ---------------- KAAGAZ + VACHAN: bills, renewals and promises from Gmail; real calendar; morning brief ----------------
const LIFE = { status: null, items: [], busy: false };
function daysTo(d) { const t = new Date(new Date().toLocaleString("en-US", { timeZone: TZ })); t.setHours(0, 0, 0, 0); return Math.round((new Date(d + "T00:00:00") - t) / 86400000); }
function whenTxt(d) { if (!d) return "no date"; const n = daysTo(d); return n < 0 ? `overdue ${-n}d` : n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days · ${new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`; }
async function loadLife() {
  const panel = $("#panel-life");
  if (me?.role !== "owner" || !synced()) { panel.hidden = true; return; }
  panel.hidden = false;
  const r = await api("/api/google/status").catch(() => null);
  if (!r?.ok) return;
  LIFE.status = await r.json();
  $("#life-off").hidden = LIFE.status.connected; $("#life-on").hidden = !LIFE.status.connected;
  if (!LIFE.status.connected) { $("#life-count").textContent = "not connected"; return; }
  $("#g-who").innerHTML = `Reading ${esc(LIFE.status.email || "your Gmail")} (read-only). <button class="linkish" id="g-off" type="button">Disconnect</button>`;
  $("#g-off").onclick = disconnectGoogle;
  const l = await api("/api/life").catch(() => null);
  if (l?.ok) { const j = await l.json(); LIFE.items = j.items; LIFE.status.scanned = j.scanned; renderLife(); }
  loadCalendar();
  if (Date.now() / 1000 - (LIFE.status.scanned || 0) > 6 * 3600) scanLife(true);
}
function renderLife() {
  const bills = LIFE.items.filter((i) => i.kind === "bill" || i.kind === "renewal");
  const proms = LIFE.items.filter((i) => i.kind.startsWith("promise"));
  const soon = LIFE.items.filter((i) => i.due && daysTo(i.due) <= 3).length;
  $("#life-count").textContent = `${LIFE.items.length} open${soon ? ` · ${soon} due soon` : ""}`;
  $("#life-when").textContent = LIFE.status?.scanned ? `scanned ${new Date(LIFE.status.scanned * 1000).toLocaleString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", day: "numeric", month: "short", hour12: false })}` : "not scanned yet";
  const row = (i) => {
    const n = i.due ? daysTo(i.due) : 99, cls = n < 0 ? "late" : n <= 3 ? "soon" : "";
    const label = { bill: "Bill", renewal: "Renewal", promise_mine: "You promised", promise_theirs: "They promised" }[i.kind];
    return `<li class="${cls}"><b>${esc(i.title)}${i.amount ? ` · ${esc(i.amount)}` : ""}</b><span class="meta">${label}${i.who ? ` · ${esc(i.who)}` : ""} · ${whenTxt(i.due)}</span>
      <div class="acts">${i.due && n >= 0 ? `<button class="cal" data-cal="${i.id}">Add to calendar</button>` : ""}<button data-done="${i.id}">${i.kind.startsWith("promise") ? "Done" : "Paid / done"}</button><button data-hide="${i.id}">Not relevant</button></div></li>`;
  };
  $("#life-bills").innerHTML = bills.length ? bills.map(row).join("") : `<li class="empty">No bills or renewals found yet.</li>`;
  $("#life-promises").innerHTML = proms.length ? proms.map(row).join("") : `<li class="empty">No open promises.</li>`;
}
async function scanLife(quiet = false) {
  if (LIFE.busy) return;
  if (!LIFE.status?.connected) { if (!quiet) openWizard(); return; }
  LIFE.busy = true; $("#life-scan").textContent = "Reading your Gmail…"; $("#life-scan").disabled = true;
  if (!quiet) setState("thinking", "Reading your Gmail for bills and promises");
  try {
    const r = await api("/api/life/scan", { method: "POST" });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || `HTTP ${r.status}`);
    LIFE.items = j.items; LIFE.status.scanned = Math.floor(Date.now() / 1000); renderLife();
    log(`Scanned ${j.emails} emails`, "read", j.added ? `${j.added} new item${j.added === 1 ? "" : "s"}` : "nothing new");
    if (!quiet) { say("sa", j.added ? `Read ${j.new_emails} new emails and found <b>${j.added}</b> new item${j.added === 1 ? "" : "s"}. They're in Kaagaz &amp; Vachan.` : `Read ${j.new_emails} new emails. Nothing new to track.`); setState("idle"); }
  } catch (e) {
    if (!quiet) { say("sa", `<p class="err">${esc(e.message)}</p>`); setState("idle"); }
    log("Gmail scan failed", "local", e.message);
  } finally { LIFE.busy = false; $("#life-scan").textContent = "Scan Gmail"; $("#life-scan").disabled = false; }
}
$("#life-scan").onclick = () => scanLife();
$("#g-wizard").onclick = () => openWizard();
$("#panel-life").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-cal],[data-done],[data-hide]"); if (!b) return;
  if (b.dataset.cal) {
    b.disabled = true; b.textContent = "Adding…";
    const r = await api(`/api/life/${b.dataset.cal}/calendar`, { method: "POST" }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    b.textContent = r?.ok ? "On your calendar ✓" : "Couldn't add"; if (!r?.ok) b.title = j.detail || "";
    if (r?.ok) { log("Added to Google Calendar", "write", b.closest("li").querySelector("b").textContent); loadCalendar(); }
    return;
  }
  const id = b.dataset.done || b.dataset.hide;
  const r = await api(`/api/life/${id}`, { method: "POST", body: JSON.stringify({ status: b.dataset.done ? "done" : "dismissed" }) }).catch(() => null);
  if (r?.ok) { LIFE.items = (await r.json()).items; renderLife(); }
});
async function loadCalendar() {
  const r = await api("/api/calendar").catch(() => null);
  if (!r?.ok) return;
  const j = await r.json();
  if (j.connected) { realAgenda = j.events; agenda(); }
}
async function disconnectGoogle(e) {
  const b = e.target;
  if (b.dataset.confirm !== "1") { b.dataset.confirm = "1"; b.textContent = "Tap again to disconnect"; return; }
  await api("/api/google/disconnect", { method: "POST" }).catch(() => null);
  realAgenda = null; agenda(); log("Disconnected Google", "local"); loadLife();
}

async function runBrief() {
  setState("thinking", "Putting your brief together");
  const box = say("sa", `<span class="muted">Checking your calendar, Gmail items, family alerts and the weather…</span>`);
  box.classList.add("brief-card"); box.querySelector(".who").textContent = "SAARTHI · Brief";
  try {
    const r = await api("/api/brief", { method: "POST", body: JSON.stringify({ lang }) });
    if (r.status === 401) { box.remove(); unlockCard(null, runBrief); return; }
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || `HTTP ${r.status}`);
    const f = j.facts || {}, chips = [];
    if (f.calendar) chips.push(`${f.calendar.length} event${f.calendar.length === 1 ? "" : "s"} today`);
    if (f.bills_due?.length) chips.push(`${f.bills_due.length} due this week`);
    if (f.promises_mine?.length) chips.push(`${f.promises_mine.length} promise${f.promises_mine.length === 1 ? "" : "s"} due`);
    if (f.family_alerts?.length) chips.push(`${f.family_alerts.length} family alert${f.family_alerts.length === 1 ? "" : "s"}`);
    if (me?.role === "owner" && f.google === false) chips.push("Google not connected");
    box.querySelector(".muted")?.remove();
    box.insertAdjacentHTML("beforeend", `<div class="body">${fmt(j.text)}</div>${chips.length ? `<div class="facts">${chips.map((c) => `<span>${esc(c)}</span>`).join("")}</div>` : ""}`);
    remember("assistant", j.text);
    for (const part of j.text.split(/(?<=[.!?।])\s+/)) speakPart(part);
    if (!speech.queue) setState("idle");
    log("Morning brief", "read", chips.join(" · "));
  } catch (e) {
    box.querySelector(".muted")?.remove();
    box.insertAdjacentHTML("beforeend", `<p class="err">${esc(e.message)}</p>`); setState("idle");
  }
}

// ---------------- Telegram: your private SAARTHI bot ----------------
async function loadTg() {
  const panel = $("#panel-tg");
  if (me?.role !== "owner" || !synced()) { panel.hidden = true; return; }
  panel.hidden = false;
  const r = await api("/api/telegram").catch(() => null);
  if (!r?.ok) return;
  const j = await r.json();
  $("#tg-off").hidden = j.connected; $("#tg-on").hidden = !j.connected;
  $("#tg-state").textContent = j.connected ? `@${j.bot}` : "not connected";
  if (!j.connected) return;
  $("#tg-people").innerHTML = j.people.map((p) => `<li data-uid="${p.id}"><span>${esc(p.name)}${p.role === "owner" ? " (you)" : ""}</span>${p.linked
    ? `<span><span class="ok">linked ✓</span> <button class="x" data-tgunlink="${p.id}">Unlink</button></span>` : `<button data-tglink="${p.id}">Get link</button>`}</li>`).join("");
}
$("#tg-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const b = e.target.querySelector("button"); b.disabled = true; b.textContent = "Connecting…";
  const r = await api("/api/telegram/setup", { method: "POST", body: JSON.stringify({ token: $("#tg-token").value.trim(), origin: location.origin }) }).catch(() => null);
  const j = r ? await r.json().catch(() => ({})) : {};
  b.disabled = false; b.textContent = "Connect";
  if (r?.ok) { $("#tg-token").value = ""; log(`Telegram bot @${j.bot} connected`, "local"); say("sa", `Telegram connected: <b>@${esc(j.bot)}</b>. Now tap <b>Get link</b> next to your name to link your own Telegram.`); loadTg(); }
  else $("#tg-msg").innerHTML = `<span class="err">${esc(typeof j.detail === "string" ? j.detail : "That doesn't look like a bot token (numbers:letters).")}</span>`;
});
$("#tg-people").addEventListener("click", async (e) => {
  const l = e.target.closest("[data-tglink]"), u = e.target.closest("[data-tgunlink]"), c = e.target.closest("[data-copy]");
  if (c) { navigator.clipboard?.writeText(c.dataset.copy); c.textContent = "Copied ✓"; return; }
  if (u) { await api("/api/telegram/unlink", { method: "POST", body: JSON.stringify({ user_id: +u.dataset.tgunlink }) }).catch(() => null); loadTg(); return; }
  if (!l) return;
  const r = await api("/api/telegram/link", { method: "POST", body: JSON.stringify({ user_id: +l.dataset.tglink }) }).catch(() => null);
  if (!r?.ok) return;
  const { url } = await r.json(), li = l.closest("li");
  l.remove();
  li.insertAdjacentHTML("beforeend", `<div class="wz-copy"><code>${esc(url)}</code><button class="btn" type="button" data-copy="${esc(url)}">Copy</button><a class="btn" href="${esc(url)}" target="_blank" rel="noopener" style="line-height:34px;text-decoration:none">Open</a></div>`);
  li.style.flexWrap = "wrap";
});
$("#tg-off-btn").onclick = async (e) => {
  const b = e.target;
  if (b.dataset.confirm !== "1") { b.dataset.confirm = "1"; b.textContent = "Tap again to disconnect"; return; }
  await api("/api/telegram/disconnect", { method: "POST" }).catch(() => null); loadTg();
};

// ---------------- the Connect Google wizard: 5 guided steps, done once ----------------
const WZ = { step: 0 };
const redirectUri = () => `${location.origin}/oauth/google/callback`;
const copyBox = (txt) => `<div class="wz-copy"><code>${esc(txt)}</code><button class="btn" type="button" data-copy="${esc(txt)}">Copy</button></div>`;
const extLink = (href, label, go = false) => `<a class="btn${go ? " go" : ""}" href="${href}" target="_blank" rel="noopener">${label} ↗</a>`;
const WZ_STEPS = [
  { title: "Before we start", body: () => `<p>SAARTHI will read your Gmail to find <b>bills, renewals and promises</b>, and show your <b>calendar</b>. It never sends, deletes or changes an email. It adds a calendar event only when you press <b>Add to calendar</b>. It keeps one line per item (title, amount, date), never the email itself.</p>
      <ol><li>Make the SAARTHI repo <b>private</b> first: Settings → General → Danger Zone → Change visibility → Private.</li><li>Use the Google account whose Gmail SAARTHI should read, in this browser.</li></ol>
      ${extLink("https://github.com/babriteast-business/saarthi/settings", "Open repo settings")}` },
  { title: "Create a Google Cloud project", body: () => `<ol><li>Open the link and sign in with <b>your Gmail account</b>.</li><li>Project name: <b>SAARTHI</b> → <b>Create</b>.</li><li>Wait for the bell icon to say it's ready, then make sure <b>SAARTHI</b> is the project shown at the top.</li></ol>
      ${extLink("https://console.cloud.google.com/projectcreate", "Create the project", true)}<p class="hint">Free. No card needed for this.</p>` },
  { title: "Turn on Gmail and Calendar", body: () => `<p>In the SAARTHI project, open each link and press <b>Enable</b>.</p>
      ${extLink("https://console.cloud.google.com/apis/library/gmail.googleapis.com", "Gmail API")} ${extLink("https://console.cloud.google.com/apis/library/calendar-json.googleapis.com", "Google Calendar API")}` },
  { title: "Create SAARTHI's private Google key", body: () => `<ol><li>Open <b>Personal mode</b> setup. Personal mode means only <b>your</b> Google account can ever connect: no "unverified app" warning and no weekly logout.</li>
      <li>App name: <b>SAARTHI</b>. Application type: <b>Web application</b>.</li><li>Under <b>Authorized redirect URIs</b>, add exactly:</li></ol>${copyBox(redirectUri())}
      <ol start="4"><li>Create, then copy the <b>Client ID</b> and <b>Client secret</b> into the boxes below.</li></ol>
      ${extLink("https://console.cloud.google.com/auth/overview/personal", "Open Personal mode setup", true)}
      <label>Client ID<input id="wz-id" placeholder="…apps.googleusercontent.com" autocomplete="off" spellcheck="false"></label>
      <label>Client secret<input id="wz-secret" type="password" placeholder="GOCSPX-…" autocomplete="off"></label>
      <p id="wz-msg" class="hint">Stored encrypted in SAARTHI's database. Never shown again.</p>`,
    next: async () => {
      const id = $("#wz-id").value.trim(), secret = $("#wz-secret").value.trim();
      if (!id && LIFE.status?.configured) return true;
      const r = await api("/api/google/config", { method: "POST", body: JSON.stringify({ client_id: id, client_secret: secret }) }).catch(() => null);
      if (r?.ok) { LIFE.status = { ...(LIFE.status || {}), ...(await r.json()) }; return true; }
      $("#wz-msg").className = "err"; $("#wz-msg").textContent = "That doesn't look right. The Client ID ends with .apps.googleusercontent.com.";
      return false;
    } },
  { title: "Connect", body: () => `<p>Press <b>Connect with Google</b>, choose the same Google account, and allow access. You'll come straight back here and SAARTHI will read your recent email for the first time.</p>
      <p class="hint">If Google says "redirect_uri_mismatch", go back one step and check the redirect address was pasted exactly.</p><p id="wz-msg"></p>`,
    nextLabel: "Connect with Google",
    next: async () => {
      const r = await api("/api/google/start", { method: "POST", body: JSON.stringify({ origin: location.origin }) }).catch(() => null);
      const j = r ? await r.json().catch(() => ({})) : {};
      if (r?.ok && j.url) { location.href = j.url; return false; }
      $("#wz-msg").className = "err"; $("#wz-msg").textContent = j.detail || "Couldn't start. Check step 4.";
      return false;
    } },
];
function wzRender() {
  const st = WZ_STEPS[WZ.step];
  $("#wz-n").textContent = WZ.step + 1;
  $("#wz-rail").innerHTML = WZ_STEPS.map((_, i) => `<li class="${i < WZ.step ? "done" : i === WZ.step ? "on" : ""}"></li>`).join("");
  $("#wz-title").textContent = st.title;
  $("#wz-body").innerHTML = st.body();
  $("#wz-back").style.visibility = WZ.step ? "visible" : "hidden";
  $("#wz-next").textContent = st.nextLabel || "Done, next";
}
function openWizard(step) {
  if (me?.role !== "owner") { say("sa", `Only ${esc(OWNER_NAME)} can connect Google.`); return; }
  WZ.step = step ?? (LIFE.status?.configured ? 4 : 0);
  $("#wizard").hidden = false; wzRender();
}
const closeWizard = () => { $("#wizard").hidden = true; };
$("#wz-x").onclick = closeWizard;
$("#wizard").addEventListener("click", (e) => {
  if (e.target === $("#wizard")) closeWizard();
  const c = e.target.closest("[data-copy]");
  if (c) { navigator.clipboard?.writeText(c.dataset.copy); c.textContent = "Copied ✓"; }
});
$("#wz-back").onclick = () => { WZ.step = Math.max(0, WZ.step - 1); wzRender(); };
$("#wz-next").onclick = async () => {
  const st = WZ_STEPS[WZ.step], b = $("#wz-next");
  b.disabled = true;
  const ok = st.next ? await st.next() : true;
  b.disabled = false;
  if (ok && WZ.step < WZ_STEPS.length - 1) { WZ.step++; wzRender(); }
};

const TOOL_LABEL = { weather: "Checking the weather", news: "Reading the headlines", wiki: "Looking it up on Wikipedia", web: "Searching the web" };

// ---------------- local skills: instant, private, and the fallback when the brain is offline ----------------
const SITES = { youtube: "https://youtube.com", github: "https://github.com", gmail: "https://mail.google.com", google: "https://google.com", linkedin: "https://linkedin.com", render: "https://dashboard.render.com", claude: "https://claude.ai", whatsapp: "https://web.whatsapp.com", calendar: "https://calendar.google.com", drive: "https://drive.google.com" };
function saveNote(text) {
  const n = store.get("notes", []); n.push({ text, at: Date.now() }); store.set("notes", n); memory();
  if (synced()) api("/api/notes", { method: "POST", body: JSON.stringify({ text: text.slice(0, 300) }) })
    .then(async (r) => { if (r.ok) { store.set("notes", (await r.json()).notes); memory(); } }).catch(() => {});
}
function openSite(name) {
  name = name.trim().replace(/[.!?]$/, "").toLowerCase();
  return SITES[name] || (/^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(name) ? (name.startsWith("http") ? name : "https://" + name) : null);
}
const COMMAND_SKILLS = [ // exact commands: handled on the device even when the brain is online
  { re: /^(?:saarthi[,\s]+)?(?:take me to|navigate to|directions? to|route to|show (?:me )?the way to|rasta dikhao|raasta dikhao|ରାସ୍ତା ଦେଖାଅ)\s+(.+?)[.!?।]?$/i, run: (m) => { openRaasta(m[1]); return { silent: true }; } },
  { re: /^(?:saarthi[,\s]+)?(.+?)\s+(?:le chalo|ले चलो|ka rasta|ka raasta|का रास्ता|kaise jaun|kaise jaaun|कैसे जाऊँ|jaana hai|jana hai|जाना है|କେମିତି ଯିବି|ଯିବି|ନେଇ ଚାଲ|ଚାଲ)[.!?।]?$/i, run: (m) => { openRaasta(m[1]); return { silent: true }; } },
  { re: /^(?:saarthi[,\s]+)?(?:ghar chalo|ghar le chalo|take me home|घर चलो|ଘର ଚାଲ)[.!?।]?$/i, run: () => { openRaasta("ghar"); return { silent: true }; } },
  { re: /^(?:raasta|rasta|maps?|navigation|navigate|ରାସ୍ତା|रास्ता)$/i, run: () => { openRaasta(); return { silent: true }; } },
  { re: /^(?:i'?m lost|i am lost|main (?:kho|bhatak) gaya|main (?:kho|bhatak) gayi|rasta bhool gaya|मैं भटक गया|ମୁଁ ବାଟ ହରାଇଛି)[.!?।]?$/i, run: () => { imLost(); return { silent: true }; } },
  { re: /^(brief me|morning brief|my brief|daily brief|aaj ka brief|good morning saarthi|what'?s (on )?today)[.!?]?$/i, run: () => { runBrief(); return { silent: true }; } },
  { re: /^(kavach|scam check|check (this|a message)|is this (a )?scam\??)[:\s-]*([\s\S]*)$/i, run: (m) => { m[4].trim() ? runKavach({ text: m[4] }) : kavachCard(); return { silent: true }; } },
  { re: /^(remember|note|yaad rakh(o|na)?)\s+(that\s+)?(.+)/i, run: (m) => { saveNote(m[4]); return { text: `Noted. I'll remember that ${esc(m[4])}.`, steps: [synced() ? "Saved to your memory (all your devices)" : "Saved a note in this browser"], kind: "local", what: "Saved a note", detail: m[4] }; } },
  { re: /^(what do you remember|show (me )?my notes|my notes)\??$/i, run: () => { const n = store.get("notes", []); return { text: n.length ? `You asked me to remember: ${n.map((x) => esc(x.text)).join("; ")}.` : "You haven't asked me to remember anything yet.", steps: [synced() ? "Read your synced notes" : "Read notes stored in this browser"], kind: "local", what: "Read notes" }; } },
  { re: /^(open|launch|khol(o)?)\s+(\S+(\s\S+)?)$/i, run: (m) => { const url = openSite(m[3]); if (!url) return null; return { text: `Ready to open <b>${esc(url)}</b>.`, steps: ["Matched site name", "Waiting for your approval"], kind: "write", what: `Open ${url}`, confirm: confirmOpen(url) }; } },
  { re: /^(search|google|dhoondo)\s+(for\s+)?(.+)/i, run: (m) => ({ text: `Ready to search the web for <b>${esc(m[3])}</b>.`, steps: ["Built a search URL", "Waiting for your approval"], kind: "write", what: "Web search", confirm: confirmSearch(m[3]) }) },
];
const OFFLINE_SKILLS = [ // looser matches, only when the brain can't be reached
  { re: /\b(time|samay)\b/i, run: () => ({ text: `It's ${fmtTime(new Date())} in India.`, steps: ["Read device clock (IST)"], kind: "local", what: "Read the clock" }) },
  { re: /\b(date|day|today)\b/i, run: () => ({ text: `Today is ${new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: TZ })}.`, steps: ["Read device calendar date"], kind: "local", what: "Read the date" }) },
  { re: /\b(status|system|battery|how are you)\b/i, run: () => ({ text: `All systems steady, but my brain is offline. ${navigator.onLine ? "Network is online" : "Network is offline"}.`, steps: ["Read network state"], kind: "local", what: "Checked system status" }) },
  { re: /\b(hello|hi|namaste|hey)\b/i, run: () => ({ text: "Namaste. My brain is offline right now, so I can tell the time, keep notes, open sites and search.", steps: [], kind: "local", what: "Greeted you" }) },
];
function confirmOpen(url) { return { label: `Open <code>${esc(url)}</code> in a new tab?`, go: () => { open(url, "_blank", "noopener"); log(`Opened ${url}`, "write"); } }; }
function confirmSearch(q) { return { label: `Search Google for <code>${esc(q)}</code>?`, go: () => { open("https://www.google.com/search?q=" + encodeURIComponent(q), "_blank", "noopener"); log(`Searched: ${q}`, "write"); } }; }

function addConfirm(box, c) {
  const wrap = document.createElement("div");
  wrap.className = "confirm";
  wrap.innerHTML = `<p>${c.label}</p><div class="row"><button class="btn go">Approve</button><button class="btn">Cancel</button></div>`;
  box.appendChild(wrap);
  const [go, no] = $$(".btn", wrap);
  go.onclick = () => { c.go(); wrap.innerHTML = `<p>Done.</p>`; };
  no.onclick = () => { wrap.innerHTML = `<p>Cancelled.</p>`; log("Cancelled an action", "local"); };
}
function stepsHtml(steps) {
  return steps.length ? `<details><summary>${steps.length} step${steps.length > 1 ? "s" : ""}</summary><ol>${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></details>` : "";
}
function localReply(res) {
  const box = say("sa", res.text, stepsHtml(res.steps));
  log(res.what, res.kind, res.detail);
  if (res.confirm) addConfirm(box, res.confirm);
  speak(res.text);
}
function remember(role, content) {
  history.push({ role, content }); history = history.slice(-20); store.set("history", history);
}


// ---------------- KAVACH: family scam shield ----------------
const RISK = {
  high: { label: "HIGH RISK", cls: "risk-high", say: { hinglish: "Savdhaan! Yeh scam lag raha hai.", "en-IN": "Careful. This looks like a scam.", "hi-IN": "सावधान! यह धोखा लग रहा है।", "or-IN": "ସାବଧାନ! ଏହା ଠକେଇ ଭଳି ଲାଗୁଛି।" } },
  suspicious: { label: "SUSPICIOUS", cls: "risk-mid", say: { hinglish: "Isme khatre ke nishaan hain, pehle verify karo.", "en-IN": "This has red flags. Verify first.", "hi-IN": "इसमें खतरे के संकेत हैं, पहले जाँच करें।", "or-IN": "ଏଥିରେ ବିପଦ ସଙ୍କେତ ଅଛି, ପ୍ରଥମେ ଯାଞ୍ଚ କରନ୍ତୁ।" } },
  low: { label: "LOW RISK · STILL VERIFY", cls: "risk-low", say: { hinglish: "Koi bada red flag nahi mila, phir bhi verify karke hi kuch karna.", "en-IN": "No clear red flags, but still verify.", "hi-IN": "कोई बड़ा खतरा नहीं दिखा, फिर भी जाँच लें।", "or-IN": "କୌଣସି ବଡ଼ ବିପଦ ଦେଖାଗଲା ନାହିଁ, ତଥାପି ଯାଞ୍ଚ କରନ୍ତୁ।" } },
};
function fileToDataUrl(file) {
  return new Promise((res, rej) => {
    if (file.size > 6e6) return rej(new Error("Screenshot is too big (max 6 MB)."));
    const r = new FileReader(); r.onload = () => res(r.result); r.onerror = () => rej(r.error); r.readAsDataURL(file);
  });
}
function kavachCard(prefill = "") {
  const box = say("sa", `<b>Kavach</b> · paste the suspicious message or link, or add a screenshot. I'll tell you if it's a scam.`);
  box.insertAdjacentHTML("beforeend", `<form class="kavach-in">
    <label class="sr" for="kv-text">Message to check</label>
    <textarea id="kv-text" rows="4" placeholder="Paste the SMS, WhatsApp message, email or link here">${esc(prefill)}</textarea>
    <div class="row"><label class="btn"><input type="file" accept="image/*" hidden>Add screenshot</label><span class="kv-file"></span>
    <span class="spacer"></span><button class="btn go">Check with Kavach</button></div></form>`);
  const f = box.querySelector("form"), ta = f.querySelector("textarea"), fileIn = f.querySelector("input[type=file]");
  let image = null;
  const setImage = async (file) => { try { image = await fileToDataUrl(file); f.querySelector(".kv-file").textContent = "Screenshot added ✓"; } catch (e) { f.querySelector(".kv-file").textContent = e.message; } };
  fileIn.onchange = () => fileIn.files[0] && setImage(fileIn.files[0]);
  ta.addEventListener("paste", (e) => { const it = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/")); if (it) { e.preventDefault(); setImage(it.getAsFile()); } });
  f.onsubmit = (e) => { e.preventDefault(); if (!ta.value.trim() && !image) { ta.focus(); return; } f.remove(); runKavach({ text: ta.value, image }); };
  ta.focus();
}
async function runKavach(payload) {
  setState("thinking", payload.image ? "Kavach is reading the screenshot…" : "Kavach is checking…");
  if (payload.text) say("you", `Check: ${payload.text.slice(0, 280)}${payload.text.length > 280 ? "…" : ""}`);
  else if (payload.image) say("you", "Check this screenshot");
  const box = say("sa", "");
  try {
    const r = await fetch("/api/kavach", { method: "POST", headers: { "content-type": "application/json", ...auth() }, body: JSON.stringify({ ...payload, lang }) });
    if (r.status === 401) { box.remove(); unlockCard(null, () => runKavach(payload)); return; }
    const v = await r.json();
    if (!r.ok || v.error) throw new Error(v.error || v.detail || `Error ${r.status}`);
    const R = RISK[v.risk] || RISK.suspicious;
    const flagged = (v.links || []).filter((l) => l.flags.length);
    box.classList.add("kavach-out", R.cls);
    box.innerHTML = `<span class="who">KAVACH</span>
      <div class="risk-badge">${R.label}${v.scam_type && v.risk !== "low" ? ` · ${esc(v.scam_type)}` : ""}</div>
      <p class="kv-head">${esc(v.headline || R.say[lang] || R.say.hinglish)}</p>
      ${v.reasons?.length ? `<h4>Why</h4><ul>${v.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${flagged.length ? `<h4>Links</h4><ul>${flagged.map((l) => `<li><code>${esc(l.host)}</code>: ${esc(l.flags.join("; "))}</li>`).join("")}</ul>` : ""}
      ${v.owner_told ? `<p class="kv-told">I've let ${esc(OWNER_NAME)} know. Don't pay or share any code until you've spoken to him.</p>` : ""}
      ${v.do_now?.length ? `<h4>Do now</h4><ol>${v.do_now.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>` : ""}
      <div class="row kv-actions">
        ${v.risk !== "low" ? `<a class="btn go" href="tel:1930">Call 1930</a><button class="btn" data-k="report">Report on cybercrime.gov.in</button>` : ""}
        ${v.risk !== "low" ? `<button class="btn" data-k="family">Copy warning for family</button>` : ""}
      </div>
      <details><summary>${v.source === "rules" ? "Checked by rules only (AI was unavailable)" : "Checked by rules + AI"}${v.from_image ? " · read from screenshot" : ""}</summary>
        <ol>${(v.findings || []).map((f) => `<li>${esc(f.rule)}${f.matched ? `: “${esc(f.matched)}”` : ""}</li>`).join("") || "<li>No rule matched</li>"}</ol></details>`;
    const copy = async (txt, done) => { try { await navigator.clipboard.writeText(txt); log(done, "local"); } catch { prompt("Copy this:", txt); } };
    const fam = box.querySelector('[data-k="family"]');
    if (fam) fam.onclick = (e) => { copy(v.family_warning || v.headline, "Copied family warning"); e.target.textContent = "Copied ✓"; };
    box.querySelector('[data-k="report"]')?.addEventListener("click", (e) => {
      copy(`Suspected fraud (${v.scam_type || "scam"}).\nMessage received:\n${v.checked_text}\n\nRed flags: ${(v.reasons || []).join("; ")}`, "Copied report text");
      open(v.help?.portal || "https://cybercrime.gov.in", "_blank", "noopener"); e.target.textContent = "Report text copied ✓ paste it on the site";
    });
    log(`Kavach: ${R.label.toLowerCase()}`, "read", v.scam_type || "");
    speakPart(v.headline || R.say[lang] || R.say.hinglish);
    if (!speech.queue) setState("idle");
  } catch (e) {
    box.innerHTML = `<span class="who">KAVACH</span><p class="err">${esc(e.message)}</p>`;
    setState("error", "Kavach couldn't check that. Try again or paste the text.");
  }
  $("#convo").scrollTop = $("#convo").scrollHeight;
}

async function ask(text) {
  text = text.trim(); if (!text) return;
  if (turn) { turn.abort(); turn = null; }
  stopSpeaking();
  const mine = say("you", text);
  setState("thinking", "Working on it");
  for (const s of COMMAND_SKILLS) {
    const m = text.match(s.re); const res = m && s.run(m);
    if (res?.silent) { mine.remove(); return; }
    if (res) { remember("user", text); remember("assistant", res.text.replace(/<[^>]+>/g, "")); localReply(res); return; }
  }
  if (!brain.checked) await checkBrain();
  if (!brain.online) {
    let res = null;
    for (const s of OFFLINE_SKILLS) { const m = text.match(s.re); if (m) { res = s.run(m); break; } }
    localReply(res || { text: "My brain is offline, so I can't answer open questions right now. Check that the server is running and the API key is set.", steps: ["Brain unreachable"], kind: "local", what: "Couldn't answer (brain offline)" });
    return;
  }
  remember("user", text);
  await think(text);
}

async function think(question, retried = false) {
  const box = say("sa", "", "");
  const body = document.createElement("div"); body.className = "body"; box.appendChild(body);
  const steps = [];
  let full = "", spoken = 0;
  turn = new AbortController();
  const myTurn = turn;
  try {
    const r = await fetch("/api/chat", {
      method: "POST", signal: turn.signal,
      headers: { "content-type": "application/json", ...auth() },
      body: JSON.stringify({ messages: history, notes: store.get("notes", []).map((n) => n.text), lang }),
    });
    if (r.status === 401) { box.remove(); turn = null; history.pop(); unlockCard(question); return; }
    if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || `Server error ${r.status}`); }
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 2);
        if (!line.startsWith("data:")) continue;
        const ev = JSON.parse(line.slice(5));
        if (ev.type === "delta") {
          full += ev.text;
          body.innerHTML = fmt(full);
          $("#convo").scrollTop = $("#convo").scrollHeight;
          // speak each finished sentence while the rest is still arriving
          const re = /[^.!?।\n]+[.!?।]+["')]?(\s|$)|[^\n]+\n/g;
          re.lastIndex = spoken; let m;
          while ((m = re.exec(full)) && m.index === spoken) { speakPart(m[0]); spoken = re.lastIndex; }
          if (state === "thinking" && !speech.queue) setState("thinking", "Answering");
        } else if (ev.type === "tool") {
          const label = `${TOOL_LABEL[ev.name] || "Looking up"}: ${ev.arg}`;
          steps.push(label); setState("thinking", label + "…"); log(label, "read");
        } else if (ev.type === "action") {
          if (ev.name === "remember") { if (ev.saved) refreshNotes(); else saveNote(ev.arg); steps.push(`Saved a note: ${ev.arg}`); log("Saved a note", "local", ev.arg); }
          else if (ev.name === "open") { const url = openSite(ev.arg); if (url) { addConfirm(box, confirmOpen(url)); log(`Open ${url}`, "write"); } }
          else if (ev.name === "search") { addConfirm(box, confirmSearch(ev.arg)); log("Web search", "write", ev.arg); }
        } else if (ev.type === "done") {
          if (ev.model) { steps.push(`Answered by ${ev.model}`); chip("ok", ev.model.split("/").pop().replace(/:free$/, "").slice(0, 22)); }
        } else if (ev.type === "error") {
          throw new Error(ev.message);
        }
      }
    }
    if (full.slice(spoken).trim()) speakPart(full.slice(spoken));
    if (!full.trim()) body.innerHTML = fmt("I've got nothing to add to that.");
    if (steps.length) box.insertAdjacentHTML("beforeend", stepsHtml(steps));
    remember("assistant", full.trim());
    log("Answered", "read", question.slice(0, 60));
  } catch (e) {
    if (e.name === "AbortError") { body.insertAdjacentHTML("beforeend", `<p class="muted">Stopped.</p>`); return; }
    history.pop(); store.set("history", history);
    body.innerHTML = `<p class="err">${esc(e.message || "Couldn't reach my brain.")}</p>`;
    setState("error", "The brain didn't answer. Try again in a moment.");
    log("Brain error", "local", e.message);
    if (/Failed to fetch|NetworkError/i.test(e.message)) { brain.online = false; chip("err", "Offline"); }
    return;
  } finally {
    if (turn === myTurn) turn = null;
  }
  if (!speech.queue) setState("idle");
}

function unlockCard(question, after) {
  const box = say("sa", "Who's using SAARTHI? Log in once; this device will remember you.");
  box.insertAdjacentHTML("beforeend", `<form class="login" autocomplete="on">
    <div class="tabs" role="tablist"><button type="button" role="tab" data-m="owner" aria-selected="true">${esc(OWNER_NAME)}</button><button type="button" role="tab" data-m="family" aria-selected="false">Family</button></div>
    <div class="pane" data-p="owner"><label class="sr" for="pass">Passcode</label><input id="pass" type="password" autocomplete="current-password" placeholder="Passcode"></div>
    <div class="pane" data-p="family" hidden><label class="sr" for="fname">Your name</label><input id="fname" autocomplete="username" placeholder="Your name, e.g. Maa"><label class="sr" for="fpin">PIN</label><input id="fpin" type="password" inputmode="numeric" autocomplete="current-password" placeholder="PIN"></div>
    <p class="msg-err" aria-live="polite"></p>
    <button class="btn go">Log in</button></form>`);
  const f = box.querySelector("form"), err = f.querySelector(".msg-err");
  let mode = "owner";
  $$(".tabs button", f).forEach((t) => (t.onclick = () => {
    mode = t.dataset.m;
    $$(".tabs button", f).forEach((x) => x.setAttribute("aria-selected", String(x === t)));
    $$(".pane", f).forEach((p) => (p.hidden = p.dataset.p !== mode));
    (mode === "owner" ? f.querySelector("#pass") : f.querySelector("#fname")).focus();
  }));
  f.querySelector("#pass").focus();
  setState("idle", "Waiting for you to log in");
  f.onsubmit = async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = mode === "owner" ? { passcode: f.querySelector("#pass").value } : { name: f.querySelector("#fname").value, pin: f.querySelector("#fpin").value };
    let r = await fetch("/api/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
    if (r?.status === 503 && mode === "owner") { // memory database not connected: fall back to the passcode alone
      r = await fetch("/api/unlock", { method: "POST", headers: { "x-saarthi-key": body.passcode } }).catch(() => null);
      if (r?.ok) store.set("key", body.passcode);
    } else if (r?.ok) {
      const j = await r.json(); store.set("session", j.token); store.set("key", "");
    }
    if (!r?.ok) {
      const j = r ? await r.json().catch(() => ({})) : {};
      err.textContent = !r ? "Can't reach SAARTHI. Check the internet." : j.detail || "That didn't match, try again";
      if (r?.status === 503) err.textContent = "Family logins need the memory database. Ask Babrit to check it.";
      return;
    }
    f.remove(); box.insertAdjacentHTML("beforeend", `<p>Logged in.</p>`); chip("ok", "Online"); setState("idle");
    await loadMe(true);
    log(`Logged in as ${me?.name || OWNER_NAME}`, "local");
    if (after) { after(); return; }
    if (question) { remember("user", question); setState("thinking"); think(question); }
  };
}
$("#ask").addEventListener("submit", (e) => { e.preventDefault(); const v = $("#q").value; $("#q").value = ""; if (v.startsWith("/")) { openPalette(v.slice(1)); return; } convo.voice = false; ask(v); });
$("#convo-mode").checked = convo.on;
$("#convo-mode").onchange = (e) => { convo.on = e.target.checked; store.set("convo", convo.on); if (!convo.on) convo.voice = false; log(convo.on ? "Conversation mode on" : "Conversation mode off", "local"); };
function earsLabel() {
  const ear = whisperOK() ? "Whisper (best for Hinglish)" : lang === "or-IN" ? "browser (Odia)" : "browser";
  const mouth = brain.tts === "azure" ? "Azure neural (official)" : brain.tts === "edge" ? "neural, unofficial (add Azure key)" : "browser";
  $("#ears").textContent = `Listening: ${ear} · Voice: ${mouth}`;
}

// ---------------- voice in: tap the mic (or tap Space) to talk; it stops by itself when you pause ----------------
// Holding Space still works as push-to-talk. The mic is only ever on while you're talking to SAARTHI.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, stream = null, heard = "", holdTimer = 0, pressedAt = 0, manualStop = false;
const MIC_ERRORS = {
  "not-allowed": "Microphone blocked. Click the lock icon in the address bar → Microphone → Allow.",
  "service-not-allowed": "Speech service blocked by the browser. Use Chrome or Edge.",
  "audio-capture": "No microphone found. Check it's plugged in and selected in Windows sound settings.",
  network: "Speech recognition needs the internet. Check your connection.",
  "no-speech": "I didn't hear anything. Tap the mic and start speaking straight away.",
  "language-not-supported": "This browser can't listen in that language. Switching to Hindi.",
};
function micChip(live) { $("#chip-mic i").className = live ? "live" : ""; $("#chip-mic em").textContent = live ? "Live" : "Off"; $("#mic").setAttribute("aria-pressed", String(live)); }
// Two engines. Whisper (on the server, via Groq): records a short clip, stops when you pause, and is far better at
// Hinglish; it also lets the wheel follow your voice on phones. The browser's own listening is the fallback, and is used
// for Odia (not a Whisper language).
const ears = { rec: null, stream: null, chunks: [], loop: 0, cancelled: false, spoke: false };
const whisperOK = () => brain.stt && lang !== "or-IN" && "MediaRecorder" in window && !!navigator.mediaDevices?.getUserMedia;
const listeningNow = () => !!(rec || ears.rec);
async function startListening(auto = false) {
  if (state === "listening" || listeningNow()) return;
  if (!auto) convo.voice = true;
  stopSpeaking(); if (turn) { turn.abort(); turn = null; }
  if (whisperOK()) return startWhisper(auto);
  return startBrowserEars();
}
function pickMime() {
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) if (MediaRecorder.isTypeSupported?.(m)) return m;
  return "";
}
async function startWhisper(auto) {
  let st;
  try { st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
  catch (e) { setState("error", e.name === "NotAllowedError" ? MIC_ERRORS["not-allowed"] : MIC_ERRORS["audio-capture"]); convo.voice = false; return; }
  const ac = audioCtx();
  analyser = ac.createAnalyser(); analyser.fftSize = 1024; audioData = new Uint8Array(analyser.fftSize);
  ac.createMediaStreamSource(st).connect(analyser);
  const mime = pickMime();
  const mr = new MediaRecorder(st, mime ? { mimeType: mime } : undefined);
  Object.assign(ears, { rec: mr, stream: st, chunks: [], cancelled: false, spoke: false });
  mr.ondataavailable = (e) => e.data.size && ears.chunks.push(e.data);
  mr.onstop = () => finishWhisper(mr.mimeType || mime || "audio/webm");
  mr.start(250);
  setState("listening", auto ? "Your turn · I'm listening" : "Listening… speak now");
  micChip(true);
  // voice activity: learn the room's noise for a moment, then stop ~1.1 s after you stop talking
  const t0 = performance.now(); let floor = 0.01, n = 0, quietAt = 0;
  clearInterval(ears.loop);
  ears.loop = setInterval(() => {
    if (!analyser) return;
    analyser.getByteTimeDomainData(audioData);
    let sum = 0; for (let i = 0; i < audioData.length; i++) { const v = (audioData[i] - 128) / 128; sum += v * v; }
    const rms = Math.sqrt(sum / audioData.length), el = performance.now() - t0;
    if (el < 350) { floor = (floor * n + rms) / ++n; return; }
    const loud = rms > Math.max(0.018, floor * 2.6);
    if (loud) { ears.spoke = true; quietAt = 0; $("#state-sub").textContent = "Hearing you…"; }
    else if (ears.spoke) { quietAt ||= performance.now(); if (performance.now() - quietAt > 1100) stopListening(); }
    if (!ears.spoke && el > (auto ? 6000 : 8000)) { ears.cancelled = true; stopListening(); }
    if (el > 30000) stopListening();
  }, 50);
}
async function finishWhisper(type) {
  clearInterval(ears.loop);
  ears.stream?.getTracks().forEach((t) => t.stop());
  const blob = new Blob(ears.chunks, { type }), spoke = ears.spoke, cancelled = ears.cancelled;
  Object.assign(ears, { rec: null, stream: null, chunks: [] });
  analyser = null; micChip(false);
  if (cancelled || !spoke) {
    if (convo.voice && convo.on) { convo.voice = false; setState("idle", "Conversation paused · tap the mic to talk again"); }
    else setState("idle", cancelled && !spoke ? "I didn't hear anything. Tap the mic and speak." : "Stopped");
    return;
  }
  setState("thinking", "Transcribing…");
  const fd = new FormData();
  fd.append("audio", blob, "clip." + (type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm"));
  fd.append("lang", lang);
  try {
    const r = await fetch("/api/listen", { method: "POST", headers: auth(), body: fd });
    if (r.status === 401) { setState("idle"); unlockCard(null); return; }
    if (r.status === 503) { brain.stt = false; setState("idle", "Switched to the browser's listening. Tap the mic again."); return; }
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
    const text = ((await r.json()).text || "").trim();
    if (!text) { setState("idle", "I didn't catch that. Tap the mic and speak."); return; }
    if (/^(bas|stop|ruko|ruk ja|that'?s all|thank you saarthi|thanks saarthi|bye saarthi)[.!]?$/i.test(text)) {
      convo.voice = false; say("you", esc(text)); setState("idle", "Conversation ended"); return;
    }
    log("Heard you (Whisper)", "read", text.slice(0, 60));
    ask(text);
  } catch (e) {
    log("Whisper failed, using browser listening next time", "local", e.message);
    brain.stt = false;
    setState("error", "Couldn't transcribe that. Tap the mic and try once more.");
  }
}
async function startBrowserEars() {
  if (!SR) { setState("error", "This browser can't transcribe speech. Use Chrome or Edge, or type."); return; }
  heard = ""; manualStop = false;
  rec = new SR(); rec.lang = MIC_LANG[lang]; rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
  rec.onstart = () => { setState("listening", "Listening… speak now"); micChip(true); };
  rec.onresult = (e) => { heard = [...e.results].map((r) => r[0].transcript).join(" "); $("#state-sub").textContent = heard.slice(-70) || "…"; };
  rec.onerror = (e) => {
    rec.failed = e.error;
    if (e.error === "language-not-supported" && rec.lang !== "hi-IN") { MIC_LANG[lang] = "hi-IN"; }
    if (e.error !== "aborted") log("Mic: " + e.error, "local");
  };
  rec.onend = () => {
    const h = heard.trim(), err = rec?.failed; rec = null; micChip(false); stopVisualiser();
    if (h) { ask(h); return; }
    convo.voice = false;
    if (err && err !== "aborted") setState(err === "no-speech" ? "idle" : "error", MIC_ERRORS[err] || `Mic problem: ${err}`);
    else setState("idle", manualStop ? "Stopped" : "I didn't catch that. Tap the mic and speak.");
  };
  try { rec.start(); } catch { setState("error", "Couldn't start the mic. Refresh the page and try again."); return; }
  startVisualiser();
}
const TOUCH = matchMedia("(pointer: coarse)").matches || /Android|iPhone|iPad/i.test(navigator.userAgent);
if (TOUCH && $("#q")) $("#q").placeholder = "Ask SAARTHI anything…";
async function startVisualiser() { // the wheel reacts to your voice; failure here doesn't stop listening
  if (TOUCH) return; // phones can't share the mic between speech recognition and the visualiser
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ac = audioCtx();
    analyser = ac.createAnalyser(); analyser.fftSize = 512; audioData = new Uint8Array(analyser.fftSize);
    ac.createMediaStreamSource(stream).connect(analyser);
  } catch { /* recognition shows its own error */ }
}
function stopVisualiser() { stream?.getTracks().forEach((t) => t.stop()); stream = null; analyser = null; }
function stopMic() { micChip(false); stopVisualiser(); }
function stopListening() {
  if (ears.rec && ears.rec.state !== "inactive") { try { ears.rec.stop(); } catch { /* ended */ } }
  if (rec) { manualStop = true; try { rec.stop(); } catch { /* ended */ } }
}
function cancelListening() { convo.voice = false; if (ears.rec) { ears.cancelled = true; ears.spoke = false; stopListening(); } if (rec) rec.abort(); stopMic(); }
function toggleListening() { listeningNow() || state === "listening" ? (convo.voice = false, stopListening()) : startListening(); }
$("#mic").addEventListener("click", (e) => { e.preventDefault(); toggleListening(); });
addEventListener("keydown", (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); return; }
  if (e.key === "Escape") { if (!$("#palette").hidden) closePalette(); else { stopSpeaking(); if (turn) { turn.abort(); turn = null; } cancelListening(); setState("idle"); } return; }
  if (e.code === "Space" && !typing && !e.repeat) {
    e.preventDefault(); pressedAt = Date.now();
    if (listeningNow()) { convo.voice = false; stopListening(); pressedAt = 0; } else startListening();
  }
  if (e.key === "/" && !typing) { e.preventDefault(); $("#q").focus(); }
});
// Space: a quick tap = talk until you pause; holding it = push-to-talk, release to send.
addEventListener("keyup", (e) => { if (e.code === "Space" && pressedAt && Date.now() - pressedAt > 600 && listeningNow()) stopListening(); pressedAt = 0; });

// ---------------- command palette ----------------
const COMMANDS = [
  { name: "Ask: what time is it", key: "T", run: () => ask("What time is it?") },
  { name: "Ask: today's date", key: "D", run: () => ask("What is today's date?") },
  { name: "Morning brief", key: "B", run: () => runBrief() },
  { name: "Raasta: show me the way", key: "R", run: () => openRaasta() },
  { name: "Connect Google (Gmail + Calendar)", key: "", run: () => openWizard() },
  { name: "Scan Gmail for bills and promises", key: "", run: () => scanLife() },
  { name: "System status", key: "S", run: () => ask("How are your systems? Give me a one-line status.") },
  { name: "Show my notes", key: "N", run: () => ask("what do you remember") },
  { name: "Open GitHub", key: "G", run: () => ask("open github") },
  { name: "Open Gmail", key: "M", run: () => ask("open gmail") },
  { name: "Talk to SAARTHI", key: "Space", run: () => { closePalette(); startListening(); } },
  { name: "Motion: full", key: "", run: () => setMotion("full") },
  { name: "Motion: reduced", key: "", run: () => setMotion("reduced") },
  { name: "Motion: still", key: "", run: () => setMotion("off") },
  { name: "Kavach: is this a scam?", key: "K", run: () => kavachCard() },
  { name: "Ask: weather in Bhubaneswar", key: "W", run: () => ask("What's the weather in Bhubaneswar today?") },
  { name: "Ask: today's headlines", key: "H", run: () => ask("Give me today's top 3 headlines in India") },
  { name: "Language: Hinglish", key: "", run: () => setLang("hinglish") },
  { name: "Language: English", key: "", run: () => setLang("en-IN") },
  { name: "Language: Hindi", key: "", run: () => setLang("hi-IN") },
  { name: "Language: Odia", key: "", run: () => setLang("or-IN") },
  { name: "Clear conversation", key: "", run: () => { $("#convo").innerHTML = ""; history = []; store.set("history", []); if (synced()) api("/api/history", { method: "DELETE" }).catch(() => {}); log("Cleared the conversation", "local"); } },
  { name: "Log out on this device", key: "", run: () => logout() },
  { name: "Switch user (Babrit / family)", key: "", run: () => logout(true) },
  { name: "Replay start-up", key: "", run: () => boot(true) },
];
let palSel = 0, palItems = COMMANDS;
function openPalette(q = "") { $("#palette").hidden = false; $("#pal-q").value = q; filterPalette(); $("#pal-q").focus(); }
function closePalette() { $("#palette").hidden = true; $("#q").focus(); }
function filterPalette() {
  const q = $("#pal-q").value.toLowerCase();
  palItems = COMMANDS.filter((c) => c.name.toLowerCase().includes(q));
  palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  $("#pal-list").innerHTML = palItems.map((c, i) => `<li role="option" aria-selected="${i === palSel}" data-i="${i}">${esc(c.name)}${c.key ? `<small>${esc(c.key)}</small>` : ""}</li>`).join("") || `<li>No command matches</li>`;
}
$("#pal-q").addEventListener("input", () => { palSel = 0; filterPalette(); });
$("#pal-q").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); palSel = Math.min(palSel + 1, palItems.length - 1); filterPalette(); }
  if (e.key === "ArrowUp") { e.preventDefault(); palSel = Math.max(palSel - 1, 0); filterPalette(); }
  if (e.key === "Enter") { e.preventDefault(); const c = palItems[palSel]; if (c) { closePalette(); c.run(); } }
});
$("#pal-list").addEventListener("click", (e) => { const li = e.target.closest("[data-i]"); if (li) { const c = palItems[+li.dataset.i]; closePalette(); c.run(); } });
$("#palette").addEventListener("click", (e) => { if (e.target.id === "palette") closePalette(); });
$("#open-palette").onclick = () => openPalette();
const QUICK = ["K", "R", "B", "W", "H", "N"].map((k) => COMMANDS.findIndex((c) => c.key === k)).filter((i) => i >= 0);
$("#quick").innerHTML = QUICK.map((i) => `<button data-q="${i}"><b>${esc(COMMANDS[i].key)}</b>${esc(COMMANDS[i].name.replace(/^Ask: /, ""))}</button>`).join("");
$("#quick").addEventListener("click", (e) => { const b = e.target.closest("[data-q]"); if (b) COMMANDS[+b.dataset.q].run(); });

function setMotion(m) {
  motion = m; store.set("motion", m);
  $$(".seg [data-motion]").forEach((b) => b.setAttribute("aria-checked", b.dataset.motion === m));
  draw(performance.now(), true);
}
$$(".seg [data-motion]").forEach((b) => (b.onclick = () => setMotion(b.dataset.motion)));

// ---------------- start-up sequence (short, skippable, skipped on reduced motion) ----------------
function boot(force) {
  const el = $("#boot");
  if (!force && (motion !== "full" || store.get("booted", false) && sessionStorage.getItem("saarthi:seen"))) { el.classList.add("done"); return; }
  try { sessionStorage.setItem("saarthi:seen", "1"); } catch { /* ignore */ }
  el.classList.remove("done");
  const lines = ["Waking the console", "Reading device clock (IST)", "Checking network", "Loading local skills: notes · open · search", "Connecting the brain", "Ready"];
  const log = $("#boot-log"); log.innerHTML = "";
  let i = 0, done = false;
  const finish = () => { if (done) return; done = true; el.classList.add("done"); store.set("booted", true); };
  const step = () => {
    if (done) return;
    if (i >= lines.length) { setTimeout(finish, 350); return; }
    log.insertAdjacentHTML("beforeend", `<li>${lines[i]} <span>· ok</span></li>`);
    i++; setTimeout(step, 230);
  };
  step();
  $("#boot-skip").onclick = finish;
}

// ---------------- go ----------------
setState("idle");
setMotion(motion);
tick(); setInterval(tick, 1000);
net(); addEventListener("online", net); addEventListener("offline", net);
system(); setInterval(system, 5000);
agenda(); setInterval(agenda, 60000);
memory();
size(); raf = requestAnimationFrame(loop);
boot();
$("#q")?.addEventListener("paste", async (e) => {
  const it = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (!it) return;
  e.preventDefault();
  try { runKavach({ image: await fileToDataUrl(it.getAsFile()) }); } catch (err) { say("sa", esc(err.message)); }
});
// opened from Android "Share to SAARTHI"
const sharedId = new URLSearchParams(location.search).get("kavach");
if (sharedId) { window.history.replaceState(null, "", "/"); setTimeout(() => runKavach({ share_id: sharedId }), 900); }
if (new URLSearchParams(location.search).has("brief")) { window.history.replaceState(null, "", "/"); setTimeout(() => { if (me) runBrief(); }, 2600); }
const watchId = new URLSearchParams(location.search).get("watch");
if (watchId) { window.history.replaceState(null, "", "/"); setTimeout(() => { if (me?.role === "owner") openWatch(watchId); }, 2600); }
const careToken = new URLSearchParams(location.search).get("care");
if (careToken) { window.history.replaceState(null, "", "/"); setTimeout(() => { if (me?.role === "family") careAsk(careToken); }, 2600); }
const gParam = new URLSearchParams(location.search).get("google");
if (gParam) {
  const why = new URLSearchParams(location.search).get("why");
  window.history.replaceState(null, "", "/");
  setTimeout(async () => {
    if (gParam === "connected") { say("sa", "<b>Google connected.</b> Reading your recent email for bills, renewals and promises now…"); await loadLife(); scanLife(); }
    else say("sa", `<p class="err">Google didn't connect${why ? `: ${esc(why)}` : ""}.</p> Open <b>Connect Google</b> and check step 4.`);
  }, 2200);
}
if (new URLSearchParams(location.search).has("alerts")) { window.history.replaceState(null, "", "/"); setTimeout(() => $("#panel-family").scrollIntoView({ behavior: "smooth" }), 1500); }
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
setLang(lang);
loadServerVoices();
checkBrain().then(async (on) => {
  earsLabel();
  if (on) await loadMe();
  const n = new Date(new Date().toLocaleString("en-US", { timeZone: TZ })).getHours();
  const hello = (n < 12 ? "Good morning" : n < 17 ? "Good afternoon" : "Good evening") + (me ? `, ${esc(me.name)}` : "");
  if (on && !me && brain.locked && !sharedId) { unlockCard(null); }
  else if (me?.role === "family") { /* Ghar shows its own greeting */ }
  else say("sa", on ? (TOUCH ? `${hello}. SAARTHI online. Tap the mic to talk or type below. Got a suspicious message? Tap <b>Kavach</b> below, or share it to SAARTHI from any app.`
      : `${hello}. SAARTHI online. Tap <b>Space</b> or the mic to talk, type below, or press <b>Ctrl+K</b> for commands.`)
    : `${hello}. My brain is offline, so I'm running local skills only: notes, open and search. Start the server to bring me fully online.`);
});
log("Console started", "local");
if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = () => {};
