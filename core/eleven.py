"""Real human voices from ElevenLabs, for users who enter their own key. Four of them: a man and a
woman for Hindi/Hinglish and for English; each can be swapped for any other voice, also the
user's own. Whenever this does not work, core/voice.py goes on with the free voices.

API as documented in January 2027: https://elevenlabs.io/docs/api-reference"""
from __future__ import annotations

import base64
import hashlib
import re
import threading
import time

import requests

from core import config

BASE = "https://api.elevenlabs.io"
MODEL = "eleven_flash_v2_5"                      # the quickest one, speaks Hindi, half the price
SLOTS = {"hi_m": ("hi", "male"), "hi_f": ("hi", "female"), "en_m": ("en", "male"), "en_f": ("en", "female")}
_TEST = {"hi": "Haan ji.", "en": "Yes, sir."}
_http = requests.Session()
_state = {"key": "", "voices": {}, "off_until": 0.0, "why": ""}
_lock = threading.Lock()
on_problem = lambda message: None                # main.py shows it


class Problem(Exception):
    def __init__(self, message: str, code: str = "", status: int = 0):
        super().__init__(message)
        self.code, self.status = code, status


def _call(method: str, path: str, key: str, timeout: float = 15, **kw) -> requests.Response:
    try:
        r = _http.request(method, BASE + path, headers={"xi-api-key": key}, timeout=timeout, allow_redirects=False, **kw)
    except requests.RequestException as e:
        raise Problem(f"ElevenLabs tak connection nahi ho paya ({type(e).__name__}).") from None
    if r.ok:
        return r
    try:
        d = r.json().get("detail") or {}
    except (ValueError, AttributeError):
        d = {}
    d = d if isinstance(d, dict) else {"message": str(d)}
    code = f"{d.get('status', '')} {d.get('code', '')}".strip()
    if "invalid_api_key" in code:
        text = "ElevenLabs ki key galat hai."
    elif "quota" in code:
        text = "ElevenLabs ka is mahine ka quota khatam ho gaya."
    elif "missing_permissions" in code:
        text = f"Is key ko permission nahi hai: {str(d.get('message', ''))[:140]}"
    else:
        text = f"ElevenLabs: {str(d.get('message') or 'error')[:160]} ({r.status_code})"
    raise Problem(text, code, r.status_code)


def _sound(key: str, voice_id: str, text: str, hindi: bool, timeout: float) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9]{8,40}", voice_id or ""):
        raise Problem("Ye voice ID sahi nahi lagti.")
    body = {"text": text, "model_id": MODEL, "language_code": "hi" if hindi else "en",
            "voice_settings": {"stability": .45, "similarity_boost": .8, "use_speaker_boost": True}}
    r = _call("POST", f"/v1/text-to-speech/{voice_id}/stream?output_format=mp3_44100_128", key, timeout, json=body)
    if len(r.content) < 200:
        raise Problem("ElevenLabs se awaaz nahi aayi.")
    return r.content


# -- speaking ---------------------------------------------------------------------
def use(cfg: dict) -> None:
    """Called at start and whenever the settings change."""
    with _lock:
        if (cfg.get("eleven_key", ""), cfg.get("eleven_voices") or {}) != (_state["key"], _state["voices"]):
            _state.update(key=cfg.get("eleven_key", ""), voices=dict(cfg.get("eleven_voices") or {}), off_until=0.0, why="")


def ready() -> bool:
    return bool(_state["key"] and _state["voices"]) and time.time() > _state["off_until"]


def say(text: str, hindi: bool, female: bool) -> bytes | None:
    """MP3, or None: then the free voice says it."""
    voice = _state["voices"].get(("hi_" if hindi else "en_") + ("f" if female else "m")) or {}
    if not ready() or not voice.get("id"):
        return None
    # Short sentences come back every day: kept on disk, so they cost credits only once.
    keep = None
    if len(text) <= 80:
        keep = config.DATA_DIR / "voice" / (hashlib.sha256(f"{MODEL}|{voice['id']}|{hindi}|{text}".encode()).hexdigest()[:32] + ".mp3")
        try:
            return keep.read_bytes()
        except OSError:
            pass
    try:
        data = _sound(_state["key"], voice["id"], text, hindi, 6)
    except Problem as e:
        pause = 3600 if e.status in (401, 402, 403) else 30
        first = _state["why"] != str(e)
        _state.update(off_until=time.time() + pause, why=str(e))
        print(f"[ElevenLabs] {e}", flush=True)
        if first:
            on_problem(f"{e} Tab tak normal awaaz chalegi.")
        return None
    if keep:
        try:
            keep.parent.mkdir(parents=True, exist_ok=True)
            old = sorted(keep.parent.glob("*.mp3"), key=lambda f: f.stat().st_mtime)
            for f in old[:-300]:
                f.unlink()
            keep.write_bytes(data)
        except OSError:
            pass
    return data


