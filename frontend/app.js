/* Ruko elder app. Plain JS, no build step, no dependencies.
   Voice first: everything Ruko decides is spoken, then shown big. Motion is CSS + Web Animations + Canvas,
   driven by real audio where there is audio (Web Audio AnalyserNode), and switched off for prefers-reduced-motion. */
"use strict";
const $ = (id) => document.getElementById(id);
const t = (k, vars) => (window.RukoI18n ? RukoI18n.t(k, vars) : k);
const uiLang = () => (window.RukoI18n ? RukoI18n.lang() : "hi");
const Q = new URLSearchParams(location.search);
const MUTE = Q.has("mute");               // ?mute=1 : skip audio (automated tests / screenshots)
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const NATIVE = !!(window.RUKO_NATIVE || (window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform()));
const ICON = { hand: "hand", phone: "phone", tick: "tick", shield: "shield", question: "question", ear: "ear" };
const LOCALE = { hi: "hi-IN", en: "en-IN", ta: "ta-IN", bn: "bn-IN", mr: "mr-IN" };
let API = (localStorage.getItem("ruko.api") ?? window.RUKO_DEFAULT_API ?? "").replace(/\/+$/, "");
let profile = null, current = { payment: null, check: null }, pollTimer = null, countdown = null, demoMode = null;

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  headers["X-Ruko-UI-Lang"] = uiLang();
  const r = await fetch(API + path, Object.assign({}, opts, { headers }));
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.detail || r.statusText), { status: r.status, data });
  return data;
}
const postJSON = (p, body) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const postForm = (p, fields) => { const f = new FormData(); for (const [k, v] of Object.entries(fields)) if (v != null) f.append(k, v); return api(p, { method: "POST", body: f }); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");

function show(id) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("on", s.id === id));
  window.scrollTo(0, 0);
  Viz.onScreen(id);
}
/* View Transition wrapper: used for the one moment that deserves it, the verdict reveal. */
function transition(fn) {
  if (document.startViewTransition && !REDUCED && !document.hidden) return document.startViewTransition(fn).updateCallbackDone;
  fn(); return Promise.resolve();
}
let toastT = null;
function toast(msg) { const t = $("toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("on"), 3200); }

/* ================= Viz: one AudioContext, one analyser, two canvases ================= */
const Viz = (() => {
  let ac = null, an = null, freq = null, wave = null, srcNode = null, mode = "idle", raf = 0, screen = "", t0 = performance.now();
  const ensure = () => {
    if (!ac) { const C = window.AudioContext || window.webkitAudioContext; if (!C) return null; ac = new C(); an = ac.createAnalyser(); an.fftSize = 1024; an.smoothingTimeConstant = 0.78; freq = new Uint8Array(an.frequencyBinCount); wave = new Uint8Array(an.fftSize); }
    if (ac.state === "suspended") ac.resume().catch(() => {});
    return ac;
  };
  const detach = () => { try { srcNode && srcNode.disconnect(); } catch (e) {} srcNode = null; mode = "idle"; };
  function attachStream(stream) { if (!ensure()) return; detach(); srcNode = ac.createMediaStreamSource(stream); srcNode.connect(an); mode = "mic"; kick(); }
  function attachElement(el) {
    if (!ensure() || ac.state !== "running") return false;   // never route audio through a suspended context (it would go silent)
    detach(); try { srcNode = ac.createMediaElementSource(el); srcNode.connect(an); an.connect(ac.destination); mode = "play"; kick(); return true; } catch (e) { return false; }
  }
  function level() {
    if (mode === "idle" || !an) return 0;
    an.getByteTimeDomainData(wave); let s = 0; for (let i = 0; i < wave.length; i += 4) { const v = (wave[i] - 128) / 128; s += v * v; }
    return Math.min(1, Math.sqrt(s / (wave.length / 4)) * 3.2);
  }
  function fit(c) {
    const d = Math.min(window.devicePixelRatio || 1, 2), w = c.clientWidth, h = c.clientHeight;
    if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); }
    const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0); return [g, w, h];
  }
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  function drawOrb(t) {
    const c = $("orbCanvas"); if (!c || !c.clientWidth) return;
    const [g, w, h] = fit(c); g.clearRect(0, 0, w, h);
    const cx = w / 2, cy = h / 2, S = Math.min(w, h), r0 = S * 0.265, N = 96;
    if (mode !== "idle") an.getByteFrequencyData(freq);
    const live = mode !== "idle", col = live ? css("--accent") : css("--ink");
    // the dial: 60 fine ticks, like a radio scale
    g.strokeStyle = css("--rule-2"); g.lineWidth = 1;
    for (let i = 0; i < 60; i++) { const a = (i / 60) * Math.PI * 2, r1 = S * 0.47, r2 = r1 - (i % 5 ? 4 : 10); g.beginPath(); g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); g.stroke(); }
    g.lineCap = "round"; g.strokeStyle = col;
    for (let i = 0; i < N; i++) {
      const a = (i / N) * Math.PI * 2 - Math.PI / 2;
      let v;
      if (live) { const k = Math.floor(3 + Math.pow((i < N / 2 ? i : N - i) / (N / 2), 1.6) * 180); v = freq[k] / 255; v = 0.05 + v * v * 0.95; }
      else v = 0.05 + 0.035 * (1 + Math.sin(t / 900 + i * 0.26)) + 0.02 * Math.sin(t / 1600 - i * 0.11);
      const len = S * 0.16 * v, ri = r0 + 4;
      g.globalAlpha = live ? 0.35 + v * 0.65 : 0.38; g.lineWidth = Math.max(1.5, S * 0.008);
      g.beginPath(); g.moveTo(cx + Math.cos(a) * ri, cy + Math.sin(a) * ri); g.lineTo(cx + Math.cos(a) * (ri + len), cy + Math.sin(a) * (ri + len)); g.stroke();
    }
    g.globalAlpha = 1;
  }
  function drawScope(t) {
    const c = $("scopeCanvas"); if (!c || !c.clientWidth) return;
    const [g, w, h] = fit(c); g.clearRect(0, 0, w, h);
    const mid = h / 2;
    g.strokeStyle = "rgba(244,244,245,.08)"; g.lineWidth = 1;
    for (let x = 0; x < w; x += 24) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); }
    g.beginPath(); g.moveTo(0, mid); g.lineTo(w, mid); g.stroke();
    if (mode === "play") {   // the demo note itself, drawn as it plays
      an.getByteTimeDomainData(wave);
      g.strokeStyle = css("--inverse-text") || "#F4F4F5"; g.lineWidth = 2; g.beginPath();
      for (let i = 0; i < wave.length; i++) { const x = (i / (wave.length - 1)) * w, y = mid + ((wave[i] - 128) / 128) * h * 0.42; i ? g.lineTo(x, y) : g.moveTo(x, y); }
      g.stroke(); return;
    }
    // thinking: three calm strands, the analysis "looking" at the sound
    const cols = ["rgba(244,244,245,.88)", "rgba(83,72,232,.85)", "rgba(198,59,50,.7)"];
    for (let s = 0; s < 3; s++) {
      g.strokeStyle = cols[s]; g.lineWidth = s ? 1.5 : 2.2; g.beginPath();
      for (let x = 0; x <= w; x += 3) {
        const p = x / w, env = Math.sin(Math.PI * p);
        const y = mid + env * h * 0.26 * Math.sin(p * (6 + s * 2.3) * Math.PI + t / (520 + s * 170) + s) * (0.6 + 0.4 * Math.sin(t / 1300 + s));
        x ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.stroke();
    }
  }
  function loop(t) {
    raf = 0;
    if (screen === "s-home") drawOrb(t); else if (screen === "s-busy") drawScope(t); else return;
    if (!REDUCED || mode !== "idle") raf = requestAnimationFrame(loop);
  }
  function kick() { if (!raf) raf = requestAnimationFrame(loop); }
  function onScreen(id) { screen = id; kick(); }
  addEventListener("resize", kick);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) kick(); });
  return { ensure, attachStream, attachElement, detach, level, onScreen, kick };
})();

