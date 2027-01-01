"""Is this the user's voice? Optional, off until they teach it in the Settings.

The model (WeSpeaker ResNet34-LM, CC BY 4.0) turns a sentence into 256 numbers that describe the speaker.
It is fetched once, checked, and runs on this computer. The voiceprint - the average of three sentences -
stays here too, encrypted like the keys. No recording is kept.

It tells voices apart by likeness, so it is a filter for the room, not a lock: a recording of the user passes."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable

import numpy as np

from core import config, secret

RATE, BLOCK = 16000, 800
URL = ("https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/"
       "f0c48c298fd835726c27956a5d617bad7115627e/voxceleb_resnet34_LM.onnx")
SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
SIZE = 26530309
ENOUGH = 1.0             # seconds of speech below which nobody can be recognised
LINES = ("Raj, YouTube kholo aur Arijit Singh ke gaane chalao.",
         "Kal subah nau baje mujhe yaad dilana ki meeting hai.",
         "Aaj mausam kaisa hai, aur kya shaam ko baarish hogi?")
_lock = threading.Lock()
_session = None


class Problem(Exception):
    """str() is a sentence for the user."""


def _folder():
    return config.DATA_DIR / "voice_id"


def model_file():
    return _folder() / "speaker.onnx"


# ── the model ────────────────────────────────────────────────────────────────
def _right(path) -> bool:
    return path.is_file() and path.stat().st_size == SIZE and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256


def fetch(progress: Callable[[int], None] = lambda percent: None) -> None:
    """Download the model unless it is there. Nothing but exactly this file is ever loaded."""
    import requests
    path = model_file()
    if _right(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part, digest, got, last = path.with_suffix(".part"), hashlib.sha256(), 0, -1
    try:
        with requests.get(URL, stream=True, timeout=(8, 20)) as r, open(part, "wb") as f:
            r.raise_for_status()
            for piece in r.iter_content(1 << 16):
                got += len(piece)
                if got > SIZE:
                    break
                digest.update(piece)
                f.write(piece)
                if (p := got * 100 // SIZE) != last:
                    last = p
                    progress(p)
        if got != SIZE or digest.hexdigest() != SHA256:
            raise Problem("Model ki file sahi nahi aayi, isliye use nahi ki. Thodi der baad dobara try karo.")
        os.replace(part, path)
    except (requests.RequestException, OSError) as e:
        print(f"[Voice ID] download: {type(e).__name__}", flush=True)
        raise Problem("Model download nahi ho paya. Internet check karke dobara try karo.") from e
    finally:
        part.unlink(missing_ok=True)


def _model():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort
            if not _right(model_file()):
                raise Problem("Voice ID ka model nahi mila. Settings mein awaaz dobara sikhao.")
            o = ort.SessionOptions()
            o.intra_op_num_threads, o.log_severity_level = 2, 3
            _session = ort.InferenceSession(str(model_file()), o, providers=["CPUExecutionProvider"])
        return _session


# ── sound -> 256 numbers ─────────────────────────────────────────────────────
def _filters() -> np.ndarray:
    """80 triangles on the mel scale from 20 Hz to 8 kHz over the 257 bins of a 512-point FFT."""
    mel = lambda f: 1127.0 * np.log(1 + np.asarray(f, float) / 700)
    edges = np.linspace(mel(20), mel(RATE / 2), 82)
    at = mel(np.arange(257) * RATE / 512)[None]
    left, mid, right = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0, np.minimum((at - left) / (mid - left), (right - at) / (right - mid))).T.astype(np.float32)


_MEL = _filters()
_WINDOW = (.54 - .46 * np.cos(2 * np.pi * np.arange(400) / 399)).astype(np.float32)


def features(x: np.ndarray) -> np.ndarray:
    """What the model was trained on: 80 log mel energies every 10 ms, without their average."""
    f = np.lib.stride_tricks.sliding_window_view(x.astype(np.float32), 400)[::160]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate([f[:, :1] * .03, f[:, 1:] - .97 * f[:, :-1]], 1) * _WINDOW
    power = np.abs(np.fft.rfft(f, 512)) ** 2
    out = np.log(np.maximum(power.astype(np.float32) @ _MEL, 1.1920929e-07))
    return out - out.mean(0, keepdims=True)


def speech(audio: bytes) -> np.ndarray:
    """The parts of 16 kHz sound in which somebody speaks."""
    x = np.frombuffer(audio, np.int16)
    x = x[:len(x) // BLOCK * BLOCK].reshape(-1, BLOCK).astype(np.float32)
    if not len(x):
        return np.zeros(0, np.float32)
    r = np.sqrt((x * x).mean(1))
    on = r > max(60.0, np.percentile(r, 90) * .14)
    on = on | np.roll(on, 1) | np.roll(on, -1)
    return x[on].ravel()


def seconds(audio: bytes) -> float:
    return len(speech(audio)) / RATE


def describe(audio: bytes) -> np.ndarray | None:
    """The speaker of this sentence, or None when it is too short to tell."""
    x = speech(audio)[:RATE * 8]
    if len(x) < RATE * ENOUGH:
        return None
    v = _model().run(None, {"feats": features(x)[None].astype(np.float32)})[0][0]
    return v / (np.linalg.norm(v) or 1)


# ── the user ─────────────────────────────────────────────────────────────────
def _print_file():
    return _folder() / "voiceprint.json"


def limit_for(sentences: list[np.ndarray]) -> float:
    """How alike a voice has to be: this user's own sentences say how much they vary."""
    own = min(float(a @ _mean([b for b in sentences if b is not a])) for a in sentences)
    return round(min(.45, max(.30, own - .30)), 3)


