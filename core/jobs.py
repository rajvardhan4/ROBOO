"""What the user says about taught jobs: "ye kaam seekho", "ho gaya", "subah wala kaam karo" (the jobs are in core/teach.py)."""
from __future__ import annotations

import re
import time
import uuid

from core import consent, fast, hindi, screen, teach, tools, voice, winutil

_LEARN = re.compile(r"^(?:(?:dekho|dekh|ab|suno|ek|naya|new|mujhse|mujh se|tum|ye|yeh|is|isko|aur) )*(?:(?P<name>.*?) )?"
                    r"(?:(?:kaam|task|job|kaise karna hai|ko) )*(?:karna )?(?:seekh|sikh|seekho|sikho|seekhna|sikhna|seekh lo|sikh lo|seekh le|learn)"
                    r"(?: (?:lo|le|lena|na|this|it))*$|^(?:main|mein|mai) (?:tumhe |tumko )?(?:kar ?ke )?(?:dikhata|dikhati|sikhata|sikhati)(?: hu| hoon)?$|"
                    r"^(?:watch and )?learn (?:this|a job|a task)(?: (?:job|task))?$")
_END = re.compile(r"^(?:(?:bas|haan|ok|okay|ab|theek hai) )*(?:ho gaya|hogaya|ho gya|hogya|khatam|bas|itna hi|itna hi hai|done|finished|finish|save karo|save kar do|"
                  r"seekh liya|sikh liya|seekhna band karo|that's it|thats it)(?: (?:hai|bas|itna hi|karo))*$")
_DROP = re.compile(r"\b(cancel|rehne do|mat seekho|mat sikho|chhodo|chodo|forget it)\b")
_ON = re.compile(r"^(?:(?:ab|haan|ok|theek hai) )*(?:aage (?:karo|badho|chalo|badhao|kar do)|continue|go on|bhar diya(?: hai)?|daal diya(?: hai)?|dal diya(?: hai)?|aage)$")
_VAGUE = re.compile(r"^(?:ye|yeh|is|isko|ek|naya|mera|kaam|task|job|dhyan se|ache se|kaise|karna|hai|ko|\s)*$")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", hindi.romanise(text).lower()).split())


def asks_to_learn(text: str) -> tuple[bool, str]:
    """(is it "learn this job", the name it was given)."""
    t = _plain(text)
    if re.search(r"\b(?:mat|nahi|kya|kaise|kab|mujhe)\b(?! karna hai)", t) and not t.startswith("dekho"):
        return False, ""
    m = _LEARN.match(t)
    name = (m.group("name") or "").strip() if m else ""
    name = "" if _VAGUE.match(name) else name + " kaam" if re.search(r"\bwal[aei]$", name) else name
    return bool(m) and len(name.split()) <= 6, name