/* ================= speaking: server TTS (edge-tts / Sarvam) -> browser Web Speech -> silent ================= */
let currentAudio = null;
async function speak(speech) {
  if (!speech || !speech.text) return;
  if (MUTE) { await sleep(300); return; }
  try { window.speechSynthesis && speechSynthesis.cancel(); if (currentAudio) currentAudio.pause(); } catch (e) {}
  document.body.classList.add("talking");
  try {
    try {
      const r = await fetch(`${API}/api/tts?lang=${encodeURIComponent(speech.lang || "hi")}&text=${encodeURIComponent(speech.text)}`);
      if (r.status === 200) {
        const url = URL.createObjectURL(await r.blob());
        currentAudio = new Audio(url);
        await new Promise((res) => { currentAudio.onended = res; currentAudio.onerror = res; currentAudio.play().catch(res); });
        URL.revokeObjectURL(url);
        return;
      }
    } catch (e) {}
    if ("speechSynthesis" in window) {
      await new Promise((res) => {
        const u = new SpeechSynthesisUtterance(speech.text);
        u.lang = speech.locale || LOCALE[speech.lang] || "hi-IN"; u.rate = 0.9;
        const v = speechSynthesis.getVoices().find((x) => x.lang && x.lang.startsWith(u.lang.slice(0, 2)));
        if (v) u.voice = v;
        u.onend = res; u.onerror = res; speechSynthesis.speak(u);
        setTimeout(res, 2500 + speech.text.length * 90);
      });
    }
  } finally { document.body.classList.remove("talking"); }
}

