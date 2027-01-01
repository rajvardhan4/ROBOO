/* ═══════════════════════════════════════════════════════════════
   ROBOO — app logic: boot, bridge to Python, chat, voice, setup
   ═══════════════════════════════════════════════════════════════ */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const FEMALE = ["en-IN-NeerjaNeural", "hi-IN-SwaraNeural", "en-US-JennyNeural", "en-GB-SoniaNeural", "en-US-AvaNeural"];
const EAR = { min: .012, blocks: 4 };                  // how loud, and for how many 50 ms, the user must be
const THEMES = { cyan: "#19f0ff", amber: "#ffba28", azure: "#46a0ff", emerald: "#28ff96", crimson: "#ff3c5a", violet: "#b978ff" };

// Mock backend so the page can be previewed in a normal browser (?mock=1).
const MOCK = {
  _cfg: { nickname: "", user_name: "", provider: "", model: "", base_url: "", voice: "en-IN-PrabhatNeural", language: "en-IN", theme: "cyan", voice_enabled: true, auto_listen: false },
  async ui_ready() { return this.get_state(); },
  async get_state() {
    return { configured: !!this._cfg.nickname, config: { ...this._cfg, has_key: false },
      presets: { anthropic: { label: "Anthropic Claude", base: "https://api.anthropic.com", model: "claude-opus-5-5" }, gemini: { label: "Google Gemini", base: "", model: "auto" }, openai: { label: "OpenAI", base: "https://api.openai.com/v1", model: "gpt-4o-mini" }, ollama: { label: "Ollama (local)", base: "http://localhost:11434/v1", model: "llama3.2" }, custom: { label: "Custom (OpenAI-compatible)", base: "", model: "" } },
      voices: [["en-IN-PrabhatNeural", "Prabhat - English (India), male"]], languages: [["en-IN", "English (India)"]],
      memory: [{ fact: "Likes lofi music while coding", at: "2026-09-30" }], mic: { ok: true, device: "Mock mic" }, tools: [],
      modes: { low: "LOW", medium: "MEDIUM", fast: "FAST", superfast: "SUPER FAST" } };
  },
  async set_mode(m) { this._cfg.mode = m; return { ok: true, message: m + " mode on." };
  },
  async detect_provider(k) { return k.startsWith("sk-ant-") ? "anthropic" : k.startsWith("AIza") ? "gemini" : k.startsWith("sk-") ? "openai" : ""; },
  async fetch_models() { return { ok: true, models: ["model-a", "model-b"] }; },
  async save_setup(v) { await sleep(1200); Object.assign(this._cfg, v); return { ok: true, state: await this.get_state() }; },
  async save_prefs(v) { Object.assign(this._cfg, v); return this.get_state(); },
  _ev: { slots: { hi_m: { id: "aaaaaaaa1", name: "Demo Hindi man" }, hi_f: { id: "aaaaaaaa2", name: "Demo Hindi woman" }, en_m: { id: "aaaaaaaa3", name: "Demo English man" } },
    voices: [{ id: "aaaaaaaa1", name: "Demo Hindi man" }, { id: "aaaaaaaa2", name: "Demo Hindi woman" }, { id: "aaaaaaaa3", name: "Demo English man" }] },
  async eleven_connect(k) { await sleep(600); return k ? { ok: true, ...this._ev } : { ok: false, error: "Pehle ElevenLabs ki API key daalo." }; },
  async eleven_voices() { return { ok: true, ...this._ev }; }, async eleven_sample() { return { ok: false, error: "Mock" }; },
  async eleven_pick() { return { ok: false, error: "Mock" }; }, async eleven_add() { return { ok: false, error: "Mock" }; }, async eleven_off() { return { ok: true }; },
  async send_text(t) {
    NX.on({ type: "chat", role: "user", text: t }); NX.on({ type: "state", state: "THINKING" });
    await sleep(500); NX.on({ type: "task", id: "a1", name: "web_search", status: "running", detail: "query=" + t });
    await sleep(900); NX.on({ type: "task", id: "a1", name: "web_search", status: "done", detail: "6 results", ms: 812 });
    NX.on({ type: "intel", kind: "weather", title: "Delhi", data: { city: "Delhi", temp_c: 31, feels_c: 34, desc: "Haze", humidity: 48, wind_kmph: 9, forecast: [{ date: "Wed", max: 33, min: 24 }, { date: "Thu", max: 32, min: 23 }, { date: "Fri", max: 34, min: 25 }] } });
    NX.on({ type: "chat", role: "assistant", text: "Mock mode: this is how replies appear, typed out live in the comms log." });
    NX.on({ type: "speak", audio: null, text: "Mock mode reply." });
  },
  async mic_press() { return { ok: true, armed: true }; }, async stop() {},
  async speech_done() { NX.on({ type: "state", state: "IDLE" }); },
  async barge() {}, async clear_chat() {}, async delete_memory() { return []; }, async greet() {},
  async stats() {
    const r = () => Math.random() * 100;
    return { cpu: 20 + Math.random() * 40, cores: Array.from({ length: 12 }, r), ram: 63, ram_used: 10.1, ram_total: 16, disk: 71, up: Math.random() * 90e3, down: Math.random() * 600e3, procs: 312, battery: 84, plugged: true, uptime: 49000 };
  },
  async speech_gap() {}, async dock_to() {}, async win_minimize() {}, async win_maximize() {}, async win_close() {},
};

