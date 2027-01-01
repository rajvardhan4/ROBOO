"""
Voice in and out, independent of which AI is answering.

Listening: sounddevice mic stream -> energy-based voice activity detection ->
Google's free speech recogniser. The sound is sent WHILE you speak, so the text is
there almost as soon as you stop. No key needed.
Speaking:  Microsoft Edge neural voices (edge-tts) over one connection that stays
open -> MP3 bytes, which the UI plays through Web Audio so the robot can react to the
waveform. Only when that service cannot be reached does the PC's own voice speak.
"""
from __future__ import annotations

import asyncio
import base64
import http.client
import json
import queue
import re
import sys
import threading
from concurrent.futures import Future
import time
import urllib.parse
from typing import Callable

import numpy as np

from core import eleven, hindi

VOICES = [
    ("en-IN-PrabhatNeural", "Prabhat - English (India), male"),
    ("en-IN-NeerjaNeural", "Neerja - English (India), female"),
    ("hi-IN-MadhurNeural", "Madhur - Hindi, male"),
    ("hi-IN-SwaraNeural", "Swara - Hindi, female"),
    ("en-US-GuyNeural", "Guy - English (US), male"),
    ("en-US-JennyNeural", "Jenny - English (US), female"),
    ("en-GB-RyanNeural", "Ryan - English (UK), male"),
    ("en-GB-SoniaNeural", "Sonia - English (UK), female"),
    ("en-US-AndrewNeural", "Andrew - English (US), male"),
    ("en-US-AvaNeural", "Ava - English (US), female"),
]

LANGUAGES = [("en-IN", "English (India)"), ("hi-IN", "Hindi"), ("en-US", "English (US)"),
             ("en-GB", "English (UK)"), ("ur-PK", "Urdu"), ("bn-IN", "Bengali"),
             ("ta-IN", "Tamil"), ("te-IN", "Telugu"), ("mr-IN", "Marathi")]