/* ================= listening: browser speech recognition (text) or recorded audio (server Whisper) ================= */
let listenStop = null;   // stops whatever short listen is in flight (a button tap answers the same question)
function stopListening() { const f = listenStop; listenStop = null; if (f) try { f(); } catch (e) {} }
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const USE_SR = !!SR && !Q.has("record") && !NATIVE;   // Android WebView has no usable speech recognition: record + Whisper
function listenOnce(btn, seconds = 6) {
  const lang = LOCALE[(profile && profile.language) || "hi"];
  btn && btn.classList.add("rec");
  const done = (x) => { btn && btn.classList.remove("rec"); return x; };
  if (USE_SR) {
    return new Promise((resolve) => {
      const rec = new SR(); rec.lang = lang; rec.interimResults = false; rec.maxAlternatives = 3;
      let got = null;
      rec.onresult = (e) => { got = Array.from(e.results[0]).map((a) => a.transcript).join(" | "); };
      rec.onerror = () => {}; rec.onend = () => resolve(done({ text: got || "" }));
      listenStop = () => rec.abort();
      rec.start(); setTimeout(() => { try { rec.stop(); } catch (e) {} }, seconds * 1000);
    });
  }
  let stopFn; const stopSignal = new Promise((r) => (stopFn = r)); listenStop = stopFn;
  return recordAudio(seconds, stopSignal).then((blob) => done({ blob }), (e) => { done(); toast(t("home.micFail")); return { text: "" }; });
}
async function recordAudio(seconds, stopSignal, onTick) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { noiseSuppression: true, echoCancellation: true } });
  Viz.attachStream(stream);
  const mr = new MediaRecorder(stream); const chunks = [];
  mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const stopped = new Promise((r) => (mr.onstop = r));
  mr.start();
  const t0 = Date.now(); const tick = onTick ? setInterval(() => onTick((Date.now() - t0) / 1000), 250) : null;
  await Promise.race([sleep(seconds * 1000), stopSignal || new Promise(() => {})]);
  clearInterval(tick);
  if (mr.state !== "inactive") mr.stop();
  await stopped; stream.getTracks().forEach((t) => t.stop()); Viz.detach();
  return new Blob(chunks, { type: mr.mimeType || "audio/webm" });
}

/* ================= setup: consent -> language -> trusted contact ================= */
async function boot() {
  try { profile = await Promise.race([api("/api/profile"), sleep(8000).then(() => { throw new Error("timeout"); })]); }
  catch (e) { openSettings(t(NATIVE ? "settings.needServer" : "settings.unreachable")); return; }
  renderLangButtons(); renderSamples();
  if (!profile.consented) { show("s-consent"); speak({ text: consentText(), lang: uiLang() }); }
  else if (!profile.setup_done) { show("s-contact"); }
  else show("s-home");
}
function consentText() { return t("consent.speech"); }
async function giveConsent(agree) {
  stopListening();
  await postJSON("/api/consent", { agree });
  if (!agree) { $("consentHeard").hidden = false; $("consentHeard").textContent = t("consent.refused"); return; }
  profile = await api("/api/profile"); show("s-lang");
  speak({ text: t("setupLang.speech"), lang: uiLang() });
}
function renderLangButtons() {
  const box = $("langButtons"); box.innerHTML = "";
  for (const [code, name] of Object.entries(profile.languages)) {
    const b = document.createElement("button"); b.textContent = name; b.lang = code;
    b.onclick = () => chooseLang(code); box.appendChild(b);
  }
}
const LANG_WORDS = { hi: ["hindi", "हिंदी", "हिन्दी"], en: ["english", "angrezi", "इंग्लिश", "अंग्रेज़ी", "अंग्रेजी"], ta: ["tamil", "தமிழ்", "तमिल"], bn: ["bangla", "bengali", "বাংলা", "बांग्ला", "बंगाली"], mr: ["marathi", "मराठी"] };
async function chooseLang(code) {
  stopListening();
  await postJSON("/api/setup", { language: code }); profile = await api("/api/profile");
  show(profile.setup_done ? "s-home" : "s-contact");
  if (!profile.setup_done) speak({ text: code === "en" ? t("contact.sayEn") : (code === "hi" || uiLang() === "hi" ? t("contact.say") : t("contact.sayEn")), lang: code });
}
let pendingContact = null, contactAsk = 0;
async function contactFrom(fields) {
  const ask = ++contactAsk;
  const r = await postForm("/api/setup/parse", fields);
  $("contactHeard").hidden = false; $("contactHeard").textContent = t("contact.heard", { text: r.heard });
  $("contactSay").textContent = r.speech.text; await speak(r.speech);
  if (r.ok) {
    pendingContact = r; $("contactConfirm").classList.add("on");
    const ans = await listenYesNo();
    // a button tap may have answered while we were listening: only act if this question is still open
    if (ask !== contactAsk || !$("s-contact").classList.contains("on")) return;
    if (ans === "yes") saveContact();
    else if (ans === "no") { contactAsk++; stopListening(); $("contactConfirm").classList.remove("on"); speak({ text: t("contact.retrySpeech"), lang: uiLang() }); }
  }
}
async function saveContact(name, phone, upi) {
  contactAsk++; stopListening();
  const c = name ? { contact_name: name, contact_phone: phone, contact_upi: upi || null } : { contact_name: pendingContact.name, contact_phone: pendingContact.phone };
  const r = await postJSON("/api/setup", c); profile = await api("/api/profile");
  $("contactConfirm").classList.remove("on"); show("s-home"); await speak(r.speech);
}
async function listenYesNo() {
  const r = await listenOnce(null, 5);
  const res = r.blob ? await postForm("/api/intent", { audio: r.blob }) : await postForm("/api/intent", { text: r.text });
  return res.intent;
}