const NX = {
  api: null, st: null, typingQ: [], lastUser: "", audio: null,

  // ── python -> page ──────────────────────────────────────────────
  on(ev) {
    switch (ev.type) {
      case "state": this.setState(ev.state); break;
      case "ear_min": if (!EAR.set) { EAR.set = true; EAR.min = Math.min(EAR.min, ev.min); } break;
      case "chat": this.addMsg(ev.role, ev.text, ev.source); break;
      case "task": this.task(ev); break;
      case "intel": this.intel(ev); break;
      case "stream": this.streamMsg(ev.text); break;
      case "speak": this.speak(ev); break;
      case "speak_end": this.speakEnd(ev); break;
      case "speak_stop": if (this.utts.some((u) => u.id === ev.id)) this.stopSpeech(); else this.kill(ev.id); break;
      case "mic": HUD.S.mic = ev.level; break;
      case "mic_status": this.micStatus(ev.ok, ev.device); break;
      case "speak_resume": this.goOn(); break;
      case "ear": this.openEar(); break;
      case "reminder": this.toast("REMINDER", ev.message); break;
      case "notice": this.toast(ev.title, ev.message); break;
      case "dock": HUD.S.paused = ev.mini; break;      // the small window is drawn by Python
      case "stop": this.stop(); break;
      case "skip": case "merge": [...$("chat").querySelectorAll(".msg.user")].pop()?.remove(); break;   // not for ROBOO / goes on in the next one
      case "hotkey_name": this.hotkey = ev.name; this.ticker(); $("micBtn").title = `Talk (Ctrl+Space here, ${ev.name} from any app)`; break;
      case "hotkey": if (!document.querySelector(".overlay.show")) this.micPress(); break;
      case "memory": if (this.st) { this.st.memory = ev.facts; this.renderMemory(); } break;
      case "mode": this.activeModel = null; this.showMode(ev.mode); break;
      case "model": this.activeModel = ev.model; this.showMode(ev.mode); break;
    }
  },

  setState(s) {
    HUD.S.state = s;
    const el = $("stateText");
    const label = { IDLE: "STANDBY", RECOGNISING: "DECODING SPEECH" }[s] || s;
    el.textContent = label; el.dataset.s = s;
    const busy = ["THINKING", "PROCESSING", "RECOGNISING"].includes(s);
    $("micBtn").classList.toggle("live", s === "LISTENING");
    $("micBtn").classList.toggle("busy", busy);
    $("stopBtn").classList.toggle("show", busy || s === "SPEAKING");
    $("micLabel").textContent = s === "LISTENING" ? "LISTENING... SPEAK NOW"
      : s === "RECOGNISING" ? "DECODING..." : busy ? "WORKING..."
      : s === "SPEAKING" ? "TAP TO INTERRUPT" : "TAP TO SPEAK";
  },

  // ── chat ────────────────────────────────────────────────────────
  // The reply grows in place while the AI is still writing it.
  streamMsg(text) {
    if (!this.live) this.live = this.addMsg("assistant", "", "", true, true);
    this.live.textContent = text;
    $("chat").scrollTop = $("chat").scrollHeight;
  },

  addMsg(role, text, source, old, now) {
    if (role === "assistant" && this.live && !old) {   // the finished text of the live message
      this.live.textContent = text; this.live = null; return;
    }
    const chat = $("chat");
    const m = document.createElement("div");
    m.className = `msg ${role}`;
    const who = role === "user" ? (this.st?.config.user_name || "YOU") : (this.st?.config.nickname || "ROBOO");
    const time = old && !now ? "EARLIER" : new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    m.innerHTML = `<div class="meta">${esc(who.toUpperCase())} // ${time}${source === "voice" ? " // VOICE" : ""}</div><div class="body"></div>`;
    chat.appendChild(m);
    const body = m.querySelector(".body");
    if (role === "assistant" && !old) {
      body.classList.add("typing");
      let i = 0;
      const step = () => {
        i = Math.min(text.length, i + Math.max(1, Math.ceil(text.length / 90)));
        body.textContent = text.slice(0, i); chat.scrollTop = chat.scrollHeight;
        if (i < text.length) requestAnimationFrame(step); else body.classList.remove("typing");
      };
      step();
    } else { body.textContent = text; }
    while (chat.children.length > 80) chat.firstChild.remove();
    chat.scrollTop = chat.scrollHeight;
    return body;
  },

  task(ev) {
    const box = $("tasks");
    box.querySelector(".empty")?.remove();
    let el = ev.id && box.querySelector(`[data-id="${ev.id}"]`);
    if (!el) {
      el = document.createElement("div"); el.className = "task"; if (ev.id) el.dataset.id = ev.id;
      el.innerHTML = `<i class="ic"></i><span class="nm"></span><span class="ms"></span><span class="dt"></span>`;
      box.prepend(el);
    }
    el.className = `task ${ev.status === "running" || ev.status === "scheduled" ? "" : ev.status}`;
    el.querySelector(".nm").textContent = ev.say || ev.name.replace(/_/g, " ");
    el.querySelector(".nm").classList.toggle("say", !!ev.say);
    el.querySelector(".dt").textContent = ev.detail || "";
    el.querySelector(".ms").textContent = ev.ms != null ? `${ev.ms}ms` : ev.status === "scheduled" ? "SCHED" : "...";
    while (box.children.length > 25) box.lastChild.remove();
  },

  intel(ev) {
    const box = $("intelCards");
    $("radar").style.display = "none";
    let html = `<div class="icard"><h4>${esc(ev.kind)} // ${esc(ev.title)}</h4>`;
    if (ev.kind === "search") {
      html += (ev.items || []).map((x) => `<div class="res" data-url="${esc(x.url)}"><b>${esc(x.title)}</b><span>${esc(x.snippet)}</span></div>`).join("") || "<div class='empty'>NO RESULTS</div>";
    } else if (ev.kind === "weather") {
      const d = ev.data;
      html += `<div class="wx"><div class="t">${esc(d.temp_c)}°</div><div class="d">${esc(d.desc)}<small>FEELS ${esc(d.feels_c)}° · HUM ${esc(d.humidity)}% · WIND ${esc(d.wind_kmph)} KM/H</small></div></div>
        <div class="fc">${(d.forecast || []).map((f) => `<div>${esc(String(f.date).slice(5) || f.date)}<br>${esc(f.max)}° / ${esc(f.min)}°</div>`).join("")}</div>`;
    } else if (ev.kind === "video") {
      html += `<div class="res" data-url="${esc(ev.url)}"><img src="https://i.ytimg.com/vi/${esc(ev.id)}/hqdefault.jpg" alt=""><b>▶ ${esc(ev.title)}</b></div>`;
    } else if (ev.kind === "image") {
      html += `<img src="data:image/jpeg;base64,${ev.b64}" alt="">`;
    }
    box.innerHTML = html + "</div>";
    box.querySelectorAll("[data-url]").forEach((el) => el.onclick = () => this.api.send_text(`Open this link: ${el.dataset.url}`));
  },

  // ── voice out ───────────────────────────────────────────────────
  ensureAudio() {
    if (this.actx) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    this.actx = new AC();
    this.analyser = this.actx.createAnalyser();
    this.analyser.fftSize = 256; this.analyser.smoothingTimeConstant = .72;
    this.analyser.connect(this.actx.destination);
    this.freq = new Uint8Array(this.analyser.frequencyBinCount);
    const tick = () => {
      if (this.playing) {
        this.analyser.getByteFrequencyData(this.freq);
        let s = 0; for (let i = 2; i < 60; i++) s += this.freq[i];
        HUD.S.amp = Math.min(1, s / 58 / 170); HUD.S.freq = this.freq;
      } else if (this.fakeSpeak) {
        HUD.S.amp = .25 + .35 * Math.abs(Math.sin(performance.now() / 90)); HUD.S.freq = null;
      } else { HUD.S.amp *= .85; HUD.S.freq = null; }
      requestAnimationFrame(tick);
    };
    tick();
  },

  // A reply arrives sentence by sentence (seq 0, 1, ...) while it is still being
  // written; "speak_end" then says how many there were. Chunks can come out of
  // order. A chunk without audio is spoken by the PC's own voice, which is instant.
  // Two replies can overlap ("still working" during a long job): they take turns, nothing is lost.
  utts: [],
  utterance(id) {
    this.ensureAudio();
    if (this.actx.state === "suspended") this.actx.resume();
    if (this.dead(id)) return null;                    // a reply that was cut off
    let u = this.utts.find((x) => x.id === id);
    if (!u) this.utts.push(u = { id, total: null, parts: {}, next: 0, busy: false, done: false });
    return u;
  },
  dead(id) { return !!this.deadIds?.has(id); },
  kill(id) { (this.deadIds = this.deadIds || new Set()).add(id); },

  speak(ev) {
    const u = this.utterance(ev.id ?? Math.random().toString(36)); if (!u) return;
    u.parts[ev.seq ?? 0] = ev;
    if (ev.seq == null) u.total = 1;
    this.playNext();
  },
  speakEnd(ev) {
    if (!ev.total) return;                             // nothing was spoken
    if (this.dead(ev.id)) {                            // cut off earlier: still report the end
      if (!this.utts.length) this.api.speech_done();
      return;
    }
    const u = this.utterance(ev.id); if (!u) return;
    u.total = ev.total; this.playNext();
  },

  playNext() {
    if (this.utt?.busy) return;
    const over = (u) => u.total != null && u.next >= u.total;
    const ended = this.utts.filter(over);
    ended.forEach((u) => { u.done = true; this.kill(u.id); });
    this.utts = this.utts.filter((u) => !u.done);
    const ready = (u) => u && !u.done && u.parts[u.next];
    const u = ready(this.utt) ? this.utt : this.utts.find(ready);
    if (!u) {
      this.playing = false; this.fakeSpeak = false;
      if (!this.utts.length) {
        if (!ended.length) return;
        this.api.speech_done(); setTimeout(() => { if (!this.utts.length) $("subtitle").textContent = ""; }, 600);
      } else {                                         // still being written, or working
        const w = this.utts.find((x) => x.next);
        if (w) this.api.speech_gap(w.id, w.next);
      }
      return;
    }
    const part = u.parts[u.next];
    this.utt = u; u.busy = true;
    this.subtitle(part.text);
    const after = () => { if (this.utt !== u || u.done) return; u.busy = false; u.next++; this.playNext(); };
    if (part.audio) {
      const a = new Audio("data:audio/mpeg;base64," + part.audio);
      this.audio = a;
      try { this.actx.createMediaElementSource(a).connect(this.analyser); } catch (e) { /* plays without viz */ }
      a.onended = after; a.onerror = after;
      this.playing = true; this.fakeSpeak = false; this.setState("SPEAKING");
      a.play().catch(() => { if (u.done || !u.busy) return; this.playing = false; this.browserSpeak(part, after); });
    } else { this.browserSpeak(part, after); }
  },

  // The PC's own voice of the chosen gender, Indian English first.
  localVoice(female) {
    const rank = (v) => (/(en-IN)/i.test(v.lang) ? 0 : 10)
      + (/heera|zira|neerja|jenny|female/i.test(v.name) === female ? 0 : 5) + (v.localService ? 0 : 20);
    return speechSynthesis.getVoices().filter((v) => /^en/i.test(v.lang)).sort((a, b) => rank(a) - rank(b))[0];
  },
  browserSpeak(part, done) {
    if (!("speechSynthesis" in window) || !part.text) return done();
    const u = new SpeechSynthesisUtterance(part.text);
    const v = this.localVoice(FEMALE.includes(part.voice));
    if (v) { u.voice = v; u.lang = v.lang; }
    u.rate = 1.08;
    let over = false;
    const once = () => { if (!over) { over = true; clearTimeout(limit); done(); } };
    const limit = setTimeout(once, 4000 + part.text.length * 120);   // onend is not guaranteed
    u.onend = once; u.onerror = once;
    this.playing = false; this.fakeSpeak = true; this.setState("SPEAKING");
    this._u = u;                                       // keep it alive, or onend is lost
    speechSynthesis.speak(u);
  },

  stopSpeech() {
    this.utts.forEach((u) => { u.done = true; u.busy = false; this.kill(u.id); });
    this.utts = []; this.utt = null;
    if (this.audio) { this.audio.onended = null; this.audio.onerror = null; this.audio.pause(); this.audio = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    this.playing = false; this.fakeSpeak = false;
  },

  subtitle(text) {
    const el = $("subtitle"), words = String(text || "").split(/\s+/);
    clearInterval(this._subT);
    let i = 0; el.textContent = "";
    this._subT = setInterval(() => {
      i++; el.textContent = words.slice(Math.max(0, i - 14), i).join(" ");
      if (i >= words.length) clearInterval(this._subT);
    }, 200);
  },

  // ── voice in ────────────────────────────────────────────────────
  async micPress() {
    this.ensureAudio();
    if (HUD.S.state === "SPEAKING") { this.stopSpeech(); this.api.speech_done(); }
    const r = await this.api.mic_press();
    if (!r.ok) this.toast("MICROPHONE", r.error || "Not available");
  },
  micStatus(ok, device) {
    $("chipMic").classList.toggle("on", !!ok);
    $("chipMic").title = device || "No microphone";
    if (!ok) this.toast("MICROPHONE", "No working microphone found - typing still works.");
  },

  send() {
    const t = $("cmd").value.trim(); if (!t) return;
    this.ensureAudio();
    if (HUD.S.state === "SPEAKING") this.api.speech_done();   // reopens the mic
    this.stopSpeech();
    $("cmd").value = "";
    this.api.send_text(t);
  },

  // ── talking over ROBOO ──────────────────────────────────────────
  // The browser takes ROBOO's own voice out of this microphone signal (echo cancellation),
  // so whatever is loud in it while ROBOO speaks is the user.
  async openEar() {
    if (this.ear || !navigator.mediaDevices) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false } });
      const cx = new AudioContext({ sampleRate: 16000 });
      const code = `registerProcessor("ear", class extends AudioWorkletProcessor {
        constructor() { super(); this.b = new Float32Array(800); this.n = 0; }
        process(i) { for (const v of i[0][0] || []) { this.b[this.n++] = v; if (this.n === 800) { this.port.postMessage(this.b.slice()); this.n = 0; } } return true; }
      });`;
      await cx.audioWorklet.addModule(URL.createObjectURL(new Blob([code], { type: "text/javascript" })));
      const node = new AudioWorkletNode(cx, "ear");
      cx.createMediaStreamSource(stream).connect(node); node.connect(cx.destination);     // it plays nothing
      node.port.onmessage = (e) => this.heard(e.data);
      this.ear = { cx, stream, node, last: [], room: [], loud: 0, n: 0, top: 0 };
    } catch (e) { console.warn("no interruption by voice:", e.message); }
  },
  heard(x) {                                           // every 50 ms
    const E = this.ear; if (!E) return;
    let s = 0; for (const v of x) s += v * v;
    const r = Math.sqrt(s / x.length);
    E.last.push(x); if (E.last.length > 18) E.last.shift();
    if (!this.playing || !this.audio || this.audio.paused) {
      E.room.push(r); if (E.room.length > 60) E.room.shift();
      E.loud = E.n = 0; return;
    }
    E.n++; E.top = Math.max(E.top, r);
    const room = [...E.room].sort((a, b) => a - b)[Math.floor(E.room.length * .85)] || 0;
    const need = Math.max(EAR.min, room * 2.5) * (E.n < 8 ? 2 : 1);   // the first moments are not clean yet
    E.loud = r > need ? E.loud + 1 : Math.max(0, E.loud - .5);
    if (E.loud >= EAR.blocks) this.interrupted();
  },
  interrupted() {
    const E = this.ear, u = this.utt; E.loud = 0;
    this.audio.pause(); this.playing = false; this.setState("LISTENING");
    const pcm = new Int16Array(E.last.length * 800);
    E.last.forEach((b, i) => b.forEach((v, k) => { pcm[i * 800 + k] = Math.max(-1, Math.min(1, v)) * 32767; }));
    let t = ""; new Uint8Array(pcm.buffer).forEach((b) => { t += String.fromCharCode(b); });
    this.api.barge(u.id, btoa(t));
  },
  goOn() {
    EAR.min = Math.min(.1, EAR.min * 1.8);             // it was only a noise or an echo: be less touchy
    if (!this.audio || !this.utt || this.utt.done) return this.api.speech_done();
    this.playing = true; this.setState("SPEAKING"); this.audio.play();
  },

  // Drop whatever is going on: speech, the AI's turn, queued requests.
  stop() {
    this.stopSpeech(); $("subtitle").textContent = "";
    this.api.stop(); this.api.speech_done();
  },

  // ── memory / toasts ───────────────────────────────────
  openMemory() { this.renderMemory(); $("memory").classList.add("show"); },
  closeMemory() { $("memory").classList.remove("show"); },
  renderMemory() {
    const list = this.st?.memory || [];
    $("memList").innerHTML = list.length ? list.map((m, i) => `<div class="m" style="animation-delay:${i * 30}ms"><p>${esc(m.fact)}</p><small>${esc(m.at)}</small><button onclick="NX.delMem(${i})">✕</button></div>`).join("")
      : `<div class="empty">MEMORY BANK EMPTY — tell your assistant about yourself</div>`;
  },
  async delMem(i) { this.st.memory = await this.api.delete_memory(i); this.renderMemory(); },
  toast(title, msg) {
    const t = document.createElement("div"); t.className = "toast";
    t.innerHTML = `<b>${esc(title)}</b>${esc(msg)}`; $("toasts").appendChild(t);
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 600); }, 6000);
  },
  clearChat() { $("chat").innerHTML = ""; $("tasks").innerHTML = `<div class="empty">NO ACTIVE TASKS</div>`; $("intelCards").innerHTML = ""; $("radar").style.display = ""; this.api.clear_chat(); },
  win(a) { this.api["win_" + a]?.(); },

  // ── speed modes ─────────────────────────────────────────────────
  renderModes() {
    const box = $("modes"), modes = this.st?.modes || {};
    const tips = { low: "Deep thinking - best for complex tasks (slowest)", medium: "Balanced",
      fast: "Quick and smart (default)", superfast: "Fastest replies" };
    box.innerHTML = Object.entries(modes).map(([k, v]) =>
      `<button data-m="${k}" title="${tips[k] || ""}">${esc(v)}</button>`).join("");
    box.querySelectorAll("button").forEach((b) => b.onclick = async () => {
      this.showMode(b.dataset.m);
      const r = await this.api.set_mode(b.dataset.m);
      if (r?.message) this.toast("MODE", r.message);
    });
    this.showMode(this.st?.config.mode || "fast");
  },
  showMode(m) {
    if (!m) return;
    if (this.st) this.st.config.mode = m;
    $("modes").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.m === m));
    const c = this.st?.config || {}, p = this.st?.presets?.[c.provider];
    if (this.st?.configured) $("brandModel").textContent = `${(p?.label || c.provider || "").toUpperCase()} · ${this.activeModel || c.model}`;
  },

  // ── status / chrome ─────────────────────────────────────────────
  applyState(st) {
    this.st = st;
    const c = st.config;
    document.documentElement.dataset.theme = c.theme || "cyan";
    HUD.refreshTheme();
    const nick = (c.nickname || "ROBOO").toUpperCase();
    HUD.S.nick = nick; document.title = nick;
    const bn = $("brandName"); bn.textContent = nick; bn.dataset.text = nick;
    const p = st.presets[c.provider];
    $("brandModel").textContent = st.configured ? `${(p?.label || c.provider).toUpperCase()} · ${c.model}` : "NOT LINKED";
    $("chipAI").classList.toggle("on", st.configured);
    $("chipAI").title = st.configured ? `${p?.label} / ${c.model}` : "No AI connected";
    $("chipMic").classList.toggle("on", !!st.mic?.ok);
    this.renderModes();
    this.ticker();
  },

  ticker() {
    const c = this.st?.config || {};
    const items = [`${(c.nickname || "ROBOO").toUpperCase()} ONLINE`, `PROVIDER ${String(c.provider || "none").toUpperCase()}`, `MODEL ${c.model || "-"}`,
      `VOICE ${c.voice || "-"}`, `SKILLS ${this.st?.tools?.length || 0}`, "CTRL+SPACE = TALK", ...(this.hotkey ? [`${this.hotkey.toUpperCase()} = TALK FROM ANY APP`] : []), "ESC = STOP",
      ...Array.from({ length: 4 }, () => "0x" + Math.floor(Math.random() * 0xffffff).toString(16).toUpperCase().padStart(6, "0"))];
    const s = items.join("   ◆   ") + "   ◆   ";
    $("ticker").textContent = s + s;
  },

  async pollStats() {
    try {
      const s = await this.api.stats();
      HUD.S.stats = s; HUD.pushNet(s.up, s.down);
      const kb = (b) => b > 1e6 ? (b / 1e6).toFixed(1) + " MB/s" : (b / 1e3).toFixed(0) + " KB/s";
      $("rUpS").textContent = kb(s.up); $("rDown").textContent = kb(s.down);
      $("rRam").textContent = `${s.ram_used} / ${s.ram_total} GB`; $("rProcs").textContent = s.procs;
      const u = s.uptime; $("rUp").textContent = `${Math.floor(u / 3600)}h ${String(Math.floor(u % 3600 / 60)).padStart(2, "0")}m`;
    } catch (e) { /* ignore */ }
    $("chipNet").classList.toggle("on", navigator.onLine);
  },

  clock() {
    const d = new Date();
    $("clock").textContent = d.toLocaleTimeString([], { hour12: false });
    $("date").textContent = d.toLocaleDateString([], { weekday: "short", day: "2-digit", month: "short", year: "numeric" }).toUpperCase();
  },

  glitchLoop() {
    document.querySelectorAll(".glitch").forEach((el) => { el.classList.add("g"); setTimeout(() => el.classList.remove("g"), 360); });
    setTimeout(() => this.glitchLoop(), 3500 + Math.random() * 4000);
  },

  // ── boot ────────────────────────────────────────────────────────
  async boot() {
    const lines = ["BIOS HANDSHAKE ........................ OK", "LOADING NEURAL CORE KERNEL .............. OK",
      "MOUNTING MEMORY BANKS ................... OK", "CALIBRATING AUDIO ARRAYS ................ OK",
      "SYNCING HOLOGRAPHIC RENDERER ............ OK", "ESTABLISHING AI UPLINK .................. OK",
      "LOADING SKILL MATRIX .................... OK", "SECURITY PROTOCOLS ARMED ................ OK", "ALL SYSTEMS NOMINAL."];
    const log = $("bootLog");
    for (let i = 0; i < lines.length; i++) {
      const [a, b] = lines[i].split(/(OK)$/);
      log.innerHTML += `&gt; ${esc(a)}${b ? '<span class="ok">OK</span>' : ""}\n`;
      log.scrollTop = log.scrollHeight;
      const p = Math.round((i + 1) / lines.length * 100);
      $("bootFill").style.width = p + "%"; $("bootPct").textContent = p;
      await sleep(170 + Math.random() * 120);
    }
    await sleep(350);
  },

  async init() {
    HUD.start();
    this.clock(); setInterval(() => this.clock(), 1000);
    const bootDone = window.pywebview?.api && sessionStorage.again ? 0 : this.boot();
    sessionStorage.again = 1;
    this.api = await getApi();
    const st = await this.api.ui_ready();
    this.applyState(st);
    this.fillSetup();
    (st.chat || []).slice(-20).forEach((m) => this.addMsg(m.role, m.text, "", true));
    await bootDone;
    $("boot").classList.add("gone");
    $("app").classList.add("on");
    setTimeout(() => $("boot").remove(), 1000);
    this.pollStats(); setInterval(() => this.pollStats(), 1000);
    this.glitchLoop();
    this.bindKeys();
    HUD.S.paused = !!st.mini;
    if (st.again) return;                              // the page was reloaded: no second greeting
    if (!st.configured) this.openSetup(false);
    else setTimeout(() => this.api.greet(), 900);
  },

  bindKeys() {
    $("cmd").addEventListener("keydown", (e) => { if (e.key === "Enter") this.send(); });
    $("sendBtn").onclick = () => this.send();
    $("micBtn").onclick = () => this.micPress();
    $("stopBtn").onclick = () => this.stop();
    $("reactor").onclick = () => this.micPress();   // the core itself is a talk button
    window.addEventListener("keydown", (e) => {
      if (e.ctrlKey && e.code === "Space") { e.preventDefault(); this.micPress(); }
      if (e.key === "Escape") {
        if ($("memory").classList.contains("show")) return this.closeMemory();
        if (["SPEAKING", "THINKING", "PROCESSING"].includes(HUD.S.state)) this.stop();
      }
    });
    // any first interaction unlocks audio
    window.addEventListener("pointerdown", () => { this.ensureAudio(); this.actx.state === "suspended" && this.actx.resume(); }, { once: true });
  },

  // ── setup / settings ────────────────────────────────────────────
  fillSetup() {
    const st = this.st, c = st.config;
    $("fProvider").innerHTML = Object.entries(st.presets).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("");
    $("fVoice").querySelectorAll("button").forEach((b) => b.onclick = () => this.pickVoice(b.dataset.v));
    $("fLang").innerHTML = st.languages.map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    $("themes").innerHTML = Object.entries(THEMES).map(([k, v]) => `<button type="button" data-t="${k}" title="${k}" style="background:${v};box-shadow:0 0 12px ${v}"></button>`).join("");
    $("themes").querySelectorAll("button").forEach((b) => b.onclick = () => this.pickTheme(b.dataset.t));
    $("fNick").oninput = () => { const v = ($("fNick").value || "YOUR AI").toUpperCase(); $("nickPreview").textContent = v; $("nickPreview").dataset.text = v; };
    $("fKey").oninput = () => { clearTimeout(this._kt); this._kt = setTimeout(() => this.detect(), 350); };
    $("fProvider").onchange = () => this.providerChanged(true);
    if (!this._bound) {
      this._bound = true;
      $("setup").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") this.activate(true); });
    }
  },

  loadForm() {
    const c = this.st.config;
    $("fNick").value = c.nickname || ""; $("fNick").oninput();
    $("fUser").value = c.user_name || "";
    $("fKey").value = ""; $("fKey").placeholder = c.has_key ? `Saved key ${c.key_hint} — leave blank to keep` : "Paste any AI API key - Claude, Gemini, OpenAI, Groq, OpenRouter...";
    $("fProvider").value = c.provider || "anthropic";
    $("fModel").value = c.provider === "gemini" && c.model === "gemini-flash-latest" ? "auto" : c.model || ""; $("fBase").value = c.base_url || "";
    this.pickVoice(FEMALE.includes(c.voice) ? "en-IN-NeerjaNeural" : "en-IN-PrabhatNeural");
    $("fLang").value = c.language;
    $("fVoiceOn").checked = !!c.voice_enabled; $("fAuto").checked = !!c.auto_listen;
    this.pickTheme(c.theme || "cyan", true);
    this.providerChanged(false);
    if (!$("fModel").value) $("fModel").value = this.st.presets[$("fProvider").value]?.model || "";
    $("setupMsg").textContent = ""; $("setupMsg").className = "setup-msg";
    $("saveAnyway").style.display = "none"; $("detectBadge").classList.remove("show");
  },

  openSetup(settings) {
    this.settingsMode = settings;
    $("setup").classList.toggle("settings", settings);
    $("setupKicker").textContent = settings ? "SYSTEM CONFIGURATION // SETTINGS" : "FIRST BOOT // SYSTEM INITIALIZATION";
    $("activateBtn").querySelector("span").textContent = settings ? "SAVE" : "ACTIVATE";
    this.loadForm();
    if (settings) this.elevenLoad();
    $("setup").classList.add("show");
    setTimeout(() => $(settings ? "fNick" : "fNick").focus(), 300);
  },
  openSettings() { this.openSetup(true); },
  closeSettings() { this.pickTheme(this.st.config.theme || "cyan", true); $("setup").classList.remove("show"); },

  pickVoice(v) {
    this.voice = v;
    $("fVoice").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.v === v));
  },

  // ── ElevenLabs: four voices, each can be swapped ─────────────────
  SLOTS: { hi_m: "HINDI \u2642", hi_f: "HINDI \u2640", en_m: "ENGLISH \u2642", en_f: "ENGLISH \u2640" },
  elevenSay(text, kind) { const m = $("eMsg"); m.textContent = text; m.className = "hint " + (kind || ""); },
  async elevenLoad() {
    const on = !!this.st.config.has_eleven;
    $("eleven").classList.toggle("on", on); $("eSlots").innerHTML = ""; $("eKey").value = "";
    $("eKey").placeholder = on ? "Saved key \u2014 leave blank to keep" : "Paste your ElevenLabs API key";
    if (!on) return;
    const r = await this.api.eleven_voices();
    if (r.ok) this.elevenShow(r.slots, r.voices); else this.elevenSay(r.error, "bad");
  },
  elevenShow(slots, voices) {
    this.eVoices = voices; this.eSlots = slots;
    $("eleven").classList.add("on");
    $("eSlots").innerHTML = Object.entries(this.SLOTS).map(([s, label]) => {
      const now = slots[s], all = now && !voices.some((v) => v.id === now.id) ? [now, ...voices] : voices;
      return `<div class="slot"><span>${label}</span><select data-s="${s}">${now ? "" : `<option value="">free voice</option>`}${all.map((v) =>
        `<option value="${esc(v.id)}"${now && v.id === now.id ? " selected" : ""}>${esc(v.name)}</option>`).join("")}</select><button type="button" class="ghost" data-p="${s}">\u25B6</button></div>`;
    }).join("");
    $("eSlots").querySelectorAll("select").forEach((x) => x.onchange = () => this.elevenPick(x.dataset.s, x.value, x.selectedOptions[0].textContent));
    $("eSlots").querySelectorAll("button").forEach((b) => b.onclick = async () => {
      this.elevenSay("..."); const r = await this.api.eleven_sample(b.dataset.p);
      if (r.ok) { this.elevenSay("Playing the sample.", "ok"); new Audio("data:audio/mpeg;base64," + r.audio).play(); } else this.elevenSay(r.error, "bad");
    });
  },
  async elevenConnect() {
    const b = $("eConnect"); b.textContent = "..."; b.disabled = true;
    this.elevenSay("Looking for four voices that work with this key. This takes up to a minute.");
    const r = await this.api.eleven_connect($("eKey").value.trim());
    b.textContent = "CONNECT"; b.disabled = false;
    if (!r.ok) return this.elevenSay(r.error, "bad");
    this.st.config.has_eleven = true; $("eKey").value = ""; $("eKey").placeholder = "Saved key \u2014 leave blank to keep";
    this.elevenShow(r.slots, r.voices);
    const n = Object.keys(r.slots).length;
    this.elevenSay(n === 4 ? "Connected. MALE or FEMALE above decides who speaks; Hindi or English goes by itself." : `Connected. ${n} of 4 voices found; choose the others below.`, "ok");
  },
  async elevenPick(slot, id, name) {
    if (!id) return;
    this.elevenSay("Trying the voice...");
    const r = await this.api.eleven_pick(slot, id, name);
    if (!r.ok) { this.elevenSay(r.error, "bad"); return this.elevenShow(this.eSlots, this.eVoices); }
    this.eSlots = r.slots; this.elevenSay("Saved.", "ok"); new Audio("data:audio/mpeg;base64," + r.audio).play();
  },
  elevenById() {
    const id = $("eId").value.trim();
    if (!/^[A-Za-z0-9]{8,40}$/.test(id)) return this.elevenSay("That does not look like a voice ID.", "bad");
    this.eVoices = [{ id, name: "ID " + id.slice(0, 8) }, ...this.eVoices.filter((v) => v.id !== id)];
    this.elevenShow(this.eSlots, this.eVoices); $("eId").value = ""; this.elevenSay("Added. Now choose it in one of the four lists.", "ok");
  },
  async elevenOwn() {
    const f = $("eFile").files[0];
    if (!f) return this.elevenSay("Choose a recording first.", "bad");
    if (!$("eMine").checked) return this.elevenSay("Tick the box: only your own voice, or with its owner's permission.", "bad");
    if (f.size > 1e7) return this.elevenSay("The recording must be smaller than 10 MB.", "bad");
    this.elevenSay("Uploading. This can take a minute.");
    const data = await new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.readAsDataURL(f); });
    const r = await this.api.eleven_add($("eName").value.trim(), f.name, data);
    if (!r.ok) return this.elevenSay(r.error, "bad");
    this.elevenShow(this.eSlots, [r.voice, ...this.eVoices]); this.elevenSay("Your voice is ready. Choose it in one of the four lists.", "ok");
  },
  async elevenOff() {
    await this.api.eleven_off(); this.st.config.has_eleven = false;
    await this.elevenLoad(); this.elevenSay("Key removed. The free voices speak again.", "ok");
  },

  pickTheme(t, silent) {
    this.theme = t;
    document.documentElement.dataset.theme = t; HUD.refreshTheme();
    $("themes").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.t === t));
  },

  async detect() {
    const key = $("fKey").value.trim(); if (!key) return;
    const p = await this.api.detect_provider(key);
    if (p && this.st.presets[p]) {
      $("fProvider").value = p; this.providerChanged(true);
      const b = $("detectBadge"); b.textContent = "DETECTED: " + this.st.presets[p].label.toUpperCase();
      b.classList.remove("show"); void b.offsetWidth; b.classList.add("show");
      this.scanModels(true);
    }
  },

  providerChanged(user) {
    const p = $("fProvider").value, pr = this.st.presets[p] || {};
    const local = ["ollama", "lmstudio", "custom"].includes(p);
    $("baseRow").style.display = local || $("fBase").value ? "" : "none";
    $("fBase").placeholder = pr.base || "https://your-endpoint/v1";
    if (user) {
      if (local) $("fBase").value = pr.base || "";
      else $("fBase").value = "";
      const known = Object.values(this.st.presets).map((x) => x.model);
      if (!$("fModel").value || known.includes($("fModel").value)) $("fModel").value = pr.model || "";
      $("modelList").innerHTML = "";
    }
  },

  async scanModels(quiet) {
    const btn = $("scanBtn"); btn.textContent = "...";
    const r = await this.api.fetch_models($("fProvider").value, $("fKey").value.trim(), $("fBase").value.trim());
    btn.textContent = "SCAN";
    const msg = $("setupMsg");
    if (r.ok) {
      if ($("fProvider").value === "gemini") r.models.unshift("auto");
      $("modelList").innerHTML = r.models.map((m) => `<option value="${esc(m)}">`).join("");
      msg.className = "setup-msg ok"; msg.textContent = `${r.models.length} models found — click the MODEL box to pick one.`;
    } else if (!quiet) { msg.className = "setup-msg"; msg.textContent = r.error; }
  },

  async activate(test) {
    const v = {
      nickname: $("fNick").value.trim(), user_name: $("fUser").value.trim(), provider: $("fProvider").value,
      api_key: $("fKey").value.trim(), model: $("fModel").value.trim(), base_url: $("fBase").value.trim(),
      voice: this.voice || "en-IN-PrabhatNeural", language: $("fLang").value, theme: this.theme || "cyan",
    };
    if (this.settingsMode) { v.voice_enabled = $("fVoiceOn").checked; v.auto_listen = $("fAuto").checked; }
    const msg = $("setupMsg"); msg.className = "setup-msg";
    if (!v.nickname) { msg.textContent = "Give your assistant a nickname."; return $("fNick").focus(); }
    const local = ["ollama", "lmstudio"].includes(v.provider);
    if (!v.api_key && !local && !this.st.config.has_key) { msg.textContent = "Paste an API key."; return $("fKey").focus(); }
    if (!v.model) { msg.textContent = "Choose a model (press SCAN to list them)."; return $("fModel").focus(); }
    const c = this.st.config;
    const linkChanged = v.api_key || v.provider !== c.provider || v.model !== c.model || v.base_url !== (c.base_url || "");
    const btn = $("activateBtn"); btn.classList.add("busy"); btn.querySelector("span").textContent = "LINKING...";
    msg.className = "setup-msg ok"; msg.textContent = test && linkChanged ? "Establishing neural uplink..." : "Saving...";
    const r = await this.api.save_setup(v, !!(test && linkChanged));
    btn.classList.remove("busy"); btn.querySelector("span").textContent = this.settingsMode ? "SAVE" : "ACTIVATE";
    if (!r.ok) {
      msg.className = "setup-msg"; msg.textContent = "UPLINK FAILED: " + r.error;
      $("saveAnyway").style.display = ""; return;
    }
    const first = !this.st.configured;
    this.applyState(r.state);
    $("setup").classList.remove("show");
    if (first) { this.toast("ONLINE", `${v.nickname.toUpperCase()} is now linked to ${r.state.presets[v.provider]?.label}.`); setTimeout(() => this.api.greet(), 500); }
    else this.toast("SETTINGS", "Configuration saved.");
  },

  toggleKey() { const k = $("fKey"); k.type = k.type === "password" ? "text" : "password"; },
};
window.NX = NX;

function getApi() {
  if (new URLSearchParams(location.search).has("mock")) return Promise.resolve(MOCK);
  if (window.pywebview?.api) return Promise.resolve(window.pywebview.api);
  return new Promise((res) => {
    window.addEventListener("pywebviewready", () => res(window.pywebview.api), { once: true });
    setTimeout(() => res(window.pywebview?.api || MOCK), 6000);   // opened outside the app
  });
}

window.addEventListener("DOMContentLoaded", () => NX.init());
