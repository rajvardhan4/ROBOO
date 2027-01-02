/* ═══════════════════════════════════════════════════════════════
   ROBOO — app logic: boot, bridge to Python, chat, voice, setup
   ═══════════════════════════════════════════════════════════════ */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const FEMALE = ["en-IN-NeerjaNeural", "hi-IN-SwaraNeural", "en-US-JennyNeural", "en-GB-SoniaNeural", "en-US-AvaNeural"];
const EAR = { min: .012, blocks: 4 };                  // how loud, and for how many 50 ms, the user must be
const LOOKS = { light: "Light", dark: "Dark" };

// Mock backend so the page can be previewed in a normal browser (?mock=1).
const MOCK = {
  _cfg: { nickname: "", user_name: "", provider: "", model: "", base_url: "", voice: "en-IN-PrabhatNeural", language: "en-IN", theme: "light", voice_enabled: true, auto_listen: false },
  async ui_ready() { return this.get_state(); },
  async get_state() {
    return { configured: !!this._cfg.nickname, config: { ...this._cfg, has_key: false },
      presets: { anthropic: { label: "Anthropic Claude", base: "https://api.anthropic.com", model: "claude-opus-5-5" }, gemini: { label: "Google Gemini", base: "", model: "auto" }, openai: { label: "OpenAI", base: "https://api.openai.com/v1", model: "gpt-4o-mini" }, ollama: { label: "Ollama (local)", base: "http://localhost:11434/v1", model: "llama3.2" }, custom: { label: "Custom (OpenAI-compatible)", base: "", model: "" } },
      voices: [["en-IN-PrabhatNeural", "Prabhat - English (India), male"]], languages: [["en-IN", "English (India)"]],
      can_teach: true, words: { flood: "Claude" }, tasks: [{ id: "x", text: "report bhejna", repeat: "daily", at: "10:00", run: false }],
      routines: [{ name: "subah wala kaam", made: "2027-01-02", steps: ["mail.google.com kholna", "Compose dabana", "Subject mein \"Report\" likhna"] }],
      habits: [{ key: "a", text: "office wali sheet kholo", n: 3, of: 3, ready: true, days: 3 }, { key: "b", text: "subah wale bhajan chalao", n: 1, of: 3, ready: false, days: 1 }],
      memory: [{ fact: "Likes lofi music while coding", at: "2026-09-30" }], mic: { ok: true, device: "Mock mic" }, tools: [],
      modes: { low: "LOW", medium: "MEDIUM", fast: "FAST", superfast: "SUPER FAST" } };
  },
  async set_mode(m) { this._cfg.mode = m; return { ok: true, message: m + " mode on." };
  },
  async detect_provider(k) { return k.startsWith("sk-ant-") ? "anthropic" : k.startsWith("AIza") ? "gemini" : k.startsWith("nvapi-") ? "nvidia" : k.startsWith("sk-") ? "openai" : ""; },
  async fetch_models() { return { ok: true, models: ["model-a", "model-b"] }; },
  async save_setup(v) { await sleep(1200); Object.assign(this._cfg, v); return { ok: true, state: await this.get_state() }; },
  async save_prefs(v) { Object.assign(this._cfg, v); return this.get_state(); },
  _ev: { slots: { hi_m: { id: "aaaaaaaa1", name: "Demo Hindi man" }, hi_f: { id: "aaaaaaaa2", name: "Demo Hindi woman" }, en_m: { id: "aaaaaaaa3", name: "Demo English man" } },
    voices: [{ id: "aaaaaaaa1", name: "Demo Hindi man" }, { id: "aaaaaaaa2", name: "Demo Hindi woman" }, { id: "aaaaaaaa3", name: "Demo English man" }] },
  async gmail_connect(a, p) { await sleep(300); return a && p ? { ok: true } : { ok: false, error: "Poora Gmail address daalo." }; }, async gmail_off() { return { ok: true }; },
  async ical_connect(l) { await sleep(300); return l ? { ok: true, events: 12 } : { ok: false, error: "Ye iCal link nahi lagta." }; }, async ical_off() { return { ok: true }; },
  async voice_begin() { await sleep(300); return { ok: true, lines: ["Raj, YouTube kholo.", "Kal subah yaad dilana.", "Aaj mausam kaisa hai?"] }; }, async voice_line() { await sleep(700); return { ok: true }; }, async voice_learn() { return { ok: true }; },
  async voice_try() { await sleep(700); return { ok: true, score: .71, limit: .42, mine: true }; }, async voice_forget() { return { ok: true }; },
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
  async barge() {}, async clear_chat() {}, async delete_memory() { return []; }, async add_memory(f) { return [{ fact: f, at: "2027-01-02" }]; }, async edit_memory(i, f) { return [{ fact: f, at: "2027-01-02" }]; },
  async add_word(h, m) { return h && m ? { ok: true, words: { [h]: m } } : { ok: false, error: "Dono shabd likho.", words: {} }; }, async delete_word() { return {}; }, async teach() {}, async delete_routine() { return []; },
  async add_task(t, r, at, run) { return { ok: true, tasks: [{ id: "a", text: t, repeat: r, at, run }] }; }, async delete_task() { return []; }, async forget_habit() { return []; }, async greet() {},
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
      case "other_voice": this.other = true; this.hint(); clearTimeout(this._othT); this._othT = setTimeout(() => { this.other = false; this.hint(); }, 2500); break;
      case "voice_id": this.voiceSay(`Getting the voice model: ${ev.percent}%`); break;
      case "speak_resume": this.goOn(); break;
      case "ear": this.openEar(); break;
      case "reminder": this.toast("Reminder", ev.message); break;
      case "notice": this.toast(ev.title, ev.message); break;
      case "look": HUD.look(ev.x * innerWidth, ev.y * innerHeight); break;    // the cursor, outside this window
      case "talk": this.open = ev.open; this.hint(); break;      // does it listen without its name just now?
      case "think": this.newSteps(ev.say); break;
      case "dock": HUD.S.paused = ev.mini; break;      // the small window is drawn by Python
      case "stop": this.stop(); break;
      case "skip": case "merge": [...$("chat").querySelectorAll(".msg.user")].pop()?.remove(); break;   // not for ROBOO / goes on in the next one
      case "hotkey_name": $("micBtn").title = `Talk (Ctrl+Space here, ${ev.name} from any app)`; break;
      case "hotkey": if (!document.querySelector(".overlay.show")) this.micPress(); break;
      case "routines": if (this.st) { this.st.routines = ev.routines; this.renderJobs(); } break;
      case "tasks": if (this.st) { this.st.tasks = ev.every; this.renderJobs(); } break;
      case "habits": if (this.st) { this.st.habits = ev.habits; this.renderHabits(); } break;
      case "words": if (this.st) { this.st.words = ev.words; this.renderWords(); } break;
      case "memory": if (this.st) { this.st.memory = ev.facts; this.renderMemory(); } break;
      case "mode": this.activeModel = null; this.showMode(ev.mode); break;
      case "model": this.activeModel = ev.model; this.showMode(ev.mode); break;
    }
  },

  setState(s) {
    HUD.S.state = s;
    const busy = ["THINKING", "PROCESSING", "RECOGNISING"].includes(s);
    document.documentElement.dataset.state = s;
    $("stopBtn").classList.toggle("on", busy || s === "SPEAKING");
    this.hint();
    clearTimeout(this._stepT);
    if (!busy) this._stepT = setTimeout(() => $("steps").classList.add("out"), 6000);
  },

  hint() {
    const s = HUD.S.state, named = s === "LISTENING" && !this.open;
    $("micBtn").classList.toggle("live", s === "LISTENING" && !named);
    $("cmd").placeholder = this.other && s === "LISTENING" ? "That was another voice, so I ignored it" : named ? `Say "${this.st?.config.nickname || "ROBOO"}, ..." first, or tap the mic`
      : s === "LISTENING" ? "Listening... speak, or type here" : s === "SPEAKING" ? "Just talk to interrupt..."
      : s === "IDLE" ? "Type or speak..." : "Working on it...";
  },

  // What ROBOO says, under the robot. Never the user's own words.
  caption(text) {
    const el = $("caption"); clearTimeout(this._capT);
    el.textContent = text; el.classList.toggle("on", !!text); el.scrollTop = el.scrollHeight;
    if (text) this._capT = setTimeout(() => this.caption(""), 9000 + text.length * 70);
  },
  newSteps(first) {
    this.caption(""); const box = $("steps"); box.classList.remove("out");
    box.innerHTML = first ? `<div class="task first"><i class="ic"></i><span class="nm"></span></div>` : "";
    if (first) box.querySelector(".nm").textContent = first;
  },
  step(ev) {
    const box = $("steps"); box.classList.remove("out"); box.querySelector(".first")?.remove();
    let el = ev.id && box.querySelector(`[data-id="${ev.id}"]`);
    if (!el) { el = document.createElement("div"); if (ev.id) el.dataset.id = ev.id; el.innerHTML = `<i class="ic"></i><span class="nm"></span>`; box.append(el); }
    el.className = `task ${ev.status === "running" || ev.status === "scheduled" ? "" : ev.status}`;
    el.querySelector(".nm").textContent = ev.say || ev.name.replace(/_/g, " ");
    while (box.children.length > 4) box.firstChild.remove();
  },

  // ── chat ────────────────────────────────────────────────────────
  // The reply grows in place while the AI is still writing it.
  streamMsg(text) {
    this.caption(text);
    if (!this.live) this.live = this.addMsg("assistant", "", "", true, true);
    this.live.textContent = text;
    $("chat").scrollTop = $("chat").scrollHeight;
  },

  addMsg(role, text, source, old, now) {
    if (role === "assistant" && !old) this.caption(text);
    if (role === "assistant" && this.live && !old) {   // the finished text of the live message
      this.live.textContent = text; this.live = null; return;
    }
    const chat = $("chat");
    const m = document.createElement("div");
    m.className = `msg ${role}`;
    const who = role === "user" ? (this.st?.config.user_name || "You") : (this.st?.config.nickname || "ROBOO");
    const time = old && !now ? "earlier" : new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    m.innerHTML = `<div class="meta">${esc(who)} · ${time}${source === "voice" ? " · voice" : ""}</div><div class="body"></div>`;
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
    this.step(ev);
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
    el.querySelector(".ms").textContent = ev.ms != null ? `${ev.ms}ms` : ev.status === "scheduled" ? "later" : "...";
    while (box.children.length > 25) box.lastChild.remove();
  },

  intel(ev) {
    const box = $("intelCards");
    clearTimeout(this._cardT); this._cardT = setTimeout(() => { box.innerHTML = ""; }, 25000);
    let html = `<div class="icard"><h4>${esc(ev.title)}</h4><button class="close" onclick="this.parentNode.remove()">&times;</button>`;
    if (ev.kind === "search") {
      html += (ev.items || []).map((x) => `<div class="res" data-url="${esc(x.url)}"><b>${esc(x.title)}</b><span>${esc(x.snippet)}</span></div>`).join("") || "<div class='empty'>No results</div>";
    } else if (ev.kind === "weather") {
      const d = ev.data;
      html += `<div class="wx"><div class="t">${esc(d.temp_c)}°</div><div class="d">${esc(d.desc)}<small>Feels ${esc(d.feels_c)}° · humidity ${esc(d.humidity)}% · wind ${esc(d.wind_kmph)} km/h</small></div></div>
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
        this.api.speech_done();
      } else {                                         // still being written, or working
        const w = this.utts.find((x) => x.next);
        if (w) this.api.speech_gap(w.id, w.next);
      }
      return;
    }
    const part = u.parts[u.next];
    this.utt = u; u.busy = true;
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

  // ── voice in ────────────────────────────────────────────────────
  async micPress() {
    this.ensureAudio();
    if (HUD.S.state === "SPEAKING") { this.stopSpeech(); this.api.speech_done(); }
    const r = await this.api.mic_press();
    if (!r.ok) this.toast("Microphone", r.error || "Not available");
  },
  micStatus(ok, device) {
    $("micBtn").classList.toggle("off", !ok);
    if (!ok) this.toast("Microphone", "No working microphone found - typing still works.");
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
    this.stopSpeech(); this.caption("");
    this.api.stop(); this.api.speech_done();
  },

  // ── memory / toasts ───────────────────────────────────
  openHistory() { $("history").classList.toggle("show"); $("chat").scrollTop = $("chat").scrollHeight; },
  closeHistory() { $("history").classList.remove("show"); },
  openMemory() { this.renderMemory(); $("memory").classList.add("show"); },
  closeMemory() { $("memory").classList.remove("show"); },
  renderMemory() {
    const list = this.st?.memory || [];
    $("memList").innerHTML = list.length ? list.map((m, i) => `<div class="m" style="animation-delay:${i * 30}ms"><p>${esc(m.fact)}</p><small>${esc(m.at)}</small><button onclick="NX.delMem(${i})">✕</button></div>`).join("")
      : `<div class="empty">Nothing yet. Say "yaad rakhna ..." or write it above.</div>`;
    $("memList").querySelectorAll("p").forEach((p, i) => p.onclick = () => {
      const t = document.createElement("textarea"); t.value = list[i].fact; t.maxLength = 400; p.replaceWith(t); t.focus();
      t.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); t.blur(); } if (e.key === "Escape") { t.value = list[i].fact; t.blur(); } };
      t.onblur = async () => { if (t.value.trim() && t.value !== list[i].fact) this.st.memory = await this.api.edit_memory(i, t.value); this.renderMemory(); };
    });
  },
  async addMem() {
    const f = $("mFact").value.trim(); if (!f) return $("mFact").focus();
    this.st.memory = await this.api.add_memory(f, $("mAlways").checked); $("mFact").value = ""; $("mAlways").checked = false; this.renderMemory();
  },
  row: (title, small, del) => `<div class="m"><p>${esc(title)}</p><small>${esc(small)}</small><button type="button" title="Delete" data-del="${esc(del)}">✕</button></div>`,
  dels(box, f) { $(box).querySelectorAll("[data-del]").forEach((b) => b.onclick = () => f(b.dataset.del)); },
  renderWords() {
    $("wordList").innerHTML = Object.entries(this.st.words || {}).map(([h, m]) => this.row(`${h} → ${m}`, "", h)).join("");
    this.dels("wordList", async (h) => { this.st.words = await this.api.delete_word(h); this.renderWords(); });
  },
  async addWord() {
    const r = await this.api.add_word($("wHeard").value, $("wMeant").value);
    $("wMsg").className = "hint " + (r.ok ? "ok" : "bad"); $("wMsg").textContent = r.ok ? "Saved." : r.error;
    if (r.ok) { $("wHeard").value = $("wMeant").value = ""; this.st.words = r.words; this.renderWords(); }
  },
  renderJobs() {
    $("jTeach").disabled = !this.st.can_teach; if (!this.st.can_teach) $("jHint").textContent = "Teaching works only on Windows for now.";
    $("jobList").innerHTML = (this.st.routines || []).map((r) => this.row(r.name, r.steps.map((s, i) => `${i + 1}. ${s}`).join("   "), r.name)).join("");
    this.dels("jobList", async (n) => { this.st.routines = await this.api.delete_routine(n); this.renderJobs(); });
    const rep = { once: "once", daily: "every day", "mon,tue,wed,thu,fri": "Mon to Fri" };
    $("taskList").innerHTML = (this.st.tasks || []).map((t) => this.row(t.text, [rep[t.repeat] || t.repeat, t.at, t.run ? "done by your assistant" : ""].filter(Boolean).join(" · "), t.id)).join("");
    this.dels("taskList", async (i) => { this.st.tasks = await this.api.delete_task(i); this.renderJobs(); });
    this.renderHabits();
  },
  renderHabits() {
    const list = this.st.habits || [];
    $("habitList").innerHTML = list.map((h) => this.row(h.text, h.ready ? "instant" : `learning ${h.n} of ${h.of}`, h.key)).join("") || `<div class="empty">Nothing yet. It learns while you use it.</div>`;
    $("habitAll").style.display = list.length ? "" : "none";
    this.dels("habitList", async (k) => { this.st.habits = await this.api.forget_habit(k); this.renderHabits(); });
  },
  async forgetHabits() { this.st.habits = await this.api.forget_habit("*"); this.renderHabits(); },
  async teachJob() { $("setup").classList.remove("show"); this.pickTheme(this.st.config.theme); await this.api.teach($("jName").value.trim()); $("jName").value = ""; },
  async addTask() {
    const t = $("tText").value.trim(), at = $("tAt").value, run = $("tRun").checked, msg = $("tMsg"); msg.className = "hint bad";
    if (!t) { msg.textContent = "Write the task."; return; }
    if (run && !at) { msg.textContent = "Choose the time at which it should do this."; return; }
    const r = await this.api.add_task(t, $("tRepeat").value, at, run);
    if (!r.ok) { msg.textContent = r.error; return; }
    msg.className = "hint ok"; msg.textContent = "Added."; $("tText").value = $("tAt").value = ""; $("tRun").checked = false; this.st.tasks = r.tasks; this.renderJobs();
  },
  async delMem(i) { this.st.memory = await this.api.delete_memory(i); this.renderMemory(); },
  toast(title, msg) {
    const t = document.createElement("div"); t.className = "toast";
    t.innerHTML = `<b>${esc(title)}</b>${esc(msg)}`; $("toasts").appendChild(t);
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 600); }, 6000);
  },
  clearChat() { $("chat").innerHTML = ""; $("tasks").innerHTML = `<div class="empty">Nothing done yet</div>`; $("intelCards").innerHTML = ""; this.newSteps(""); this.api.clear_chat(); },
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
      if (r?.message) this.toast("Mode", r.message);
    });
    this.showMode(this.st?.config.mode || "fast");
  },
  showMode(m) {
    if (!m) return;
    if (this.st) this.st.config.mode = m;
    $("modes").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.m === m));
    const c = this.st?.config || {}, p = this.st?.presets?.[c.provider];
    if (this.st?.configured) $("link").title = `${p?.label || c.provider || ""} · ${this.activeModel || c.model}`;
  },

  // ── status / chrome ─────────────────────────────────────────────
  applyState(st) {
    this.st = st;
    const c = st.config;
    this.pickTheme(c.theme);
    const nick = c.nickname || "ROBOO";
    HUD.S.nick = nick; document.title = nick.toUpperCase(); $("brandName").textContent = nick;
    $("link").classList.toggle("on", st.configured);
    $("micBtn").classList.toggle("off", !st.mic?.ok);
    this.renderModes();
    this.tick();
  },

  async init() {
    HUD.start();
    this.api = await getApi();
    const st = await this.api.ui_ready();
    this.applyState(st);
    this.fillSetup();
    (st.chat || []).slice(-20).forEach((m) => this.addMsg(m.role, m.text, "", true));
    $("app").classList.add("on");
    this.bindKeys();
    setInterval(() => HUD.S.paused || this.tick(), 1000);
    HUD.S.paused = !!st.mini;
    this.open = !!st.talking; this.hint();
    if (st.again) return;                              // the page was reloaded: no second greeting
    if (!st.configured) this.openSetup(false);
    else setTimeout(() => this.api.greet(), 700);
  },

  bindKeys() {
    $("cmd").addEventListener("keydown", (e) => { if (e.key === "Enter") this.send(); });
    $("sendBtn").onclick = () => this.send();
    $("micBtn").onclick = () => this.micPress();
    $("stopBtn").onclick = () => this.stop();
    $("robot").onclick = () => this.micPress();     // the robot itself is a talk button
    window.addEventListener("keydown", (e) => {
      if (e.ctrlKey && e.code === "Space") { e.preventDefault(); this.micPress(); }
      if (e.key === "Escape") {
        if ($("memory").classList.contains("show")) return this.closeMemory();
        if ($("history").classList.contains("show")) return this.closeHistory();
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
    $("themes").innerHTML = Object.entries(LOOKS).map(([k, v]) => `<button type="button" data-t="${k}">${v}</button>`).join("");
    $("themes").querySelectorAll("button").forEach((b) => b.onclick = () => this.pickTheme(b.dataset.t));
    $("secs").innerHTML = Object.entries(this.SECS).map(([k, v]) => `<button type="button" data-k="${k}">${v}</button>`).join("");
    $("secs").querySelectorAll("button").forEach((b) => b.onclick = () => this.section(b.dataset.k));
    $("fDock").innerHTML = ["top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right"]
      .map((s) => `<option value="${s}">${s[0].toUpperCase() + s.slice(1).replace("-", " ")}</option>`).join("") + `<option value="">Where I dragged it</option>`;
    $("fMode").innerHTML = Object.entries(st.modes || {}).map(([k, v]) => `<button type="button" data-m="${k}">${esc(v)}</button>`).join("");
    $("fMode").querySelectorAll("button").forEach((b) => b.onclick = () => this.pickMode(b.dataset.m));
    $("fNick").oninput = () => { $("nickPreview").textContent = $("fNick").value || "Your AI"; };
    $("fKey").oninput = () => { clearTimeout(this._kt); this._kt = setTimeout(() => this.detect(), 350); };
    $("fProvider").onchange = () => this.providerChanged(true);
    if (!this._bound) {
      this._bound = true;
      $("setup").addEventListener("keydown", (e) => { if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
        const own = { wHeard: "addWord", wMeant: "addWord", jName: "teachJob", tText: "addTask", tAt: "addTask" }[e.target.id];
        own ? this[own]() : this.activate(true); });
    }
  },

  loadForm() {
    const c = this.st.config;
    $("fNick").value = c.nickname || ""; $("fNick").oninput();
    $("fUser").value = c.user_name || "";
    $("fCall").value = c.call_me || ""; $("fText").checked = !!c.pill_text; $("fClicks").checked = c.show_clicks !== false; $("fLearn").checked = c.learn !== false; this.pickMode(c.mode);
    $("fDock").value = c.dock || ""; if ($("fDock").selectedIndex < 0) $("fDock").value = "";
    $("fKey").value = ""; $("fKey").placeholder = c.has_key ? `Saved key ${c.key_hint} — leave blank to keep` : "Paste any AI API key - Claude, Gemini, OpenAI, Groq, OpenRouter...";
    $("fProvider").value = c.provider || "anthropic";
    $("fModel").value = c.provider === "gemini" && c.model === "gemini-flash-latest" ? "auto" : c.model || ""; $("fBase").value = c.base_url || "";
    this.pickVoice(FEMALE.includes(c.voice) ? "en-IN-NeerjaNeural" : "en-IN-PrabhatNeural");
    $("fLang").value = c.language;
    $("fVoiceOn").checked = !!c.voice_enabled; $("fAuto").checked = !!c.auto_listen;
    this.pickTheme(c.theme);
    this.providerChanged(false);
    if (!$("fModel").value) $("fModel").value = this.st.presets[$("fProvider").value]?.model || "";
    $("setupMsg").textContent = ""; $("setupMsg").className = "setup-msg";
    $("saveAnyway").style.display = "none"; $("detectBadge").classList.remove("show");
  },

  SECS: { you: "You and me", ai: "AI", voice: "Voice", listen: "Listening", jobs: "Jobs and tasks", look: "Look and speed", small: "Small window", mail: "Mail and calendar" },
  section(k) {
    $("setup").querySelectorAll("[data-sec]").forEach((f) => f.classList.toggle("other", !!k && f.dataset.sec !== k));
    $("secs").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.k === k));
    $("secTitle").textContent = this.SECS[k] || "";
    $("setup").querySelector(".form").scrollTop = 0;
  },

  /* time, date and a greeting that fits the hour: the same hours as Assistant.welcome() in main.py */
  tick() {
    const d = new Date(), h = d.getHours(), c = (this.st && this.st.config) || {};
    const name = (c.user_name || "").trim(), call = (c.call_me || "").trim();
    const who = [name && name[0].toUpperCase() + name.slice(1), call.toLowerCase() !== name.toLowerCase() && call].filter(Boolean).join(" ");
    $("clockTime").textContent = `${h % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
    $("clockDate").textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    $("clockHello").textContent = `Good ${h >= 4 && h < 12 ? "morning" : h >= 12 && h < 17 ? "afternoon" : "evening"}${who ? ", " + who : ""}`;
  },

  openSetup(settings) {
    this.settingsMode = settings;
    this.section(settings ? "you" : null);
    $("setup").classList.toggle("settings", settings);
    $("setupKicker").textContent = settings ? "Settings" : "Welcome";
    $("activateBtn").querySelector("span").textContent = settings ? "Save" : "Start";
    this.loadForm();
    if (settings) { this.renderJobs(); this.renderWords(); this.elevenLoad(); this.voiceShow(); this.linksShow(); }
    $("setup").classList.add("show");
    setTimeout(() => $(settings ? "fNick" : "fNick").focus(), 300);
  },
  openSettings() { this.openSetup(true); },
  closeSettings() { this.pickTheme(this.st.config.theme); $("setup").classList.remove("show"); },

  pickMode(m) {
    this.mode = m;
    $("fMode").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.m === m));
  },

  pickVoice(v) {
    this.voice = v;
    $("fVoice").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.v === v));
  },

  // ── ElevenLabs: four voices, each can be swapped ─────────────────
  SLOTS: { hi_m: "Hindi \u2642\uFE0E", hi_f: "Hindi \u2640\uFE0E", en_m: "English \u2642\uFE0E", en_f: "English \u2640\uFE0E" },
  // ── Gmail and calendar ──────────────────────────────────────────
  linkSay(id, text, kind) { const m = $(id); m.textContent = text; m.className = "hint " + (kind || ""); },
  linksShow() {
    const c = this.st.config;
    $("gmail").classList.toggle("on", !!c.has_gmail); $("ical").classList.toggle("on", !!c.has_ical);
    $("gAddr").value = $("gPass").value = $("cLink").value = "";
    $("gAddr").placeholder = c.has_gmail ? "Connected" : "Your Gmail address";
    $("cLink").placeholder = c.has_ical ? "Connected" : "Secret address in iCal format";
    this.linkSay("gMsg", c.has_gmail ? "On. ROBOO reads every mail out to you and sends it only after your \u201chaan\u201d." :
      "1. Turn on 2-Step Verification for your Google account. 2. Open myaccount.google.com/apppasswords and create one named ROBOO. 3. Paste its 16 letters here, never your normal password.");
    this.linkSay("cMsg", c.has_ical ? "On. ROBOO can read your meetings, not change them." :
      "Google Calendar on a computer \u2192 Settings \u2192 your calendar \u2192 Integrate calendar \u2192 copy \u201cSecret address in iCal format\u201d. Who has this link can read your calendar: give it to nobody else.");
  },
  async linkDo(btn, msg, flag, on, job) {
    const b = $(btn); b.disabled = true; this.linkSay(msg, "One moment...");
    const r = await job(); b.disabled = false;
    if (!r.ok) return this.linkSay(msg, r.error, "bad");
    this.st.config[flag] = on; this.linksShow(); this.linkSay(msg, on ? "Connected." : "Removed.", "ok");
  },
  gmailConnect() { return this.linkDo("gOn", "gMsg", "has_gmail", true, () => this.api.gmail_connect($("gAddr").value.trim(), $("gPass").value)); },
  gmailOff() { return this.linkDo("gOn", "gMsg", "has_gmail", false, () => this.api.gmail_off()); },
  icalConnect() { return this.linkDo("cOn", "cMsg", "has_ical", true, () => this.api.ical_connect($("cLink").value.trim())); },
  icalOff() { return this.linkDo("cOn", "cMsg", "has_ical", false, () => this.api.ical_off()); },

  // ── voice ID ────────────────────────────────────────────────────
  voiceSay(text, kind) { const m = $("vMsg"); m.textContent = text; m.className = "hint " + (kind || ""); },
  voiceShow() {
    const on = !!this.st.config.voice_id;
    $("vid").classList.toggle("on", on); $("vLine").classList.remove("on");
    $("vLearn").textContent = on ? "Dobara seekho" : "Meri awaaz seekho";
    this.voiceSay(on ? "On: other voices are ignored, unless you tap the mic. Very short words cannot allow deleting or sending."
      : "Off. Read three lines aloud; the first time a 27 MB model is downloaded. Your voiceprint stays on this computer.");
  },
  voiceBusy(on) { ["vLearn", "vTry", "vForget"].forEach((b) => { $(b).disabled = on; }); },
  async voiceLearn() {
    this.voiceBusy(true); this.stop(); this.voiceSay("One moment...");
    let r = await this.api.voice_begin();
    for (let i = 0; r.ok && i < 3; i++) {
      const lines = this.vLines = r.lines || this.vLines;
      $("vLine").textContent = lines[i]; $("vLine").classList.add("on");
      for (let n = 0; n < 3; n++) {                    // a line that was too short or not heard is read again
        this.voiceSay((r.ok ? "" : r.error + " ") + `Read line ${i + 1} of 3 aloud now.`, r.ok ? "" : "bad");
        r = await this.api.voice_line(); if (r.ok) break;
      }
    }
    if (r.ok) r = await this.api.voice_learn();
    $("vLine").classList.remove("on"); this.voiceBusy(false);
    if (!r.ok) return this.voiceSay(r.error, "bad");
    this.st.config.voice_id = true; this.voiceShow();
    this.voiceSay("Seekh li. Now press Check and speak, then let somebody else speak.", "ok");
  },
  async voiceTry() {
    this.voiceBusy(true); this.stop(); this.voiceSay("Say any sentence now.");
    const r = await this.api.voice_try(); this.voiceBusy(false);
    if (!r.ok) return this.voiceSay(r.error, "bad");
    this.voiceSay(`${r.mine ? "Your voice" : "Another voice"}: likeness ${r.score}, needed ${r.limit}.`, r.mine ? "ok" : "bad");
  },
  async voiceForget() {
    const r = await this.api.voice_forget(); if (!r.ok) return this.voiceSay(r.error, "bad");
    this.st.config.voice_id = false; this.voiceShow(); this.voiceSay("Bhool gaya. The voiceprint and the model are deleted.", "ok");
  },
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
    b.textContent = "Connect"; b.disabled = false;
    if (!r.ok) return this.elevenSay(r.error, "bad");
    this.st.config.has_eleven = true; $("eKey").value = ""; $("eKey").placeholder = "Saved key \u2014 leave blank to keep";
    this.elevenShow(r.slots, r.voices);
    const n = Object.keys(r.slots).length;
    this.elevenSay(n === 4 ? "Connected. Male or Female above decides who speaks; Hindi or English goes by itself." : `Connected. ${n} of 4 voices found; choose the others below.`, "ok");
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

  pickTheme(t) {
    this.theme = t = LOOKS[t] ? t : "light";
    document.documentElement.dataset.theme = t;
    $("themes").querySelectorAll("button").forEach((b) => b.classList.toggle("sel", b.dataset.t === t));
  },

  async detect() {
    const key = $("fKey").value.trim(); if (!key) return;
    const p = await this.api.detect_provider(key);
    if (p && this.st.presets[p]) {
      $("fProvider").value = p; this.providerChanged(true);
      const b = $("detectBadge"); b.textContent = "Detected: " + this.st.presets[p].label;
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
    btn.textContent = "Scan";
    const msg = $("setupMsg");
    if (r.ok) {
      if (["gemini", "nvidia"].includes($("fProvider").value)) r.models.unshift("auto");
      $("modelList").innerHTML = r.models.map((m) => `<option value="${esc(m)}">`).join("");
      msg.className = "setup-msg ok"; msg.textContent = `${r.models.length} models found — click the Model box to pick one.`;
    } else if (!quiet) { msg.className = "setup-msg"; msg.textContent = r.error; }
  },

  async activate(test) {
    const v = {
      nickname: $("fNick").value.trim(), user_name: $("fUser").value.trim(), provider: $("fProvider").value,
      api_key: $("fKey").value.trim(), model: $("fModel").value.trim(), base_url: $("fBase").value.trim(),
      voice: this.voice || "en-IN-PrabhatNeural", language: $("fLang").value, theme: this.theme || "light",
    };
    if (this.settingsMode) { v.voice_enabled = $("fVoiceOn").checked; v.auto_listen = $("fAuto").checked;
      v.call_me = $("fCall").value.trim(); v.pill_text = $("fText").checked; v.show_clicks = $("fClicks").checked; v.learn = $("fLearn").checked; if (this.mode) v.mode = this.mode; if ($("fDock").value) v.dock = $("fDock").value; }
    const msg = $("setupMsg"); msg.className = "setup-msg";
    const need = (k) => this.settingsMode && this.section(k);       // show the page with the empty field
    if (!v.nickname) { need("you"); msg.textContent = "Give your assistant a nickname."; return $("fNick").focus(); }
    const local = ["ollama", "lmstudio"].includes(v.provider);
    if (!v.api_key && !local && !this.st.config.has_key) { need("ai"); msg.textContent = "Paste an API key."; return $("fKey").focus(); }
    if (!v.model) { need("ai"); msg.textContent = "Choose a model (press Scan to list them)."; return $("fModel").focus(); }
    const c = this.st.config;
    const linkChanged = v.api_key || v.provider !== c.provider || v.model !== c.model || v.base_url !== (c.base_url || "");
    const btn = $("activateBtn"); btn.classList.add("busy"); btn.querySelector("span").textContent = "Connecting...";
    msg.className = "setup-msg ok"; msg.textContent = test && linkChanged ? "Connecting to the AI..." : "Saving...";
    const r = await this.api.save_setup(v, !!(test && linkChanged));
    btn.classList.remove("busy"); btn.querySelector("span").textContent = this.settingsMode ? "Save" : "Start";
    if (!r.ok) {
      msg.className = "setup-msg"; msg.textContent = "Could not connect: " + r.error;
      $("saveAnyway").style.display = ""; return;
    }
    const first = !this.st.configured;
    this.applyState(r.state);
    $("setup").classList.remove("show");
    if (first) { this.toast("Ready", `${v.nickname} is now linked to ${r.state.presets[v.provider]?.label}.`); setTimeout(() => this.api.greet(), 500); }
    else this.toast("Settings", "Saved.");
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