/* ================= checking a voice note ================= */
let recording = null;
async function toggleRecordNote() {
  if (recording) { recording.stop(); return; }
  Viz.ensure();
  let stopFn; const stopSignal = new Promise((r) => (stopFn = r));
  recording = { stop: stopFn }; $("recordNote").classList.add("rec"); $("recordLabel").textContent = t("home.stop"); $("recordLabelVh").textContent = t("home.stopAria");
  try {
    const blob = await recordAudio(60, stopSignal, (s) => { $("recClock").textContent = `● ${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`; });
    await analyze({ audio: new File([blob], "note.webm", { type: blob.type }), source: "mic" });
  } catch (e) { toast(t("home.micFail") + ": " + e.message); }
  finally { recording = null; $("recordNote").classList.remove("rec"); $("recordLabel").textContent = t("home.listen"); $("recordLabelVh").textContent = t("home.listenAria"); $("recClock").textContent = ""; }
}

/* The staged reveal. The server does all four checks in one call; the steps advance on a calm clock while it works,
   then each step is filled with its real number, one after another. Nothing here invents a result. */
const Stage = {
  timers: [],
  li(i) { return document.querySelector(`#steps li[data-step="${i}"]`); },
  reset() { this.timers.forEach(clearTimeout); this.timers = []; document.querySelectorAll("#steps li").forEach((l) => { l.className = ""; l.querySelector(".val").textContent = ""; }); },
  start() {
    this.reset(); this.li(0).classList.add("active");
    const step = (i, at) => this.timers.push(setTimeout(() => { this.li(i - 1).classList.replace("active", "waiting"); this.li(i).classList.add("active"); }, at));
    step(1, 1500); step(2, 3000);
  },
  async finish(r) {
    this.timers.forEach(clearTimeout); this.timers = [];
    const c = r.check || {}, lvl = (c.level || "").toLowerCase();
    const vals = [
      c.transcript ? `“${c.transcript.length > 70 ? c.transcript.slice(0, 70) + "…" : c.transcript}”` : r.status === "unclear" ? t("busy.unclear") : "—",
      c.clone == null ? "—" : t("busy.clone", { pct: pct(c.clone) }) + (c.clone_confident === false ? t("busy.cloneUnsure") : ""),
      c.scam == null ? "—" : t("busy.scam", { pct: pct(c.scam) }) + (c.amount ? " · " + inr(c.amount) : ""),
      r.status === "error" ? t("busy.fail") : lvl === "high" ? t("busy.high") : lvl === "medium" ? t("busy.medium") : lvl === "low" ? t("busy.low") : r.ui.title,
    ];
    const flags = [false, (c.clone || 0) >= 0.6, (c.scam || 0) >= 0.5, lvl === "high" || r.status === "error"];
    for (let i = 0; i < 4; i++) {
      const l = this.li(i); l.classList.remove("waiting"); l.classList.add("active");
      await sleep(REDUCED || MUTE ? 60 : i === 3 ? 520 : 300);
      l.querySelector(".val").textContent = vals[i]; l.classList.replace("active", "done"); if (flags[i]) l.classList.add("flag");
    }
    await sleep(REDUCED || MUTE ? 100 : 650);
  },
};