# -- choosing voices ----------------------------------------------------------------
def _short(v: dict) -> dict:
    labels = v.get("labels") or {}
    return {"id": v.get("voice_id", ""), "name": re.sub(r"\s+", " ", str(v.get("name", "")))[:60],
            "gender": str(v.get("gender") or labels.get("gender") or "").lower(),
            "language": str(v.get("language") or labels.get("language") or "").lower()[:2],
            "mine": v.get("category") in ("cloned", "professional", "generated")}


def account(key: str) -> list[dict]:
    """The voices this account can use."""
    out, more = [], ""
    for _ in range(3):
        d = _call("GET", "/v2/voices?page_size=100" + (f"&next_page_token={more}" if more else ""), key).json()
        out += [_short(v) for v in d.get("voices", [])]
        more = d.get("next_page_token") if d.get("has_more") else ""
        if not more:
            break
    return [v for v in out if v["id"]]


def _library(key: str, language: str, gender: str) -> list[dict]:
    d = _call("GET", f"/v1/shared-voices?language={language}&gender={gender}&page_size=4&sort=trending", key).json()
    return [{**_short(v), "gender": gender, "language": language, "owner": v.get("public_owner_id", "")} for v in d.get("voices", [])]


def connect(key: str, chosen: dict) -> tuple[dict, list[dict]]:
    """Find a voice for each of the four slots that is still empty and really speaks with this key
    (the library is closed to free accounts): (slots, all voices of the account)."""
    mine = account(key)
    slots, last = {s: v for s, v in chosen.items() if s in SLOTS and v.get("id")}, None
    for slot, (language, gender) in SLOTS.items():
        if slot in slots:
            continue
        taken = {v["id"] for v in slots.values()}
        own = [v for v in mine if v["gender"] == gender and v["id"] not in taken]
        try:
            shared = _library(key, language, gender)
        except Problem:
            shared = []                          # the key may not look there
        for v in [v for v in own if v["language"] == language][:2] + shared[:2] + own[:2]:
            try:
                if v.get("owner"):
                    _call("POST", f"/v1/voices/add/{v['owner']}/{v['id']}", key, json={"new_name": v["name"]})
                _sound(key, v["id"], _TEST[language], language == "hi", 12)
            except Problem as e:
                last = e
                if "invalid_api_key" in e.code or "quota" in e.code:
                    raise
                continue
            slots[slot] = {"id": v["id"], "name": v["name"]}
            if v["id"] not in {m["id"] for m in mine}:
                mine.append({k: v[k] for k in ("id", "name", "gender", "language", "mine")})
            break
    if not slots:
        raise last or Problem("Is account mein koi chalne wali voice nahi mili.")
    return slots, mine


def sample(key: str, voice_id: str, hindi: bool) -> str:
    text = "Haan ji, main aapki awaaz ban sakta hoon. Boliye, kya karna hai?" if hindi else "Hello, this is how I sound. What can I do for you?"
    return base64.b64encode(_sound(key, voice_id, text, hindi, 12)).decode()


def add_own(key: str, name: str, filename: str, sound: bytes) -> dict:
    """A voice made from a recording of the user (needs a paid plan at ElevenLabs)."""
    if not 20_000 <= len(sound) <= 10_000_000:
        raise Problem("Recording 10 second se zyada aur 10 MB se kam honi chahiye.")
    name = re.sub(r"[^\w .-]", "", name).strip()[:40] or "Meri awaaz"
    d = _call("POST", "/v1/voices/add", key, 90, data={"name": name, "remove_background_noise": "true"},
              files={"files": (re.sub(r"[^\w.-]", "_", filename)[-60:] or "voice.mp3", sound)}).json()
    if d.get("requires_verification"):
        raise Problem("ElevenLabs is awaaz ke liye verification maang raha hai. Wo unki website par poora karo.")
    return {"id": d["voice_id"], "name": name, "gender": "", "language": "", "mine": True}
