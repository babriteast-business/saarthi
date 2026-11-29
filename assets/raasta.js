/* SAARTHI RAASTA: the charioteer shows the way.
   A neon map (MapLibre + OpenFreeMap), live GPS guidance, voice in Odia / Hindi / Hinglish / English,
   offline-ready trips (map tiles and voice prepared before you leave), and the family safety loop. */
"use strict";

const RS = { map: null, ready: null, mode: store.get("rsMode", "drive"), dest: null, route: null, cum: [], total: 0,
  nav: false, trip: null, watchId: 0, fix: null, last: null, idx: 0, said: new Set(), off: 0, muted: false,
  pingAt: 0, wake: null, watch: null, watchTimer: 0, here: null, puck: null, pin: null, flowT: 0 };

// ---------------- words ----------------
const RP = {
  "en-IN": { dirs: ["turn left", "turn right", "turn sharp left", "turn sharp right", "bear left", "bear right", "continue straight", "at the roundabout, take exit {n}", "leave the roundabout", "make a U-turn", "you have arrived", "start", "keep left", "keep right"],
    in: "In {d}, {dir}", onto: " onto {r}", m: "{n} metres", km: "{n} kilometres", min: "{n} minutes",
    ready: "Route to {dest} is ready: {km}, about {min}.", go: "Let's go. Follow the glowing line.", reroute: "Finding a new route.", arrived: "You have arrived at {dest}.",
    where: "Where to?", start: "Start", end: "End", lost: "I'm lost", traffic: "Traffic", modes: ["Car", "Two-wheeler", "Walk"], mute: "Mute", unmute: "Voice",
    lostAsk: "Send your exact location to {owner}?", yes: "Yes, send", no: "No", lostSent: "{owner} can see where you are now. Stay where you are.",
    noGps: "Turn on location (GPS) for SAARTHI, then try again.", noRoute: "Couldn't find a route. Try another place name.", offline: "No internet. I'll keep guiding with GPS.",
    fare: "Auto fare guide: ₹{lo}–{hi}", fareTip: "Rough guide. Agree the fare first, or use the meter.", home: "Save this spot as Home", homeSaved: "Saved as Home. Say “ghar chalo” any time.",
    arrive: "ETA", left: "left", kmh: "km/h", searching: "Searching…", prep: "Preparing offline map and voice…", prepDone: "Ready even without internet.", watching: "Live" },
  hinglish: { dirs: ["baaye mudiye", "daaye mudiye", "poora baaye mudiye", "poora daaye mudiye", "halka baaye lijiye", "halka daaye lijiye", "seedha chaliye", "gol chakkar se {n} number nikaas lijiye", "gol chakkar se bahar nikliye", "U-turn lijiye", "aap pahunch gaye", "chaliye", "baaye taraf rahiye", "daaye taraf rahiye"],
    in: "{d} baad, {dir}", onto: ", {r} par", m: "{n} metre", km: "{n} kilometre", min: "{n} minute",
    ready: "{dest} ka rasta tayyar hai. {km}, lagbhag {min}.", go: "Chaliye. Chamakti line ke saath chaliye.", reroute: "Naya rasta dhoondh raha hoon.", arrived: "Aap {dest} pahunch gaye.",
    where: "Kahan jaana hai?", start: "Shuru karein", end: "Band", lost: "Main bhatak gaya", traffic: "Traffic", modes: ["Gaadi", "Scooty", "Paidal"], mute: "Chup", unmute: "Awaaz",
    lostAsk: "{owner} ko aapki exact location bhej doon?", yes: "Haan, bhejo", no: "Nahi", lostSent: "{owner} ko aapki location bhej di. Wahin rukiye.",
    noGps: "SAARTHI ke liye location (GPS) on kijiye, phir try kijiye.", noRoute: "Rasta nahi mila. Doosra naam try kijiye.", offline: "Internet nahi hai. GPS se rasta batata rahunga.",
    fare: "Auto bhaada andaaz: ₹{lo}–{hi}", fareTip: "Sirf andaaz. Pehle bhaada tay kijiye, ya meter lagwaiye.", home: "Is jagah ko Ghar save karo", homeSaved: "Ghar save ho gaya. Kabhi bhi bolo “ghar chalo”.",
    arrive: "Pahunch", left: "baaki", kmh: "km/h", searching: "Dhoondh raha hoon…", prep: "Offline map aur awaaz tayyar kar raha hoon…", prepDone: "Bina internet ke bhi tayyar.", watching: "Live" },
  "hi-IN": { dirs: ["बाएँ मुड़िए", "दाएँ मुड़िए", "तेज़ बाएँ मुड़िए", "तेज़ दाएँ मुड़िए", "हल्का बाएँ लीजिए", "हल्का दाएँ लीजिए", "सीधे चलिए", "गोल चक्कर से {n} नंबर निकास लीजिए", "गोल चक्कर से बाहर निकलिए", "यू-टर्न लीजिए", "आप पहुँच गए", "चलिए", "बाईं ओर रहिए", "दाईं ओर रहिए"],
    in: "{d} बाद, {dir}", onto: ", {r} पर", m: "{n} मीटर", km: "{n} किलोमीटर", min: "{n} मिनट",
    ready: "{dest} का रास्ता तैयार है। {km}, लगभग {min}।", go: "चलिए। चमकती लाइन के साथ चलिए।", reroute: "नया रास्ता ढूँढ रहा हूँ।", arrived: "आप {dest} पहुँच गए।",
    where: "कहाँ जाना है?", start: "शुरू करें", end: "बंद", lost: "मैं भटक गया", traffic: "ट्रैफ़िक", modes: ["गाड़ी", "स्कूटी", "पैदल"], mute: "चुप", unmute: "आवाज़",
    lostAsk: "{owner} को आपकी लोकेशन भेज दूँ?", yes: "हाँ, भेजो", no: "नहीं", lostSent: "{owner} को आपकी लोकेशन भेज दी। वहीं रुकिए।",
    noGps: "SAARTHI के लिए लोकेशन (GPS) चालू कीजिए।", noRoute: "रास्ता नहीं मिला। दूसरा नाम आज़माइए।", offline: "इंटरनेट नहीं है। GPS से रास्ता बताता रहूँगा।",
    fare: "ऑटो किराया अंदाज़: ₹{lo}–{hi}", fareTip: "सिर्फ़ अंदाज़। पहले किराया तय कीजिए या मीटर लगवाइए।", home: "इस जगह को घर सेव करें", homeSaved: "घर सेव हो गया। कभी भी बोलिए “घर चलो”।",
    arrive: "पहुँच", left: "बाकी", kmh: "km/h", searching: "ढूँढ रहा हूँ…", prep: "ऑफ़लाइन नक्शा और आवाज़ तैयार कर रहा हूँ…", prepDone: "बिना इंटरनेट के भी तैयार।", watching: "Live" },
  "or-IN": { dirs: ["ବାମକୁ ବୁଲନ୍ତୁ", "ଡାହାଣକୁ ବୁଲନ୍ତୁ", "ପୂରା ବାମକୁ ବୁଲନ୍ତୁ", "ପୂରା ଡାହାଣକୁ ବୁଲନ୍ତୁ", "ଟିକେ ବାମକୁ ଯାଆନ୍ତୁ", "ଟିକେ ଡାହାଣକୁ ଯାଆନ୍ତୁ", "ସିଧା ଚାଲନ୍ତୁ", "ଗୋଲେଇରୁ {n} ନମ୍ବର ରାସ୍ତା ନିଅନ୍ତୁ", "ଗୋଲେଇରୁ ବାହାରନ୍ତୁ", "ଫେରି ବୁଲନ୍ତୁ", "ଆପଣ ପହଞ୍ଚିଗଲେ", "ଚାଲନ୍ତୁ", "ବାମ ପଟେ ରୁହନ୍ତୁ", "ଡାହାଣ ପଟେ ରୁହନ୍ତୁ"],
    in: "{d} ପରେ, {dir}", onto: ", {r} ରେ", m: "{n} ମିଟର", km: "{n} କିଲୋମିଟର", min: "{n} ମିନିଟ",
    ready: "{dest} ର ରାସ୍ତା ତିଆରି। {km}, ପାଖାପାଖି {min}।", go: "ଚାଲନ୍ତୁ। ଚମକୁଥିବା ରେଖା ସହ ଚାଲନ୍ତୁ।", reroute: "ନୂଆ ରାସ୍ତା ଖୋଜୁଛି।", arrived: "ଆପଣ {dest} ରେ ପହଞ୍ଚିଗଲେ।",
    where: "କୁଆଡେ ଯିବେ?", start: "ଆରମ୍ଭ", end: "ବନ୍ଦ", lost: "ମୁଁ ବାଟ ହରାଇଛି", traffic: "ଟ୍ରାଫିକ୍", modes: ["ଗାଡ଼ି", "ସ୍କୁଟି", "ଚାଲି"], mute: "ଚୁପ୍", unmute: "ସ୍ୱର",
    lostAsk: "{owner} ଙ୍କୁ ଆପଣଙ୍କ ଜାଗା ପଠାଇବି କି?", yes: "ହଁ, ପଠାନ୍ତୁ", no: "ନା", lostSent: "{owner} ଙ୍କୁ ଆପଣଙ୍କ ଜାଗା ପଠାଇଦେଲି। ସେଠାରେ ରୁହନ୍ତୁ।",
    noGps: "SAARTHI ପାଇଁ ଲୋକେସନ୍ (GPS) ଚାଲୁ କରନ୍ତୁ।", noRoute: "ରାସ୍ତା ମିଳିଲା ନାହିଁ। ଅନ୍ୟ ନାମ କହନ୍ତୁ।", offline: "ଇଣ୍ଟରନେଟ୍ ନାହିଁ। GPS ରେ ବାଟ କହୁଥିବି।",
    fare: "ଅଟୋ ଭଡ଼ା ଆନୁମାନିକ: ₹{lo}–{hi}", fareTip: "କେବଳ ଆନୁମାନିକ। ଆଗରୁ ଭଡ଼ା ଠିକ୍ କରନ୍ତୁ।", home: "ଏହି ଜାଗାକୁ ଘର ଭାବେ ସେଭ୍ କରନ୍ତୁ", homeSaved: "ଘର ସେଭ୍ ହେଲା। ଯେତେବେଳେ ବି କହନ୍ତୁ “ଘର ଚାଲ”।",
    arrive: "ପହଞ୍ଚିବା", left: "ବାକି", kmh: "km/h", searching: "ଖୋଜୁଛି…", prep: "ଅଫଲାଇନ୍ ମାନଚିତ୍ର ଓ ସ୍ୱର ତିଆରି କରୁଛି…", prepDone: "ଇଣ୍ଟରନେଟ୍ ବିନା ବି ତିଆରି।", watching: "Live" },
};
const rp = () => RP[lang] || RP.hinglish;
const fill = (t, v = {}) => t.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? (k === "owner" ? (me?.owner || OWNER_NAME) : ""));
function dWords(m) {
  const p = rp();
  if (m >= 1000) return fill(p.km, { n: (Math.round(m / 100) / 10).toString().replace(/\.0$/, "") });
  return fill(p.m, { n: m >= 100 ? Math.round(m / 50) * 50 : Math.max(10, Math.round(m / 10) * 10) });
}
const minWords = (s) => fill(rp().min, { n: Math.max(1, Math.round(s / 60)) });
function stepText(st, dist) {
  const p = rp();
  let dir = fill(p.dirs[st.type] ?? p.dirs[6], { n: st.exit || 1 });
  if (st.name && st.type !== 10 && st.type !== 7) dir += fill(p.onto, { r: st.name });
  return dist == null ? dir.charAt(0).toUpperCase() + dir.slice(1) : fill(p.in, { d: dWords(dist), dir });
}
const ARROW = { 0: -90, 1: 90, 2: -135, 3: 135, 4: -45, 5: 45, 6: 0, 9: 180, 12: -25, 13: 25, 11: 0 };
function arrowSvg(type) {
  if (type === 10) return `<svg viewBox="0 0 48 48"><path d="M14 42V8l22 8-22 8" fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/></svg>`;
  if (type === 7 || type === 8) return `<svg viewBox="0 0 48 48"><circle cx="24" cy="26" r="9" fill="none" stroke="currentColor" stroke-width="4"/><path d="M24 17V4m-7 7 7-7 7 7" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  return `<svg viewBox="0 0 48 48" style="transform:rotate(${ARROW[type] ?? 0}deg)"><path d="M24 44V8m-13 13L24 8l13 13" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

// ---------------- geometry ----------------
const R_E = 6371000, rad = (x) => (x * Math.PI) / 180;
function hav(a, b) { // [lng,lat]
  const dLat = rad(b[1] - a[1]), dLng = rad(b[0] - a[0]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(dLng / 2) ** 2;
  return 2 * R_E * Math.asin(Math.sqrt(h));
}
function bearing(a, b) {
  const y = Math.sin(rad(b[0] - a[0])) * Math.cos(rad(b[1]));
  const x = Math.cos(rad(a[1])) * Math.sin(rad(b[1])) - Math.sin(rad(a[1])) * Math.cos(rad(b[1])) * Math.cos(rad(b[0] - a[0]));
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}
function project(p) { // nearest point on the route near the last index: {along, off, i}
  const L = RS.route.geometry, lo = Math.max(0, RS.idx - 8), hi = Math.min(L.length - 1, RS.idx + 80);
  let best = { along: RS.cum[RS.idx] || 0, off: Infinity, i: RS.idx };
  const kx = Math.cos(rad(p[1])) * 111320, ky = 110540;
  for (let i = lo; i < hi; i++) {
    const a = L[i], b = L[i + 1];
    const ax = (a[0] - p[0]) * kx, ay = (a[1] - p[1]) * ky, bx = (b[0] - p[0]) * kx, by = (b[1] - p[1]) * ky;
    const dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy || 1e-9;
    const t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / len2));
    const off = Math.hypot(ax + t * dx, ay + t * dy);
    if (off < best.off) best = { off, i, along: RS.cum[i] + t * (RS.cum[i + 1] - RS.cum[i]) };
  }
  return best;
}

