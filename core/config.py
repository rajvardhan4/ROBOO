"""Config stored in config/settings.json next to the app."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from core import secret

VERSION = "1.13.0"


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = base_dir()
FROZEN = getattr(sys, "frozen", False)
# Bundled read-only files (the web UI). PyInstaller unpacks them to _MEIPASS.
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
# The packaged app keeps each user's settings and memory in their own profile,
# so it works wherever the .exe is unzipped (even a read-only folder).
_PROFILE = Path.home() / "Library/Application Support" if sys.platform == "darwin" else Path(os.environ.get("APPDATA", Path.home()))
_USER_DIR = _PROFILE / "ROBOO" if FROZEN else BASE_DIR
CONFIG_DIR = _USER_DIR / "config"
CONFIG_FILE = CONFIG_DIR / "settings.json"
DATA_DIR = _USER_DIR / "data"

DEFAULTS: dict = {
    "nickname": "",            # the assistant's name, chosen at setup
    "user_name": "",
    "call_me": "",             # how the user wants to be addressed, e.g. Sir
    "provider": "",            # anthropic | gemini | openai-compatible preset id
    "api_key": "",
    "base_url": "",
    "model": "",
    "voice": "en-IN-PrabhatNeural",
    "language": "en-IN",       # speech recognition language
    "theme": "light",                     # or "dark"
    "voice_enabled": True,     # speak replies aloud
    "auto_listen": False,      # keep the mic open between turns
    "eleven_key": "",          # ElevenLabs, optional: real human voices (core/eleven.py)
    "eleven_voices": {},       # {"hi_m": {"id", "name"}, "hi_f", "en_m", "en_f"}
    "gmail_address": "",       # optional: core/mail.py
    "gmail_password": "",      # a Google app password, not the account's own
    "ical_link": "",           # optional: the calendar's secret address, core/agenda.py
    "dock": "bottom-right",    # where the small window sits (dock.SPOTS, or "x,y")
    "pill_text": False,        # write the steps beside the small window; otherwise it only speaks
    "show_clicks": True,       # a thin frame around what it presses (core/spot.py)
    "learn": True,             # learn requests and habits from use (core/habits.py)
    "last_open": "",           # the day of the last start, for the greeting
    "mode": "fast",            # low | medium | fast | superfast  (see providers.MODES)
}

SECRET = ("api_key", "eleven_key", "gmail_address", "gmail_password", "ical_link")   # encrypted in the file, never sent to the page or the AI
_lock = threading.RLock()


def write_json(path: Path, data) -> None:
    """Write through a temp file, so a crash midway never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load() -> dict:
    with _lock:
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        out = dict(DEFAULTS)
        out.update({k: v for k, v in data.items() if k in DEFAULTS})
        for k in SECRET:
            if data.get(k + "_enc"):
                out[k] = secret.unprotect(data[k + "_enc"])
        if any(data.get(k) for k in SECRET) and secret.AVAILABLE:
            _write(out)                      # older versions saved the key as plain text
        return out


def _write(cfg: dict) -> None:
    data = dict(cfg)
    for k in SECRET:
        enc = secret.protect(cfg.get(k, ""))
        if enc:
            data.pop(k)
            data[k + "_enc"] = enc
    write_json(CONFIG_FILE, data)


def save(values: dict) -> dict:
    with _lock:
        cfg = load()
        cfg.update({k: v for k, v in values.items() if k in DEFAULTS})
        _write(cfg)
        return cfg


def is_configured(cfg: dict | None = None) -> bool:
    cfg = cfg or load()
    needs_key = cfg.get("provider") not in ("ollama", "lmstudio")
    return bool(cfg.get("nickname") and cfg.get("provider") and cfg.get("model")
                and (cfg.get("api_key") or not needs_key))