class Jobs:
    def __init__(self, a):
        self.a = a                               # the Assistant
        self.recorder: teach.Recorder | None = None
        self.name = ""
        self.steps: list[dict] | None = None     # learned, waiting for a name
        self.rest: tuple[dict, int, float] | None = None     # a job that stopped: (job, next step, since when)

    @property
    def open(self) -> bool:
        return bool(self.recorder or self.steps)

    def _f(self, m: str, f: str) -> str:
        return f if voice.is_female(self.a.cfg.get("voice", "")) else m

    # -- learning
    def begin(self, name: str = "") -> None:
        if winutil.IS_MAC or not winutil.CONTROL:
            return self.a.say("Kaam dekhkar seekhna abhi sirf Windows par hota hai.")
        if self.open:
            return self.a.say("Abhi ek kaam seekh " + self._f("raha", "rahi") + " hoon. Pehle \"ho gaya\" bolo.")
        self.name, self.rest = name.strip(), None
        if self.a.dock:
            self.a.dock.shrink()
        self.recorder = teach.Recorder(self._seen)
        self.recorder.start()
        self.a.emit("teach", {"on": True})
        self.a._talk(True)
        self.a.say("Theek hai, kaam karke dikhao. Poora ho jaye to \"ho gaya\" bolna.")

    def _seen(self, step: dict) -> None:
        say = "Dekha: " + teach.in_words(step)
        self.a.emit("task", {"id": uuid.uuid4().hex[:6], "name": "teach", "status": "done", "say": say, "detail": say})

    def hear(self, text: str, source: str) -> bool:
        """Something was said or typed. True when it was about learning."""
        t = _plain(text)
        if self.recorder:
            if _DROP.search(t):
                return self._over("Theek hai, chhod diya.")
            if not _END.match(t):
                if source != "open":             # talk in the room meanwhile is no request
                    self.a.say("Abhi dekh " + self._f("raha", "rahi") + " hoon. Kaam poora ho jaye to \"ho gaya\" bolo, ya \"cancel\".")
                return True
            r, self.recorder = self.recorder, None
            steps = _tidy(r.stop())
            self.a.emit("teach", {"on": False})
            if not any(s["tool"] != "open_app" for s in steps) and len(steps) < 2:
                return self._over("Mujhe koi kaam nahi dikha. Dobara \"kaam seekho\" bolo aur karke dikhao.")
            self.steps, self._missed = steps, r.missed
            if self.name:
                return self._keep(self.name)
            self.a._talk(True)
            self.a.say("Dekh liya. Is kaam ka naam kya rakhun?")
            return True
        if self.steps:
            if _DROP.search(t):
                return self._over("Theek hai, chhod diya.")
            name = re.sub(r"^(?:iska |is ka |is kaam ka |isko |kaam ka )?(?:naam |name )?|\s*(?:naam )?(?:rakho|rakh do|rakhna|hai|bolo|kar do)$", "", t).strip()
            if not teach._key(name) or len(name.split()) > 6:
                self.a.say("Chhota sa naam bolo, jaise \"subah wala kaam\".")
                return True
            return self._keep(name)
        yes, name = asks_to_learn(hindi.strip_wake(text, self.a.cfg.get("nickname") or "Roboo") or text)
        if yes:
            self.begin(name)
        return yes

    def _over(self, say: str) -> bool:
        if self.recorder:
            self.recorder.stop()
            self.a.emit("teach", {"on": False})
        self.recorder = self.steps = None
        self.a.say(say)
        return True

    def _keep(self, name: str) -> bool:
        steps, self.steps = self.steps, None
        teach.save(name, steps)
        self.a.emit("routines", {"routines": teach.listed()})
        hand = any(s["tool"] == "hand" for s in steps)
        say = f"Seekh {self._f('gaya', 'gayi')}, {len(steps)} step hain. Ab \"{name} karo\" bolna."
        if hand:
            say += " Password wali jagah ruk kar aapko bulaungi." if self._f("", "f") else " Password wali jagah ruk kar aapko bulaunga."
        if self._missed:
            say += f" {self._missed} click ka naam nahi mila, wo isme nahi hai."
        self.a.say(say)
        return True

    # -- doing it
    def run(self, turn, text: str) -> str | None:
        """Do the job this asks for, or go on with the one that stopped. None: it is about something else."""
        text = hindi.strip_wake(text, self.a.cfg.get("nickname") or "Roboo") or text
        job, at = teach.match(text), 0
        if not job and self.rest and time.time() - self.rest[2] < 600 and (
                _ON.match(_plain(text)) or consent.yes(text) and time.time() - self.rest[2] < 120):
            job, at, _ = self.rest
        self.rest = None
        if not job:
            return None
        turn.exact = "job"
        if not winutil.CONTROL:
            return "Ye kaam yahan nahi chal sakta."
        # What the user showed is what he wants done: these names count as his words (paying is always left to him).
        self.a._said = " ".join([self.a._said, *(s["args"].get("target", "") for s in job["steps"] if s["tool"] == "click")])[-1500:]
        for n, s in enumerate(job["steps"][at:], at):
            if s["tool"] == "hand" or s["tool"] == "click" and consent.pays("CLICK", s["args"]["target"]):
                self.rest = job, n + 1, time.time()
                what = s["args"].get("what") or s["args"]["target"]
                return f"{what[:1].upper() + what[1:]} wala step aap khud karo, phir \"aage karo\" bolo."
            out = self._step(turn, s)
            if out.startswith("Not done yet: deleting"):
                self.rest = job, n, time.time()
                return f"\"{s['args'].get('target') or s['args'].get('keys')}\" dabaun? Isse kuch delete hoga."
            if fast.failed(out):
                self.rest = job, n, time.time()
                return f"Step {n + 1} par ruk {self._f('gaya', 'gayi')}: {teach.in_words(s)}, ye yahan nahi hua. Khud karke \"aage karo\" bolo, ya kaam dobara sikhao."
        return f"{job['name'][:1].upper() + job['name'][1:]} ho gaya, {len(job['steps'])} step."

    def _step(self, turn, s: dict) -> str:
        tool, args = s["tool"], dict(s["args"])
        if tool in ("click", "type_text", "press_keys"):
            end = time.time() + 6
            while not teach.in_front(s["app"]):  # never into another window
                if time.time() > end or turn.cancelled.is_set():
                    return f"Failed: {s['app']} is not in front."
                time.sleep(.15)
            if tool != "press_keys" and args.get("target", args.get("into")):
                end = time.time() + 8            # the page may still be loading
                want = args.get("target") or args["into"]
                while not turn.cancelled.is_set():
                    hwnd = winutil.target()
                    if hwnd and len(screen.find(want, tools._items(hwnd))) >= args.get("nth", 1):
                        break
                    if time.time() > end:        # no guessing here: another box or button is not what was shown
                        return f"Failed: '{want}' is not there."
                    time.sleep(.25)
            if s.get("fresh") and screen.focused_text():
                self.a._run_tool(turn, "press_keys", {"keys": "ctrl+n"})      # the text was written on an empty page
        return self.a._run_tool(turn, tool, args)


def _tidy(steps: list[dict]) -> list[dict]:
    """Without what leads nowhere: an app that was only passed through."""
    out = []
    for n, s in enumerate(steps):
        after = steps[n + 1] if n + 1 < len(steps) else None
        if s["tool"] in ("open_app", "open_url") and after and after["tool"] in ("open_app", "open_url") and after["app"] == s["app"] and s["tool"] == "open_app":
            continue
        out.append(s)
    while out and out[-1]["tool"] == "open_app" and len(out) > 2 and any(o["app"] == out[-1]["app"] for o in out[:-1]):
        out.pop()                                # back to where he came from, to say "ho gaya"
    return out