// ---------------- the overlay ----------------
function rsBuild() {
  if ($("#raasta")) return;
  document.body.insertAdjacentHTML("beforeend", `
  <section class="rs" id="raasta" hidden aria-label="Raasta navigation">
    <div class="rs-map" id="rs-map"></div><div class="rs-vignette"></div><div class="rs-scan"></div>
    <header class="rs-top">
      <button class="rs-x" id="rs-close" aria-label="Close">✕</button>
      <form class="rs-q" id="rs-form" autocomplete="off"><span class="rs-glyph">◈</span><input id="rs-input" enterkeyhint="search"><button class="rs-mic" type="button" id="rs-mic" aria-label="Say a place">🎙</button></form>
      <ul class="rs-sugg" id="rs-sugg"></ul>
      <div class="rs-modes" id="rs-modes" role="radiogroup"></div>
    </header>
    <div class="rs-turn" id="rs-turn" hidden><div class="rs-arrow" id="rs-arrow"></div><div><b id="rs-tdist"></b><span id="rs-ttext"></span></div></div>
    <aside class="rs-hud" id="rs-hud" hidden>
      <div class="rs-speed"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="52" class="trk"/><circle cx="60" cy="60" r="52" class="val" id="rs-sring"/></svg><b id="rs-spd">0</b><small id="rs-kmh"></small></div>
      <dl><div><dt id="rs-l-eta"></dt><dd id="rs-eta">--:--</dd></div><div><dt id="rs-l-left"></dt><dd id="rs-left">--</dd></div></dl>
    </aside>
    <footer class="rs-bar" id="rs-bar">
      <div class="rs-sum" id="rs-sum"></div>
      <div class="rs-fare" id="rs-fare" hidden></div>
      <div class="rs-acts" id="rs-acts"></div>
      <p class="rs-note" id="rs-note"></p>
    </footer>
  </section>`);
  $("#rs-close").onclick = rsClose;
  $("#rs-form").onsubmit = (e) => { e.preventDefault(); rsSearch($("#rs-input").value); };
  $("#rs-input").addEventListener("input", (e) => { clearTimeout(RS.qT); const v = e.target.value; if (v.trim().length > 2) RS.qT = setTimeout(() => rsSearch(v, true), 450); });
  $("#rs-mic").onclick = rsListenPlace;
}
function rsLabels() {
  const p = rp();
  $("#rs-input").placeholder = p.where;
  $("#rs-modes").innerHTML = ["drive", "bike", "walk"].map((m, i) => `<button type="button" role="radio" data-m="${m}" aria-checked="${RS.mode === m}">${p.modes[i]}</button>`).join("");
  $$("#rs-modes [data-m]").forEach((b) => (b.onclick = () => { RS.mode = b.dataset.m; store.set("rsMode", RS.mode); rsLabels(); if (RS.dest) rsPlan(RS.dest); }));
  $("#rs-kmh").textContent = p.kmh; $("#rs-l-eta").textContent = p.arrive; $("#rs-l-left").textContent = p.left;
}