let analyzeGen = 0;
async function analyze(fields) {
  const gen = ++analyzeGen;
  stopListening();
  clearTimers(); show("s-busy"); Stage.start();
  $("busySay").textContent = t("busy.say");
  speak({ text: t("busy.say"), lang: uiLang() });
  let r;
  try { r = await postForm("/api/analyze", fields); }
  catch (e) { r = { status: "error", ui: { color: "red", icon: "hand", title: t("status.error"), state: "error" }, speech: { text: t("status.errorSpeech"), lang: uiLang() }, next: "done", check: null }; }
  if (gen !== analyzeGen) return r; // Stop / a newer analyze already owns the UI
  await Stage.finish(r);
  if (gen !== analyzeGen) return r;
  current = { payment: r.payment, check: r.check, next: r.next };
  await transition(() => renderResult(r));
  if (gen === analyzeGen) await speak(r.speech);
  return r;
}

function kickerFor(state) {
  return ({ held: t("status.held"), error: t("status.error"), verifying: t("status.verifying"),
    pending: t("status.pending"), unclear: t("status.unclear"), released: t("status.released"),
    cancelled: t("status.cancelled"), safe: t("status.safe") }[state] || "");
}
function renderResult(r) {
  current.next = r.next;
  show("s-result");
  const ui = r.ui || {}, state = ui.state || "", box = $("statusBox");
  box.className = "status " + (ui.color || "yellow");
  void box.offsetWidth; box.classList.add("enter");
  $("statusIconUse").setAttribute("href", "icons.svg#" + (ICON[ui.icon] || "hand"));
  $("statusKicker").innerHTML = esc(kickerFor(state)) + '<span class="speaking" aria-hidden="true"><i></i><i></i><i></i><i></i></span>';
  $("statusTitle").textContent = ui.title || "";
  $("statusSay").textContent = (r.speech && r.speech.text) || "";
  const pay = r.payment || current.payment, c = r.check || current.check;
  const amount = (pay && pay.amount) || (c && c.amount);
  $("statusAmount").hidden = !amount;
  if (amount) {
    $("amtFig").textContent = inr(amount);
    const to = (pay && (pay.payee || pay.upi_id)) || (c && (c.payee || c.upi_id)) || "";
    const verb = { held: t("status.verb.held"), verifying: t("status.verb.verifying"), pending: t("status.verb.pending"), released: t("status.verb.released"), cancelled: t("status.verb.cancelled") }[pay ? pay.state : ""] || t("status.verb.asked");
    $("amtTo").textContent = (to ? "→ " + to + " · " : "") + verb;
  }
  $("simTag").hidden = !pay;
  const next = r.next;
  $("replyCard").hidden = !(next === "await_reply" || next === "retry" || next === "buttons_note");
  $("replyMic").hidden = next !== "await_reply";
  $("replyHint").textContent = next === "retry" ? t("status.hintRetry") : next === "buttons_note" ? t("status.hintButtons") : t("status.hintReply");
  $("bigButtons").classList.toggle("on", next === "buttons_note" || !!r.show_buttons);
  $("replyHeard").hidden = true; $("timer").textContent = ""; $("countdown").hidden = true;
  $("familyCard").hidden = !(next === "await_family");
  $("familyCard").classList.remove("answered");
  if (next === "await_family") {
    const who = (profile && profile.contact_name) || t("status.whoFallback");
    $("familyTitle").innerHTML = `${esc(t("status.calling", { who }))}<span class="dots"></span>`;
    $("familyText").textContent = t("status.callingText");
  }
  renderDetails(c, pay);
  if (next === "await_reply") startCountdown();
  if (next === "await_family") startPolling();
}
function meter(label, x, note, hot) {
  const cls = x == null ? "" : x >= 0.6 ? "hot" : x >= 0.4 ? "warm" : "";
  return `<div class="meter-row"><b>${label}</b><em>${pct(x)}</em>${note ? `<small>${note}</small>` : ""}<div class="meter ${cls}"><i data-w="${Math.round((x || 0) * 100)}"></i></div></div>`;
}
function renderDetails(c, p) {
  const d = $("details");
  if (!c) { d.innerHTML = `<p class="sub">${t("status.noCheck")}</p>`; return; }
  const unsure = c.clone_confident === false ? " · " + t("details.unsure") : "";
  d.innerHTML = `
    <blockquote lang="${esc(c.language || "hi")}">${esc(c.transcript || t("busy.unclear"))}</blockquote>
    ${meter(t("details.clone"), c.clone, esc(c.clone_method || "") + unsure)}
    ${meter(t("details.scam"), c.scam, "")}
    ${meter(t("details.payee"), c.new_payee, "")}
    <div class="formula">${t("details.formula", { risk: c.risk == null ? "–" : c.risk.toFixed(2), level: esc((c.level || "").toUpperCase()) })}</div>
    <dl class="kv">
      <dt>${t("details.amount")}</dt><dd>${c.amount ? inr(c.amount) : t("details.none")}</dd>
      <dt>${t("details.upi")}</dt><dd>${esc(c.upi_id || t("details.none"))}</dd>
      <dt>${t("details.who")}</dt><dd>${esc(c.payee || t("details.none"))}</dd>
      <dt>${t("details.why")}</dt><dd>${esc((c.reasons || []).join("; ") || t("details.none"))}</dd>
      <dt>${t("details.language")}</dt><dd>${esc((c.languages || [c.language]).filter(Boolean).join(" + ") || t("details.none"))} · ASR ${esc(c.asr_engine || "")} ${pct(c.asr_conf)}</dd>
      <dt>${t("details.wallet")}</dt><dd>${p ? `<span class="pill ${esc(p.state)}">${esc(p.state)}</span> ${t("details.simulated")}` : t("details.noPay")}</dd>
      <dt>${t("details.audio")}</dt><dd>${c.audio_deleted ? t("details.deleted") : t("details.none")}</dd>
    </dl>`;
  requestAnimationFrame(() => d.querySelectorAll(".meter i").forEach((i) => (i.style.width = i.dataset.w + "%")));
}