RATE = 16000
BLOCK = 800    # 50 ms


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " code block ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>|\[\]]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str, max_parts: int = 4) -> list[str]:
    """Split a reply into speakable sentences; tiny fragments join the next one."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?।])\s+", text.strip()) if p.strip()]
    out: list[str] = []
    for p in parts:
        if out and len(out[-1]) < 30:
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    if len(out) > max_parts:
        out = out[:max_parts - 1] + [" ".join(out[max_parts - 1:])]
    return out


HINDI = re.compile(r"[\u0900-\u097F]")
_FEMALE = ("en-IN-NeerjaNeural", "en-US-JennyNeural", "en-GB-SoniaNeural", "en-US-AvaNeural")
# Said all the time: voiced once in advance, so they play without any wait.
COMMON = ("Haan.", "Theek hai.", "Yaad rakh liya.", "Ek second.", "Theek hai, rok diya.")


_SISTER = {"en-IN-PrabhatNeural": "hi-IN-MadhurNeural", "hi-IN-MadhurNeural": "en-IN-PrabhatNeural",
           "en-IN-NeerjaExpressiveNeural": "hi-IN-SwaraNeural", "hi-IN-SwaraNeural": "en-IN-NeerjaExpressiveNeural"}


class _Line:
    """One connection to the voice service that stays open. Opening one takes a second
    or more; on an open one a sentence takes a fraction of that."""

    def __init__(self):
        self.session = self.ws = None
        self.lock = asyncio.Lock()

    async def _open(self) -> None:
        import aiohttp
        from edge_tts import communicate as c, constants as k
        from edge_tts.drm import DRM
        await self._close()
        self.session = aiohttp.ClientSession(trust_env=True)
        self.ws = await self.session.ws_connect(
            f"{k.WSS_URL}&ConnectionId={c.connect_id()}&Sec-MS-GEC={DRM.generate_sec_ms_gec()}"
            f"&Sec-MS-GEC-Version={k.SEC_MS_GEC_VERSION}",
            compress=15, headers=DRM.headers_with_muid(k.WSS_HEADERS), ssl=c.SSL_CTX)
        await self.ws.send_str(
            f"X-Timestamp:{c.date_to_string()}\r\nContent-Type:application/json; charset=utf-8\r\n"
            'Path:speech.config\r\n\r\n{"context":{"synthesis":{"audio":{"metadataoptions":{'
            '"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"},'
            '"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n')

    async def _close(self, old: tuple = ()) -> None:
        if not old:
            old, self.ws, self.session = (self.ws, self.session), None, None
        for x in old:
            if x is not None:
                try:
                    await asyncio.wait_for(x.close(), 1)
                except Exception:
                    pass

    async def _once(self, text: str, name: str) -> bytes:
        import aiohttp
        import edge_tts
        from edge_tts import communicate as c
        if self.ws is None or self.ws.closed:
            await self._open()
        cfg = edge_tts.Communicate("x", name, rate="+8%").tts_config
        request = c.connect_id()
        await self.ws.send_str(c.ssml_headers_plus_data(
            request, c.date_to_string(), c.mkssml(cfg, c.escape(c.remove_incompatible_characters(text)))))
        out = bytearray()
        async for m in self.ws:
            if m.type == aiohttp.WSMsgType.BINARY:
                n = int.from_bytes(m.data[:2], "big") + 2       # header length, header, sound
                # Only the answer to this request: sound of a sentence given up earlier may still arrive.
                if b"Path:audio" in m.data[:n] and request.encode() in m.data[:n]:
                    out += m.data[n:]
            elif m.type == aiohttp.WSMsgType.TEXT and "Path:turn.end" in m.data and request in m.data:
                break
        if not out:
            raise ConnectionError("no sound came back")
        return bytes(out)

    async def say(self, text: str, name: str) -> bytes:
        async with self.lock:
            try:
                return await self._once(text, name)
            except BaseException:                # also when the other line was quicker
                old, self.ws, self.session = (self.ws, self.session), None, None
                asyncio.ensure_future(self._close(old))    # nobody else may read what is left in it
                asyncio.ensure_future(self._again())
                raise

    async def _again(self) -> None:
        """A line that hung is replaced at once, so it is ready for the next sentence."""
        async with self.lock:
            try:
                if self.ws is None or self.ws.closed:
                    await asyncio.wait_for(self._open(), 5)
            except Exception:
                await self._close()


class _Speaker:
    HEDGE = 0.9          # seconds without an answer after which the other line is asked too

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.lines: list[_Line] = []
        self.used = 0.0
        self.cache: dict[tuple[str, str], bytes] = {}
        self.coming: dict = {}                   # being made right now: asked for twice, made once
        self.guard = threading.Lock()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="speaker").start()

    async def _say(self, text: str, name: str, limit: float) -> bytes:
        self.lines = self.lines or [_Line(), _Line()]
        end, jobs, error = time.time() + limit, set(), None
        order = sorted(self.lines, key=lambda l: (l.lock.locked(), l.ws is None or l.ws.closed))
        try:
            for n in range(4):
                # Now and then the service hangs on one voice: rather a sister voice than a robot.
                voice = name if n < 2 else _SISTER.get(name, name)
                jobs.add(asyncio.ensure_future(order[n % 2].say(text, voice)))
                wait_until = min(end, time.time() + self.HEDGE) if n < 3 else end
                while jobs and time.time() < wait_until:
                    done, jobs = await asyncio.wait(jobs, timeout=wait_until - time.time(),
                                                    return_when=asyncio.FIRST_COMPLETED)
                    for d in done:
                        if not d.exception():
                            self.used = time.time()
                            return d.result()
                        error = d.exception()
                if time.time() >= end:
                    break
            raise error or TimeoutError("the voice service does not answer")
        finally:
            for x in jobs:
                x.cancel()

    def say(self, text: str, name: str, limit: float = 6.0) -> bytes:
        return self.start(text, name, limit).result(limit + 5)

    def start(self, text: str, name: str, limit: float = 6.0) -> Future:
        """Begin to make the sound, or find it made already."""
        key = (name, text)
        with self.guard:
            if key in self.cache or key in self.coming:
                if key not in self.cache:
                    return self.coming[key]
                f = Future()
                f.set_result(self.cache[key])
                return f
            f = self.coming[key] = asyncio.run_coroutine_threadsafe(self._say(text, name, limit), self.loop)

        def ready(f):
            with self.guard:
                self.coming.pop(key, None)
                if not f.cancelled() and not f.exception() and len(text) <= 120:
                    if len(self.cache) > 300:
                        self.cache.clear()
                    self.cache[key] = f.result()
        f.add_done_callback(ready)
        return f


_speaker: _Speaker | None = None
_speaker_lock = threading.Lock()


def _get_speaker() -> _Speaker:
    global _speaker
    with _speaker_lock:
        _speaker = _speaker or _Speaker()
    return _speaker


def _neural(text: str, voice: str, hinglish: bool = False) -> str:
    """The voice that says this text best, in the chosen gender: Hindi and Hinglish sound
    right only in a Hindi voice, which reads Roman letters just as well."""
    female = voice in _FEMALE or "Swara" in voice
    # An English voice returns no sound at all for Devanagari.
    if (hinglish or HINDI.search(text)) and not voice.startswith("hi-"):
        return "hi-IN-SwaraNeural" if female else "hi-IN-MadhurNeural"
    return {"en-IN-NeerjaNeural": "en-IN-NeerjaExpressiveNeural"}.get(voice, voice)


def is_female(voice: str) -> bool:
    return voice in _FEMALE or "Swara" in voice


def synthesize(text: str, voice: str, hinglish: bool = False) -> str | None:
    """Base64 MP3 of `text` in a human-sounding voice. None when the service cannot be
    reached: then the page uses the PC's own voice."""
    text = clean_for_speech(text)
    if not text:
        return None
    if hinglish:
        text = hindi.readable(text)
    own = eleven.say(text, hinglish or bool(HINDI.search(text)), is_female(voice)) if eleven.ready() else None
    if own:
        return base64.b64encode(own).decode()
    try:
        return base64.b64encode(_get_speaker().say(text, _neural(text, voice, hinglish))).decode()
    except Exception as e:
        print(f"[TTS] {type(e).__name__} {str(e)[:80]}", flush=True)
        return None