function loadMapLib() {
  if (RS.ready) return RS.ready;
  RS.ready = new Promise((ok, bad) => {
    const css = document.createElement("link"); css.rel = "stylesheet"; css.href = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css"; document.head.appendChild(css);
    const js = document.createElement("script"); js.src = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js";
    js.onload = ok; js.onerror = () => bad(new Error("Map library didn't load (internet?)")); document.head.appendChild(js);
  });
  return RS.ready;
}

// recolour OpenFreeMap's street map into SAARTHI's night-console look
function neon(map) {
  for (const l of map.getStyle().layers) {
    const id = l.id, set = (k, v) => { try { map.setPaintProperty(id, k, v); } catch { /* not every layer has it */ } };
    if (l.type === "background") set("background-color", "#02050B");
    else if (l.type === "fill") {
      set("fill-color", /water/.test(id) ? "#061A2E" : /park|wood|grass|landcover|landuse/.test(id) ? "#04100F" : "#050C16");
      set("fill-outline-color", "rgba(92,225,255,0.05)");
    } else if (l.type === "line") {
      if (/water|river|stream|canal/.test(id)) set("line-color", "#0B2C47");
      else if (/rail|transit/.test(id)) set("line-color", "#16324A");
      else if (/boundary|admin/.test(id)) set("line-color", "rgba(255,181,71,0.25)");
      else if (/motorway|trunk|primary/.test(id)) set("line-color", "#1A7FA3");
      else if (/secondary|tertiary/.test(id)) set("line-color", "#155A75");
      else if (/road|street|highway|bridge|tunnel|path|minor|service/.test(id)) set("line-color", "#0F3A4D");
    } else if (l.type === "fill-extrusion") { set("fill-extrusion-color", "#0A3346"); set("fill-extrusion-opacity", 0.55); }
    else if (l.type === "symbol") { set("text-color", "#8FBCD0"); set("text-halo-color", "#02050B"); set("text-halo-width", 1.4); set("icon-opacity", 0.55); }
  }
}