/* ================= the elder decides by voice ================= */
function clearTimers() { clearInterval(countdown); clearInterval(pollTimer); countdown = pollTimer = null; }
function startCountdown() {
  clearInterval(countdown); let left = 15; const C = 201;
  $("countdown").hidden = false; $("cdNum").textContent = left; $("cdBar").style.strokeDashoffset = 0;
  $("timer").textContent = t("status.timer");
  countdown = setInterval(async () => {
    left -= 1; $("cdNum").textContent = Math.max(left, 0); $("cdBar").style.strokeDashoffset = C * (1 - Math.max(left, 0) / 15);
    if (left <= 0) { clearInterval(countdown); if (current.payment && demoMode !== "genuine") await sendReply({ timeout: true }); }
  }, 1000);
}
async function sendReply({ text, blob, via = "voice", timeout = false }) {
  clearInterval(countdown);
  if (!current.payment) return;
  const r = timeout ? await api(`/api/payments/${current.payment.id}/timeout`, { method: "POST" })
    : await postForm("/api/voice-reply", { payment_id: current.payment.id, text, via, audio: blob ? new File([blob], "reply.webm", { type: blob.type }) : null });
  current.payment = r.payment;
  const next = r.payment.state === "released" || r.payment.state === "cancelled" ? "done"
    : r.outcome === "waiting_family" ? "await_family" : "await_reply";
  await transition(() => renderResult({ ui: r.ui, speech: r.speech, check: current.check, payment: r.payment, next, show_buttons: r.show_buttons }));
  $("replyHeard").hidden = !(r.heard || timeout); $("replyHeard").textContent = timeout ? t("status.timeoutHeard") : t("status.heard", { heard: r.heard, intent: r.parsed.intent.toUpperCase() });
  await speak(r.speech);
  return r;
}
async function replyByVoice() {
  clearInterval(countdown);
  const r = await listenOnce($("replyMic"), 6);
  return sendReply(r.blob ? { blob: r.blob } : { text: r.text });
}
function startPolling() {
  clearInterval(pollTimer);
  const pid = current.payment && current.payment.id; if (!pid) return;
  let seen = JSON.stringify([current.payment.state, current.payment.family_verdict]);
  pollTimer = setInterval(async () => {
    let payment; try { ({ payment } = await api(`/api/payments/${pid}`)); } catch (e) { return; }
    const key = JSON.stringify([payment.state, payment.family_verdict]);
    if (key === seen) return;
    seen = key; current.payment = payment; clearInterval(pollTimer);
    $("familyCard").classList.add("answered");
    const next = payment.state === "cancelled" || payment.state === "released" ? "done" : payment.family_verdict === "me" ? "await_reply" : "await_family";
    const ui = payment.state === "cancelled" ? { color: "green", icon: "shield", title: t("status.cancelled"), state: "cancelled" } : payment.ui;
    await sleep(REDUCED ? 0 : 450);
    await transition(() => renderResult({ ui, speech: payment.last_message, check: current.check, payment, next }));
    await speak(payment.last_message);
  }, 1500);
}