def prepare(text: str, voice: str, hinglish: bool = False) -> None:
    """This will probably be said in a moment: begin with its sound now. Only with the free voices."""
    if text and not eleven.ready():
        text = clean_for_speech(text)
        text = hindi.readable(text) if hinglish else text
        _get_speaker().start(text, _neural(text, voice, hinglish))


def warm_voice(voice: str, common: bool = False, hinglish: bool = False) -> None:
    """Have the connection ready before the first word is needed. Returns at once."""
    if eleven.ready():
        return                                   # nothing to open, and every word costs the user
    sp = _get_speaker()
    if not common and time.time() - sp.used < 8:
        return
    sp.used = time.time()

    def job():
        try:
            for t in COMMON if common else ("Hmm.",):
                name = _neural(t, voice, hinglish)
                if not common:
                    sp.cache.pop((name, t), None)
                sp.say(t, name)
        except Exception:
            pass                                 # the real sentence will report it
    threading.Thread(target=job, daemon=True).start()


# ═══ listening ═══
class _Hearing:
    """One sentence on its way to the recogniser, piece by piece as it is spoken. Hinglish is two languages:
    the recogniser for English gets the names right ("Poki"), the one for Hindi the rest, so both listen
    and the AI sees what else it may have been."""
    TWIN = {"en-IN": "hi-IN", "hi-IN": "en-IN"}

    def __init__(self, language: str, sofar: list[bytes], alone: bool = False):
        self.twin = None if alone or language not in self.TWIN else _Hearing(self.TWIN[language], sofar, True)
        self.language, self.q = language, queue.Queue()
        self.audio = b""                         # filled in at the end, for a second try
        self.texts: list[str] | None = None      # best first; None = no answer yet
        self.failed = False
        for b in sofar:
            self.q.put(b)
        threading.Thread(target=self._run, daemon=True, name="hearing").start()

    def put(self, sound: bytes | None) -> None:
        self.q.put(sound)
        if self.twin:
            self.twin.q.put(sound)

    def finish(self) -> None:
        self.put(None)

    @property
    def late(self) -> bool:
        """The other language has not answered yet."""
        return bool(self.twin) and self.twin.texts is None and not self.twin.failed

    def _run(self) -> None:
        conn = None
        try:
            from speech_recognition.recognizers import google
            q = urllib.parse.urlencode({"client": "chromium", "lang": self.language, "pFilter": 0,
                                        "key": google.create_request_builder(endpoint="").key})
            conn = http.client.HTTPSConnection("www.google.com", timeout=8)
            conn.putrequest("POST", "/speech-api/v2/recognize?" + q)
            conn.putheader("Content-Type", f"audio/l16; rate={RATE}")
            conn.putheader("Transfer-Encoding", "chunked")
            conn.endheaders()
            while (b := self.q.get(timeout=30)) is not None:
                conn.send(b"%x\r\n" % len(b) + b + b"\r\n")
            conn.send(b"0\r\n\r\n")
            r = conn.getresponse()
            body = r.read().decode("utf-8")
            if r.status != 200:
                raise ConnectionError(f"HTTP {r.status}")
            self.texts = [a["transcript"].strip() for line in body.splitlines() if line.strip()
                          for res in json.loads(line)["result"][:1]
                          for a in res["alternative"] if a.get("transcript", "").strip()]
        except Exception as e:
            print(f"[Voice] live recognition failed: {type(e).__name__} {str(e)[:80]}", flush=True)
            self.failed = True
        finally:
            if conn:
                conn.close()