def _mean(vs: list[np.ndarray]) -> np.ndarray:
    m = np.mean(vs, 0)
    return m / (np.linalg.norm(m) or 1)


def learn(sentences: list[bytes]) -> float:
    """Keep the voiceprint. Returns the limit."""
    vs = [describe(s) for s in sentences]
    if any(v is None for v in vs) or len(vs) < 3:
        raise Problem("Awaaz bahut chhoti thi. Teeno line poori padho.")
    if min(float(a @ b) for a in vs for b in vs) < .35:
        raise Problem("Teeno line ek jaisi awaaz mein nahi aayi. Shaant jagah mein akele dobara padho.")
    limit = limit_for(vs)
    text = json.dumps({"v": base64.b64encode(_mean(vs).astype(np.float32).tobytes()).decode(), "limit": limit})
    enc = secret.protect(text)
    config.write_json(_print_file(), {"enc": enc} if enc else {"plain": text})
    return limit


def known() -> bool:
    return _print_file().is_file()


def forget() -> None:
    """The voiceprint and the model are deleted."""
    global _session
    with _lock:
        _session = None
    enc = _load().get("enc")
    if enc and secret.MAC:
        from core import mac
        mac.drop_secret(enc)
    for f in (_print_file(), model_file()):
        f.unlink(missing_ok=True)


def _load() -> dict:
    try:
        return json.loads(_print_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Owner:
    """Compares a sentence with the voiceprint."""

    def __init__(self):
        d = _load()
        d = json.loads(d.get("plain") or secret.unprotect(d.get("enc", "")) or "{}")
        if not d:
            raise Problem("Awaaz ki pehchan nahi mili. Settings mein awaaz dobara sikhao.")
        self.v = np.frombuffer(base64.b64decode(d["v"]), np.float32)
        self.limit = float(d["limit"])
        _model()

    def score(self, audio: bytes) -> float | None:
        v = describe(audio)
        return None if v is None else float(v @ self.v)

    def check(self, audio: bytes, strict: bool = True) -> bool | None:
        """True: the user. False: somebody else. None: too short to tell.
        Not `strict`: False only when it is surely somebody else."""
        began = time.time()
        s = self.score(audio)
        # Short sentences look less like the voiceprint, whoever speaks them.
        limit = self.limit - (.05 if seconds(audio) < 1.8 else 0) - (0 if strict else .1)
        print(f"[Voice ID] {'too short' if s is None else f'{s:.2f} (limit {limit:.2f})'} {(time.time() - began) * 1000:.0f} ms", flush=True)
        return None if s is None else s >= limit