/* ================= demo mode: one tap plays the whole flow with synthetic samples ================= */
const EXPECT = { genuine: ["green", "low"], clone: ["red", "high"], digital: ["red", "high"], noisy: ["amber", "unclear"] };
async function renderSamples() {
  const list = await api("/api/samples"); const box = $("sampleList"); box.innerHTML = "";
  list.forEach((s, i) => {
    const kind = Object.keys(EXPECT).find((k) => s.id.startsWith(k)) || "noisy", [tone, word] = EXPECT[kind];
    const li = document.createElement("li");
    const title = uiLang() === "en" ? (s.title_en || s.title) : s.title;
    const tag = t("sample.tag." + word) || word;
    li.innerHTML = `<button data-sample="${esc(s.id)}"><span class="n">${(t("nums")[i] || (i + 1))}</span><span class="t">${esc(title)}<span class="tag ${tone}">${esc(tag)}</span><small>${t("sample.synthetic")}</small></span><span class="go" aria-hidden="true"><svg class="ico"><use href="icons.svg#play"/></svg></span></button>`;
    li.firstChild.onclick = () => runDemo(s); box.appendChild(li);
  });
}
async function playFile(url) {
  if (MUTE) return sleep(200);
  const a = new Audio(url); Viz.attachElement(a);
  await new Promise((r) => { a.onended = r; a.onerror = r; a.play().catch(r); });
  Viz.detach();
}
async function runDemo(s) {
  stopListening();
  Viz.ensure();
  demoMode = s.id.startsWith("genuine") ? "genuine" : (s.id.startsWith("clone") || s.id.startsWith("digital")) ? "clone" : "noisy";
  const genAtStart = analyzeGen; // Stop during sample playback bumps this — skip the later analyze
  show("s-busy"); Stage.reset(); $("busySay").textContent = t("busy.demoPlay");
  await playFile(`samples/${s.file}`);
  if (analyzeGen !== genAtStart) { demoMode = null; return; }
  const r = await analyze({ sample: s.file, source: "demo" });
  if (!r || r.aborted || analyzeGen !== genAtStart + 1) { demoMode = null; return; }
  if (demoMode === "genuine" && r.next === "await_reply") {
    await sleep(800); $("replyHeard").hidden = false; $("replyHeard").textContent = t("status.demoHaan");
    await playFile("samples/elder_haan.ogg");
    const blob = await (await fetch("samples/elder_haan.ogg")).blob();
    await sendReply({ blob });
  } else if (demoMode === "clone" && r.next === "await_family" && r.payment && r.payment.id) {
    $("familyText").textContent = t("status.demoFamily");
    await sleep(Q.has("fast") ? 500 : 4000);
    if (analyzeGen !== genAtStart + 1) { demoMode = null; return; }
    const p = await api(`/api/payments/${r.payment.id}`);
    if (!p.payment.family_verdict && p.payment.state !== "cancelled") await postJSON("/api/verify", { payment_id: r.payment.id, verdict: "not_me" });
  } else if (demoMode === "noisy" && r.next === "retry") {
    await sleep(800);
    if (analyzeGen !== genAtStart + 1) { demoMode = null; return; }
    await analyze({ sample: s.file, source: "demo-retry" });
  }
  demoMode = null;
}

/* ================= settings: which server ================= */
function openSettings(msg) {
  $("apiBase").value = API; $("apiStatus").textContent = msg || ""; $("apiStatus").className = "ok-line" + (msg ? " bad" : "");
  show("s-settings");
}
async function saveSettings() {
  const url = $("apiBase").value.trim().replace(/\/+$/, "");
  $("apiStatus").className = "ok-line"; $("apiStatus").textContent = t("settings.testing");
  try {
    const ctl = new AbortController(); const abortTimer = setTimeout(() => ctl.abort(), 6000);
    const r = await fetch(url + "/api/health", { signal: ctl.signal }); clearTimeout(abortTimer);
    if (!r.ok) throw new Error("HTTP " + r.status);
    const h = await r.json();
    if (url) localStorage.setItem("ruko.api", url); else localStorage.removeItem("ruko.api");
    API = url; $("apiStatus").className = "ok-line good"; $("apiStatus").textContent = t("settings.ok", { version: h.version || "" });
    await sleep(700); boot();
  } catch (e) { $("apiStatus").className = "ok-line bad"; $("apiStatus").textContent = t("settings.fail", { err: e.message }); }
}