async function rsMap(center) {
  await loadMapLib();
  if (RS.map) return RS.map;
  const map = new maplibregl.Map({ container: "rs-map", style: "https://tiles.openfreemap.org/styles/liberty", center: center || [85.8245, 20.2961], zoom: 14, pitch: 45, attributionControl: { compact: true } });
  const loaded = await Promise.race([new Promise((ok) => map.on("load", () => ok(true))), new Promise((ok) => setTimeout(() => ok(false), 9000))]);
  if (!loaded) { try { map.remove(); } catch { /* gone */ } throw new Error("The map couldn't load (weak internet?). Voice guidance still works."); }
  RS.map = map;
  neon(map);
  map.addSource("rt", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addSource("done", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "rt-glow", type: "line", source: "rt", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#5CE1FF", "line-width": 18, "line-blur": 12, "line-opacity": 0.35 } });
  map.addLayer({ id: "rt-core", type: "line", source: "rt", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#5CE1FF", "line-width": 5 } });
  map.addLayer({ id: "rt-flow", type: "line", source: "rt", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#E2F6FF", "line-width": 2, "line-dasharray": [0, 4, 3] } });
  map.addLayer({ id: "done-line", type: "line", source: "done", layout: { "line-cap": "round" }, paint: { "line-color": "#FFB547", "line-width": 5, "line-opacity": 0.85 } });
  // a slow light pulse travelling along the route
  const seq = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0], [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]];
  let k = 0;
  const flow = (t) => { if (!RS.map) return; if (motion !== "off" && t - RS.flowT > 70) { RS.flowT = t; k = (k + 1) % seq.length; try { map.setPaintProperty("rt-flow", "line-dasharray", seq[k]); } catch { /* style reloading */ } } requestAnimationFrame(flow); };
  requestAnimationFrame(flow);
  return map;
}
function marker(cls) { const el = document.createElement("div"); el.className = cls; el.innerHTML = "<i></i><b></b>"; return el; }
function setPuck(p, heading) {
  if (!RS.map) return;
  if (!RS.puck) RS.puck = new maplibregl.Marker({ element: marker("rs-puck"), rotationAlignment: "map" }).setLngLat(p).addTo(RS.map);
  RS.puck.setLngLat(p);
  if (heading != null) RS.puck.setRotation(heading);
}
function setPin(p) {
  if (!RS.map) return;
  if (!RS.pin) RS.pin = new maplibregl.Marker({ element: marker("rs-pin") }).setLngLat(p).addTo(RS.map);
  RS.pin.setLngLat(p);
}

// ---------------- where am I ----------------
function locate() {
  return new Promise((ok, bad) => {
    if (!navigator.geolocation) return bad(new Error(rp().noGps));
    navigator.geolocation.getCurrentPosition((pos) => ok([pos.coords.longitude, pos.coords.latitude]), () => bad(new Error(rp().noGps)), { enableHighAccuracy: true, timeout: 15000, maximumAge: 20000 });
  });
}

// ---------------- open / search / plan ----------------
async function openRaasta(query) {
  rsBuild(); rsLabels();
  $("#raasta").hidden = false; document.body.classList.add("rs-open");
  $("#rs-turn").hidden = true; $("#rs-hud").hidden = true;
  rsBar("idle");
  try { RS.here = await locate(); } catch (e) { note(e.message); }
  try { await rsMap(RS.here); } catch (e) { note(e.message); }
  if (RS.here && RS.map) { setPuck(RS.here); RS.map.jumpTo({ center: RS.here, zoom: 15 }); }
  if (query) { $("#rs-input").value = query; rsSearch(query); } else $("#rs-input").focus();
  log("Opened Raasta", "local", query || "");
}
function rsClose() {
  if (RS.nav) rsEnd(false);
  stopWatch();
  $("#raasta").hidden = true; document.body.classList.remove("rs-open");
}
const note = (t) => { const n = $("#rs-note"); if (n) n.textContent = t || ""; };

async function rsSearch(q, quiet = false) {
  q = (q || "").trim(); if (q.length < 2) return;
  if (!quiet) note(rp().searching);
  const r = await api("/api/raasta/search", { method: "POST", body: JSON.stringify({ q, near: RS.here ? { lat: RS.here[1], lng: RS.here[0] } : null }) }).catch(() => null);
  const places = r?.ok ? (await r.json()).places : [];
  note("");
  if (!places.length) { if (!quiet) note(rp().noRoute); return; }
  if (!quiet && places.length === 1) { rsPlan(places[0]); return; }
  $("#rs-sugg").innerHTML = places.map((p, i) => {
    const d = RS.here ? hav(RS.here, [p.lng, p.lat]) : null;
    return `<li><button type="button" data-i="${i}"><b>${esc(p.name)}</b><span>${esc(p.where || "")}</span>${d != null ? `<em>${dWords(d).replace(/ (metres?|kilometres?)/, (m) => (/kilo/.test(m) ? " km" : " m"))}</em>` : ""}</button></li>`;
  }).join("");
  $$("#rs-sugg [data-i]").forEach((b) => (b.onclick = () => { $("#rs-sugg").innerHTML = ""; rsPlan(places[+b.dataset.i]); }));
}

async function rsPlan(place) {
  RS.dest = place;
  $("#rs-input").value = place.name; $("#rs-sugg").innerHTML = "";
  if (!RS.here) { try { RS.here = await locate(); } catch (e) { note(e.message); return; } }
  note(rp().searching);
  const r = await api("/api/raasta/route", { method: "POST", body: JSON.stringify({ from: { lat: RS.here[1], lng: RS.here[0] }, to: { lat: place.lat, lng: place.lng, name: place.name }, mode: RS.mode }) }).catch(() => null);
  if (!r?.ok) { note(rp().noRoute); return; }
  useRoute(await r.json());
  note("");
  const msg = fill(rp().ready, { dest: place.name, km: dWords(RS.total), min: minWords(RS.route.duration) });
  rsBar("plan");
  if (!RS.muted) speakPart(msg);
}
function useRoute(rt) {
  RS.route = rt; RS.idx = 0; RS.said.clear(); RS.off = 0;
  RS.cum = [0];
  for (let i = 1; i < rt.geometry.length; i++) RS.cum.push(RS.cum[i - 1] + hav(rt.geometry[i - 1], rt.geometry[i]));
  RS.total = RS.cum[RS.cum.length - 1];
  if (!RS.map) return;
  RS.map.getSource("rt").setData({ type: "Feature", geometry: { type: "LineString", coordinates: rt.geometry } });
  RS.map.getSource("done").setData({ type: "FeatureCollection", features: [] });
  setPin([RS.dest.lng, RS.dest.lat]);
  const b = rt.geometry.reduce((acc, c) => [[Math.min(acc[0][0], c[0]), Math.min(acc[0][1], c[1])], [Math.max(acc[1][0], c[0]), Math.max(acc[1][1], c[1])]], [[180, 90], [-180, -90]]);
  if (!RS.nav) RS.map.fitBounds(b, { padding: { top: 170, bottom: 230, left: 40, right: 40 }, pitch: 30, duration: 900 });
}
function rsBar(stage) {
  const p = rp(), acts = $("#rs-acts"), sum = $("#rs-sum"), fare = $("#rs-fare");
  fare.hidden = true;
  if (stage === "idle") { sum.innerHTML = ""; acts.innerHTML = `<button class="btn" id="rs-home" type="button">${p.home}</button>${me?.role === "family" ? `<button class="btn rs-lost" id="rs-lost" type="button">${p.lost}</button>` : ""}`; }
  if (stage === "plan") {
    const r = RS.route;
    sum.innerHTML = `<b>${esc(RS.dest.name)}</b><span>${(r.distance / 1000).toFixed(1)} km · ${minWords(r.duration)}</span>`;
    if (r.fare) { fare.hidden = false; fare.innerHTML = `<b>${fill(p.fare, { lo: r.fare.low, hi: r.fare.high })}</b><span>${p.fareTip}</span>`; }
    acts.innerHTML = `<button class="btn go big" id="rs-start" type="button">▶ ${p.start}</button><a class="btn" href="${esc(r.google)}" target="_blank" rel="noopener">${p.traffic} ↗</a>`;
    $("#rs-start").onclick = rsStart;
  }
  if (stage === "nav") {
    sum.innerHTML = `<b>${esc(RS.dest.name)}</b>`;
    acts.innerHTML = `<button class="btn" id="rs-mute" type="button">${RS.muted ? p.unmute : p.mute}</button><a class="btn" href="${esc(RS.route.google)}" target="_blank" rel="noopener">${p.traffic} ↗</a>${me?.role === "family" ? `<button class="btn rs-lost" id="rs-lost" type="button">${p.lost}</button>` : ""}<button class="btn rs-end" id="rs-stop" type="button">${p.end}</button>`;
    $("#rs-mute").onclick = () => { RS.muted = !RS.muted; if (RS.muted) stopSpeaking(); rsBar("nav"); };
    $("#rs-stop").onclick = () => rsEnd(false);
  }
  const home = $("#rs-home"); if (home) home.onclick = saveHome;
  const lost = $("#rs-lost"); if (lost) lost.onclick = imLost;
}

// ---------------- navigate ----------------
async function rsStart() {
  const p = rp();
  RS.nav = true; RS.muted = false;
  $("#rs-hud").hidden = false; $("#rs-turn").hidden = false;
  document.body.classList.add("rs-nav");
  rsBar("nav");
  try { RS.wake = await navigator.wakeLock?.request("screen"); } catch { /* screen may sleep */ }
  const t = await api("/api/raasta/trip", { method: "POST", body: JSON.stringify({ dest: { name: RS.dest.name, lat: RS.dest.lat, lng: RS.dest.lng }, mode: RS.mode, distance: RS.total, duration: RS.route.duration }) }).catch(() => null);
  RS.trip = t?.ok ? (await t.json()).id : null;
  speakPart(p.go);
  prepareOffline();
  RS.watchId = navigator.geolocation.watchPosition(onFix, () => { if (!RS.last || Date.now() - RS.last.t > 15000) note(p.noGps); }, { enableHighAccuracy: true, maximumAge: 1000, timeout: 20000 });
  if (RS.here) onFix({ coords: { longitude: RS.here[0], latitude: RS.here[1], speed: null, heading: null, accuracy: 30 }, timestamp: Date.now() });
  log(`Raasta: heading to ${RS.dest.name}`, "local");
}
function onFix(pos) {
  if (!RS.nav) return;
  const c = pos.coords, p = [c.longitude, c.latitude], now = pos.timestamp || Date.now();
  let spd = c.speed != null && !Number.isNaN(c.speed) ? c.speed : null;
  if (spd == null && RS.last) { const dt = (now - RS.last.t) / 1000; if (dt > 0.5) spd = hav(RS.last.p, p) / dt; }
  const head = c.heading != null && !Number.isNaN(c.heading) ? c.heading : RS.last && hav(RS.last.p, p) > 3 ? bearing(RS.last.p, p) : RS.last?.h;
  RS.last = { p, t: now, h: head }; RS.here = p;
  const pr = project(p); RS.idx = pr.i;
  const along = pr.along, remaining = Math.max(0, RS.total - along);
  // HUD
  const kmh = Math.max(0, Math.round((spd || 0) * 3.6));
  $("#rs-spd").textContent = kmh;
  const ring = $("#rs-sring"), cap = RS.mode === "walk" ? 8 : RS.mode === "bike" ? 70 : 90;
  ring.style.strokeDashoffset = String(327 * (1 - Math.min(1, kmh / cap)));
  ring.classList.toggle("fast", kmh > (RS.mode === "walk" ? 7 : 60));
  const etaS = RS.route.duration * (remaining / (RS.total || 1));
  $("#rs-eta").textContent = new Date(Date.now() + etaS * 1000).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false });
  $("#rs-left").textContent = remaining >= 1000 ? `${(remaining / 1000).toFixed(1)} km` : `${Math.round(remaining)} m`;
  // map follows, heading-up, tilted
  setPuck(p, head);
  if (RS.map) {
    RS.map.easeTo({ center: p, bearing: head ?? RS.map.getBearing(), pitch: 58, zoom: RS.mode === "walk" ? 17.5 : kmh > 40 ? 15.5 : 16.5, duration: 900, offset: [0, 120] });
    RS.map.getSource("done").setData({ type: "Feature", geometry: { type: "LineString", coordinates: RS.route.geometry.slice(0, pr.i + 1).concat([p]) } });
  }
  // arrived?
  if (remaining < 30 || hav(p, [RS.dest.lng, RS.dest.lat]) < 30) { arrive(); return; }
  // off the route: three bad fixes in a row, then reroute
  const limit = RS.mode === "walk" ? 35 : 55;
  RS.off = pr.off > limit && (c.accuracy || 0) < 80 ? RS.off + 1 : 0;
  if (RS.off >= 3) { RS.off = 0; reroute(); return; }
  // the next manoeuvre and what to say
  const steps = RS.route.steps;
  let k = steps.findIndex((s) => RS.cum[s.at] > along + 8 && s.type !== 11);
  if (k < 0) k = steps.length - 1;
  const st = steps[k], toTurn = Math.max(0, (RS.cum[st.at] ?? RS.total) - along);
  $("#rs-arrow").innerHTML = arrowSvg(st.type);
  $("#rs-tdist").textContent = toTurn >= 1000 ? `${(toTurn / 1000).toFixed(1)} km` : `${Math.round(toTurn / 10) * 10} m`;
  $("#rs-ttext").textContent = stepText(st, null);
  const marks = RS.mode === "walk" ? [60, 15] : kmh > 45 ? [600, 200, 40] : [300, 120, 30];
  for (const m of marks) {
    if (toTurn <= m && !RS.said.has(`${k}:${m}`)) {
      marks.filter((x) => x >= m).forEach((x) => RS.said.add(`${k}:${x}`));
      if (!RS.muted && st.type !== 10) speakPart(m === marks[marks.length - 1] ? stepText(st, null) : stepText(st, toTurn));
      break;
    }
  }
  // tell the server (family safety) every 20 s
  if (RS.trip && Date.now() - RS.pingAt > 20000) {
    RS.pingAt = Date.now();
    api(`/api/raasta/trip/${RS.trip}/ping`, { method: "POST", body: JSON.stringify({ lat: p[1], lng: p[0], speed: spd, remaining, eta: etaS }) }).catch(() => {});
  }
}
async function reroute() {
  if (!navigator.onLine) { if (!RS.said.has("offline")) { RS.said.add("offline"); speakPart(rp().offline); } return; }
  speakPart(rp().reroute);
  const r = await api("/api/raasta/route", { method: "POST", body: JSON.stringify({ from: { lat: RS.here[1], lng: RS.here[0] }, to: { lat: RS.dest.lat, lng: RS.dest.lng, name: RS.dest.name }, mode: RS.mode }) }).catch(() => null);
  if (r?.ok) useRoute(await r.json());
}
function arrive() {
  const msg = fill(rp().arrived, { dest: RS.dest.name });
  speakPart(msg); say("sa", `🏁 ${esc(msg)}`);
  rsEnd(true);
}
function rsEnd(arrived) {
  if (RS.watchId) navigator.geolocation.clearWatch(RS.watchId);
  RS.watchId = 0; RS.nav = false;
  try { RS.wake?.release(); } catch { /* fine */ }
  if (RS.trip) api(`/api/raasta/trip/${RS.trip}/end`, { method: "POST", body: JSON.stringify({ arrived }) }).catch(() => {});
  RS.trip = null;
  document.body.classList.remove("rs-nav");
  $("#rs-hud").hidden = true; $("#rs-turn").hidden = true;
  if (RS.route) rsBar("plan");
  if (RS.map) RS.map.easeTo({ pitch: 30, bearing: 0, duration: 800 });
}

// ---------------- offline: map tiles along the route + every spoken line, fetched before you go ----------------
async function prepareOffline() {
  const p = rp();
  note(p.prep);
  const lines = new Set([p.go, p.reroute, p.offline, fill(p.arrived, { dest: RS.dest.name })]);
  for (const s of RS.route.steps) { lines.add(stepText(s, null)); for (const m of (RS.mode === "walk" ? [60] : [300, 600])) if ((s.distance || 0) > 0) lines.add(stepText(s, m)); }
  const voice = typeof prefetchVoice === "function" ? prefetchVoice([...lines]) : Promise.resolve();
  let tiles = Promise.resolve();
  try {
    const src = RS.map?.getSource("openmaptiles"), tmpl = src?.tiles?.[0];
    if (tmpl && "caches" in window) {
      const want = new Set();
      for (let z = 12; z <= 15; z++) {
        const n = 2 ** z;
        for (let i = 0; i < RS.route.geometry.length; i += 3) {
          const [lng, lat] = RS.route.geometry[i];
          const x = Math.floor(((lng + 180) / 360) * n), y = Math.floor(((1 - Math.log(Math.tan(rad(lat)) + 1 / Math.cos(rad(lat))) / Math.PI) / 2) * n);
          for (const dx of [-1, 0, 1]) for (const dy of [-1, 0, 1]) want.add(`${z}/${x + dx}/${y + dy}`);
        }
      }
      const urls = [...want].slice(0, 700).map((k) => { const [z, x, y] = k.split("/"); return tmpl.replace("{z}", z).replace("{x}", x).replace("{y}", y); });
      tiles = caches.open("raasta-tiles").then(async (c) => { for (let i = 0; i < urls.length; i += 4) await Promise.all(urls.slice(i, i + 4).map((u) => c.match(u).then((hit) => hit || fetch(u).then((r) => r.ok && c.put(u, r)).catch(() => {})))); });
    }
  } catch { /* best effort */ }
  await Promise.all([voice, tiles]);
  if (RS.nav) note(p.prepDone);
  setTimeout(() => note(""), 4000);
}

// ---------------- I'm lost / home ----------------
async function imLost() {
  rsBuild();
  const p = rp();
  let here = RS.here;
  try { here = await locate(); } catch { /* use the last fix */ }
  if (!here) { note(p.noGps); return; }
  const box = say("sa", fill(p.lostAsk));
  box.insertAdjacentHTML("beforeend", `<div class="row" style="margin-top:10px"><button class="btn go big" data-a="y">${p.yes}</button><button class="btn big" data-a="n">${p.no}</button></div>`);
  const sheet = $("#rs-note"); sheet.innerHTML = `${esc(fill(p.lostAsk))} <button class="btn go" id="rs-lost-yes">${p.yes}</button>`;
  const send = async () => {
    box.querySelector(".row")?.remove(); sheet.textContent = "";
    await api("/api/raasta/lost", { method: "POST", body: JSON.stringify({ lat: here[1], lng: here[0] }) }).catch(() => null);
    const msg = fill(p.lostSent); say("sa", msg); speakPart(msg); note(msg);
  };
  box.querySelector('[data-a="y"]').onclick = send; $("#rs-lost-yes").onclick = send;
  box.querySelector('[data-a="n"]').onclick = () => { box.querySelector(".row").remove(); sheet.textContent = ""; };
  if (!$("#raasta").hidden) speakPart(fill(p.lostAsk));
}
async function saveHome() {
  try { RS.here = await locate(); } catch (e) { note(e.message); return; }
  await api("/api/raasta/home", { method: "POST", body: JSON.stringify({ lat: RS.here[1], lng: RS.here[0] }) }).catch(() => null);
  note(rp().homeSaved); speakPart(rp().homeSaved);
}

// ---------------- say a place ----------------
function rsListenPlace() {
  const SRx = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SRx) { $("#rs-input").focus(); return; }
  const r = new SRx(); r.lang = MIC_LANG[lang] || "en-IN"; r.interimResults = false;
  r.onresult = (e) => { const t = e.results[0][0].transcript; $("#rs-input").value = t; rsSearch(t); };
  r.start(); note("🎙 …");
}

// ---------------- owner: watch a family trip live ----------------
async function openWatch(tid) {
  rsBuild(); rsLabels();
  $("#raasta").hidden = false; document.body.classList.add("rs-open", "rs-watch");
  $("#rs-turn").hidden = true; $("#rs-hud").hidden = false;
  try { await rsMap(); } catch (e) { note(e.message); return; }
  RS.watch = tid;
  const tickW = async () => {
    const r = await api("/api/raasta/live").catch(() => null);
    if (!r?.ok) return;
    const t = (await r.json()).trips.find((x) => x.id === RS.watch);
    if (!t) { note("Trip finished ✓"); $("#rs-sum").innerHTML = ""; return; }
    $("#rs-sum").innerHTML = `<b>${esc(t.name)} → ${esc(t.dest)}</b><span>${rp().watching} · ${new Date(t.updated * 1000).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false })}</span>`;
    $("#rs-acts").innerHTML = t.lat != null ? `<a class="btn" href="https://www.google.com/maps/search/?api=1&query=${t.lat},${t.lng}" target="_blank" rel="noopener">Google Maps ↗</a>` : "";
    $("#rs-spd").textContent = Math.round((t.speed || 0) * 3.6);
    $("#rs-eta").textContent = t.eta ? new Date(t.eta * 1000).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }) : "--:--";
    $("#rs-left").textContent = t.remaining != null ? (t.remaining >= 1000 ? `${(t.remaining / 1000).toFixed(1)} km` : `${t.remaining} m`) : "--";
    RS.dest = { name: t.dest, lat: t.dest_lat, lng: t.dest_lng };
    setPin([t.dest_lng, t.dest_lat]);
    if (t.lat != null) { setPuck([t.lng, t.lat]); RS.map.easeTo({ center: [t.lng, t.lat], zoom: 15, pitch: 50, duration: 800 }); }
  };
  await tickW(); clearInterval(RS.watchTimer); RS.watchTimer = setInterval(tickW, 15000);
}
function stopWatch() { clearInterval(RS.watchTimer); RS.watch = null; document.body.classList.remove("rs-watch"); }
async function loadLive() {
  if (me?.role !== "owner" || !synced()) return;
  const box = $("#live-trips"); if (!box) return;
  const r = await api("/api/raasta/live").catch(() => null);
  if (!r?.ok) return;
  const trips = (await r.json()).trips;
  box.innerHTML = trips.length ? trips.map((t) => `<li><span><b>${esc(t.name)}</b> → ${esc(t.dest)}${t.remaining != null ? ` · ${(t.remaining / 1000).toFixed(1)} km left` : ""}</span><button data-watch="${t.id}">Watch live</button></li>`).join("") : `<li class="empty">Nobody is travelling right now.</li>`;
}
document.addEventListener("click", (e) => { const w = e.target.closest("[data-watch]"); if (w) openWatch(w.dataset.watch); });
setInterval(() => { if (document.visibilityState === "visible") loadLive(); }, 30000);