# A sentence that stops on one of these is not finished: the speaker is thinking.
_UNFINISHED = re.compile(r"(?:^|\s)(aur|and|or|phir|fir|then|to|ki|ke|ka|mein|me|par|per|pe|ko|se|the|a|in|on|for|with|"
                         r"matlab|koi|jo|jab|agar|lekin|kyunki|kyonki|uske|unke|iske|uska|uski|mera|meri|mere|my|suno|"
                         r"dekho|और|फिर|कि|के|का|की|में|पर|को|से|कोई|जो|जब|अगर|लेकिन|सुनो|देखो)$", re.I)


class _Who:
    """Asks core/voiceid.py in its own thread. `known`: True, False, or None for too short to tell."""

    def __init__(self, owner: Callable[[bytes, bool], bool | None], audio: bytes, strict: bool):
        self.known: bool | None = None
        self.ready = threading.Event()

        def ask():
            try:
                self.known = owner(audio, strict)
            except Exception as e:
                print(f"[Voice ID] failed: {type(e).__name__}", flush=True)
            self.ready.set()
        threading.Thread(target=ask, daemon=True).start()


class Listener:
    """Always-open mic that reports its level and hands over finished utterances."""

    def __init__(self, on_level: Callable[[float], None], on_text: Callable[[str, bool, list, bool | None], None],
                 on_state: Callable[[str], None], on_error: Callable[[str], None],
                 on_start: Callable[[], None] = lambda: None,
                 is_quick: Callable[[str], bool] = lambda t: False,
                 on_early: Callable[[str, bool, list, bool | None], None] = lambda t, p, o, k: None,
                 on_nothing: Callable[[], None] = lambda: None):
        self.on_level, self.on_text, self.on_state = on_level, on_text, on_state
        self.on_error, self.on_start, self.is_quick = on_error, on_start, is_quick
        self.on_early, self.on_nothing = on_early, on_nothing
        self._seed: list[bytes] | None = None    # the user spoke over ROBOO: how it began
        self.owner: Callable[[bytes, bool], bool | None] | None = None     # core/voiceid.py: is this the user's voice?
        self.on_other: Callable[[], None] = lambda: None                   # it was not
        self.taking: queue.Queue | None = None   # the next sentence teaches the voice and is no request
        self.by_hand = False     # armed with the mic button: then any voice counts
        self._over = False       # this sentence is spoken over ROBOO
        self.language = "en-IN"
        self.auto = False        # capture every utterance
        self.armed = False       # capture the next utterance only
        self.paused = False      # assistant is speaking - ignore the mic
        self.device_name = ""
        self.ok = False
        self.speaking = False    # somebody is talking right now
        self._delivering = 0     # sentences on their way to the assistant
        self.deaf_until = 0.0    # the room still rings with ROBOO's own last word
        self._q: queue.Queue = queue.Queue()
        self._stream = None
        self._armed_at = 0.0
        self.top = self.SOFT     # how loud this user is, for talking over ROBOO (learned from what was understood)

    def _louder(self, x: np.ndarray, top: float) -> bytes:
        """Many laptops have the microphone turned down in Windows: lift a soft voice for the recogniser."""
        gain = min(12.0, max(1.0, 2500 / max(top, 1)))
        return (x * gain).clip(-32000, 32000).astype(np.int16).tobytes()

    @property
    def hearing(self) -> bool:
        """A sentence is being spoken or recognised right now."""
        return self.speaking or self._delivering > 0

    def resume(self) -> None:
        """ROBOO has finished talking: listen again, but not to the echo in the room."""
        if self.paused:
            self.deaf_until = time.time() + .25
        self.paused = False

    def take_over(self, sound: bytes) -> None:
        """The user talks over ROBOO. `sound`: the last moments, without ROBOO's own voice."""
        size = BLOCK * 2
        if not self.auto:
            self.arm()
        self._seed = [sound[i:i + size] for i in range(0, len(sound) - size + 1, size)]
        self._over = True
        self.speaking, self.deaf_until, self.paused = True, 0.0, False

    # -- device ------------------------------------------------------------
    def _candidates(self):
        import sounddevice as sd
        devs, apis = sd.query_devices(), sd.query_hostapis()
        order = {"Windows WASAPI": 0, "MME": 1, "Windows DirectSound": 2, "Core Audio": 0}
        default = sd.default.device[0] if sd.default.device else None
        cands = [default] if default is not None and default >= 0 else []
        rest = [i for i, d in enumerate(devs) if d["max_input_channels"] > 0
                and "mapper" not in d["name"].lower() and "stereo mix" not in d["name"].lower()
                and apis[d["hostapi"]]["name"] in order]
        rest.sort(key=lambda i: order[apis[devs[i]["hostapi"]]["name"]])
        return cands + [i for i in rest if i not in cands]

    def start(self) -> bool:
        import sounddevice as sd
        for idx in self._candidates():
            try:
                q: queue.Queue = queue.Queue()
                st = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                    blocksize=BLOCK, device=idx,
                                    callback=lambda data, *_: q.put(bytes(data)))
                st.start()
                t0, got = time.time(), 0
                while time.time() - t0 < 1.5 and got < 3:
                    try:
                        q.get(timeout=0.3)
                        got += 1
                    except queue.Empty:
                        pass
                if got >= 3:
                    self._q, self._stream = q, st
                    self.device_name = sd.query_devices(idx)["name"]
                    self.ok = True
                    threading.Thread(target=self._loop, daemon=True, name="mic").start()
                    print(f"[Voice] mic: {self.device_name}")
                    return True
                st.stop(); st.close()
            except Exception as e:
                print(f"[Voice] mic {idx} failed: {e}")
        print("[Voice] no working microphone found - text input only.")
        return False

    def arm(self, by_hand: bool = False) -> None:
        self.armed, self._armed_at, self.by_hand = True, time.time(), by_hand
        self.on_state("LISTENING")

    def disarm(self) -> None:
        self.armed = self.by_hand = False

    def _who(self, frames: list[bytes], strict: bool = True) -> _Who | None:
        """Whose voice this is, found out while the recogniser works on the words. None: everybody's counts."""
        return _Who(self.owner, b"".join(frames), strict) if self.owner and not (self.armed and self.by_hand) else None

    # -- VAD loop ----------------------------------------------------------
    PAUSE = 6            # blocks of silence (0.3 s) after which the sentence may be over: ask for the text
    QUICK = 7            # 0.35 s: over, when it is a complete everyday command ("volume 50")
    SETTLED = 14         # 0.7 s: over
    THINKING = 32        # 1.6 s: over although it ends in "aur"
    PIECE = 70           # 3.5 s: from here on a pause closes the piece, so that it is never sent twice
    LONGEST_PIECE = 260  # 13 s, about what the recogniser takes at once
    LONGEST = 1800       # 90 s
    SOFT = 300.0         # anything softer is lifted as if it were this loud

    def _loop(self):
        floor, loud, silence, peak = 12.0, 0, 0, 0.0
        pre: list[bytes] = []
        recent: list[float] = []                 # loudness of the last 1.5 s
        frames: list[bytes] = []                 # the current piece; empty = nobody is speaking
        done: list[_Hearing] = []                # finished pieces of a long sentence
        hearing: _Hearing | None = None
        asked = False                            # the recogniser was told that the piece is over
        told: _Hearing | None = None             # whose text the assistant already knows
        total, need = 0, 0
        who: _Who | None = None                  # is it the user? asked at every pause
        over: _Who | None = None                 # the same, early, when somebody talks over ROBOO
        was_over = False
        last_level, last_sent = 0.0, 0.0
        while True:
            try:
                raw = self._q.get(timeout=1.0)
            except queue.Empty:
                continue
            x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
            # Only this sentence counts: after one loud one, a soft one must be heard just as well.
            top = max(self.SOFT, rms, peak if frames else 0)
            raw, level = self._louder(x, top), min(1.0, rms * max(1.0, min(12.0, 2500 / top)) / 4000.0)
            low = 36.0                                       # softer than this is not speech
            recent = (recent + [rms])[-30:]
            if (abs(level - last_level) > 0.01 or level > 0.02) and time.time() - last_sent > .09:
                self.on_level(0.0 if self.paused else level)
                last_level, last_sent = level, time.time()

            if self.armed and not frames and time.time() - self._armed_at > 8:
                self.armed = self.by_hand = False       # nobody spoke - give up
                self.on_state("IDLE")
            if not (self.auto or self.armed) or self.paused or time.time() < self.deaf_until:
                if hearing and not asked:
                    hearing.finish()
                if self.paused:
                    recent = []                         # that is ROBOO's own voice, not the room
                else:
                    floor = 0.95 * floor + 0.05 * rms
                hearing, frames, pre, done, loud, self.speaking = None, [], [], [], 0, False
                continue

            if not frames:
                pre = (pre + [raw])[-10:]               # half a second: soft first sounds count
                if rms > max(floor * 2.5, low):
                    loud += 1
                else:
                    loud, floor = 0, 0.97 * floor + 0.03 * rms
                seed, self._seed = self._seed, None
                if seed:
                    pre, loud = seed + [raw], 2
                if loud >= 2:                           # not just a click of the mouse
                    frames, silence, asked, peak = list(pre), 0, False, rms
                    done, total, need, self.speaking = [], 0, self.SETTLED, True
                    who, over, was_over, self._over = None, None, self._over, False
                    hearing = _Hearing(self.language, frames)
                    self.on_start()
                continue

            frames.append(raw)
            total += 1
            # Speech always has gaps. Without any for 1.5 s this is the room itself (a fan, traffic).
            if len(recent) == 30:
                floor = max(floor, min(recent))
            peak = max(peak, rms)
            quiet = rms < max(floor * 1.7, min(100, peak * .2))
            silence = silence + 1 if quiet else 0
            # Talking over ROBOO made it silent: when that was surely somebody else, it goes on at once.
            if was_over and total == 14:
                over = self._who(frames, strict=False)
            if over and over.ready.is_set() and over.known is False:
                asked or hearing.finish()
                hearing, frames, pre, done, loud, over, self.speaking = None, [], [], [], 0, None, False
                self._not_the_user()
                continue
            if asked and not quiet and rms > max(floor * 2.5, low) and total < self.LONGEST:
                # Only a breath: go on. A short piece is heard again together with what follows
                # (more exact); a long one is kept, so the text never gets slower with the length.
                if len(frames) >= self.PIECE:
                    done.append(hearing)
                    frames = frames[-4:]
                hearing, asked, need, who = _Hearing(self.language, frames), False, self.SETTLED, None
                self.on_state("LISTENING")
                continue
            if not asked:
                hearing.put(raw)
                if silence >= self.PAUSE or total >= self.LONGEST:
                    hearing.audio = b"".join(frames)
                    hearing.finish()
                    asked = True
                    who = self._who([*(h.audio for h in done), *frames])
                elif len(frames) >= self.LONGEST_PIECE:         # no pause for a long time
                    hearing.audio = b"".join(frames)
                    hearing.finish()
                    done.append(hearing)
                    frames = [raw]
                    hearing = _Hearing(self.language, [])
                continue
            pieces = done + [hearing]
            ready = all(h.texts is not None or h.failed for h in pieces) and (not who or who.ready.is_set())
            if ready and silence < self.PAUSE + 4 and getattr(hearing, "late", False) and not (
                    len(pieces) == 1 and hearing.texts and self.is_quick(hearing.texts[0])):
                continue                                # a moment for the other language, never more than 0.2 s
            known = who.known if who else True
            if ready and known is not False and not self.taking:
                best = " ".join(h.texts[0] for h in pieces if h.texts)
                if told is not hearing and best and not _UNFINISHED.search(best) and not (
                        len(pieces) == 1 and self.is_quick(best)):
                    told = hearing                      # the AI can start thinking during the pause
                    self.on_early(best, self.armed, self._others(pieces, best), known)
                need = (self.THINKING if _UNFINISHED.search(best) else
                        self.QUICK if len(pieces) == 1 and best and self.is_quick(best) else self.SETTLED)
            if silence == self.SETTLED:
                self.on_state("RECOGNISING")
            if not ready or (silence < need and total < self.LONGEST):
                continue
            if known is False and not self.taking:
                hearing, frames, pre, done, loud, self.speaking = None, [], [], [], 0, False
                self._not_the_user()
                continue
            pressed, self.armed, self.by_hand = self.armed, False, False
            hearing, frames, pre, done, loud = None, [], [], [], 0
            self._delivering += 1
            self.speaking = False
            threading.Thread(target=self._deliver, args=(pieces, pressed, peak, known), daemon=True).start()

    def _not_the_user(self) -> None:
        """Somebody else spoke: as if nothing had been said. Not in the voice loop's own thread: it must keep up."""
        def tell():
            self.on_other()
            self.on_nothing()
            self.on_state("LISTENING" if self.auto or self.armed else "IDLE")
        threading.Thread(target=tell, daemon=True).start()

    @staticmethod
    def _others(pieces: list[_Hearing], text: str) -> list[str]:
        """What else it may have been: first what the other language heard. Further guesses help only with a short command."""
        twins = [getattr(h, "twin", None) for h in pieces]
        other = " ".join(t.texts[0] for t in twins if t and t.texts) if all(t and t.texts for t in twins) else ""
        more = pieces[0].texts[1:] if len(pieces) == 1 and len(text) < 80 else []
        return ([other] if other and other != text else []) + more

    def _deliver(self, pieces: list[_Hearing], pressed: bool, peak: float, known: bool | None = True):
        """`pressed`: the user tapped the mic for this sentence, so it is surely for us."""
        try:
            if self.taking:
                taking, self.taking = self.taking, None
                taking.put(b"".join(h.audio for h in pieces))
                return self.on_state("LISTENING" if self.auto else "IDLE")
            for h in pieces:
                if h.failed:
                    h.texts = self._again(h.audio)
            text = " ".join(h.texts[0] for h in pieces if h.texts)
            if text:
                self.top = .5 * self.top + .5 * peak
                self.on_text(text, pressed, self._others(pieces, text), known)
            else:
                self.on_nothing()
                self.on_state("LISTENING" if self.auto else "IDLE")
        finally:
            self._delivering -= 1

    def _again(self, audio: bytes) -> list[str]:
        """The live connection broke: send the whole recording once more."""
        if sys.platform == "darwin":             # the packed FLAC program does not run on every Mac
            h, end = _Hearing(self.language, [audio]), time.time() + 12
            h.finish()
            while h.texts is None and not h.failed and time.time() < end:
                time.sleep(.05)
            if h.texts is None:
                self.on_error("Could not reach the speech service. Check the internet, or type instead.")
            return h.texts or []
        import speech_recognition as sr
        try:
            rec = sr.Recognizer()
            rec.operation_timeout = 10
            return [rec.recognize_google(sr.AudioData(audio, RATE, 2), language=self.language)]
        except sr.UnknownValueError:
            return []
        except Exception as e:
            print(f"[Voice] recognition failed: {e}")
            self.on_error("Could not reach the speech service. Check the internet, or type instead.")
            return []