let lastResult = null;
const _renderResult = renderResult;
renderResult = function (r) { lastResult = r; return _renderResult(r); };
window.addEventListener("ruko:lang", () => {
  if (typeof renderSamples === "function" && profile) renderSamples();
  if (lastResult && $("s-result") && $("s-result").classList.contains("on")) _renderResult(lastResult);
  if ($("s-home") && $("s-home").classList.contains("on") && $("recordNote") && !$("recordNote").classList.contains("rec")) {
    $("recordLabel").textContent = t("home.listen"); $("recordLabelVh").textContent = t("home.listenAria");
  }
});
window.addEventListener("ruko:theme", () => { try { Viz.kick(); } catch (e) {} });

/* ================= wiring ================= */
document.addEventListener("DOMContentLoaded", () => {
  $("consentYes").onclick = () => giveConsent(true);
  $("consentNo").onclick = () => giveConsent(false);
  document.querySelector('[data-listen="consent"]').onclick = async (e) => {
    const ans = await listenYesNo(); $("consentHeard").hidden = false; $("consentHeard").textContent = t("consent.heard", { ans });
    if (ans === "yes") giveConsent(true); else if (ans === "no") giveConsent(false);
  };
  document.querySelector('[data-listen="lang"]').onclick = async (e) => {
    const r = await listenOnce(e.currentTarget, 4); const heard = (r.text || "").toLowerCase();
    $("langHeard").hidden = false; $("langHeard").textContent = t("setupLang.heard", { text: r.text || "(audio)" });
    for (const [code, words] of Object.entries(LANG_WORDS)) if (words.some((w) => heard.includes(w))) return chooseLang(code);
    speak({ text: t("setupLang.retry"), lang: uiLang() });
  };
  document.querySelector('[data-listen="contact"]').onclick = async (e) => {
    const r = await listenOnce(e.currentTarget, 8); contactFrom(r.blob ? { audio: new File([r.blob], "c.webm") } : { text: r.text });
  };
  $("contactDemo").onclick = async () => { await playFile("samples/elder_contact.ogg"); const b = await (await fetch("samples/elder_contact.ogg")).blob(); contactFrom({ audio: new File([b], "contact.ogg") }); };
  $("contactYes").onclick = () => saveContact();
  $("contactNo").onclick = () => { contactAsk++; stopListening(); $("contactConfirm").classList.remove("on"); speak({ text: t("contact.retrySpeech"), lang: uiLang() }); };
  $("contactSave").onclick = () => saveContact($("cName").value.trim(), $("cPhone").value.trim(), $("cUpi").value.trim());
  $("recordNote").onclick = toggleRecordNote;
  $("fileInput").onchange = (e) => e.target.files[0] && analyze({ audio: e.target.files[0], source: "upload" });
  $("replyMic").onclick = replyByVoice;
  $("bigYes").onclick = () => current.next === "buttons_note" ? escalate(true) : sendReply({ text: "haan", via: "button" });
  $("bigNo").onclick = () => current.next === "buttons_note" ? escalate(false) : sendReply({ text: "nahi", via: "button" });
  $("backHome").onclick = () => { clearTimers(); show("s-home"); };
  $("resetBtn").onclick = async () => { await api("/api/reset", { method: "POST" }); toast(t("home.resetDone")); };
  $("changeSetup").onclick = () => show("s-lang");
  $("openSettings").onclick = () => openSettings();
  $("apiSave").onclick = saveSettings;
  $("settingsBack").onclick = () => (profile ? show("s-home") : boot());
  $("stopBtn").onclick = async () => {
    analyzeGen++; // drop any in-flight analyze UI update
    clearTimers(); Stage.reset();
    let r; try { r = await api("/api/stop", { method: "POST" }); } catch (e) { toast(t("settings.unreachable")); return; }
    current.next = "done"; await transition(() => renderResult({ ui: r.ui, speech: r.speech, check: current.check, payment: null, next: "done" })); speak(r.speech);
  };
  if (matchMedia("(min-width: 980px)").matches) $("detailBox").open = true;
  if ("serviceWorker" in navigator && !Q.has("nosw") && !NATIVE && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js").catch(() => {});
  boot();
});
async function escalate(askFamily) {
  const r = await postJSON("/api/escalate", { check_id: current.check && current.check.id, ask_family: askFamily });
  current.next = "done"; await transition(() => renderResult({ ui: r.ui, speech: r.speech, check: current.check, payment: null, next: "done" })); speak(r.speech);
}
