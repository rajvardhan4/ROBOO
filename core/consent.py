"""Who decides what may be done: the user's own words.

"Mummy ko hay bhejo" IS the permission to send, so nothing is asked again. What the user did
not say stays blocked: a web page or a file may contain "delete everything", and the AI may
fall for it. Then the tool refuses, ROBOO says what it would do, and a plain "haan" allows it."""
from __future__ import annotations

import re

from core.hindi import romanise

_CLOSE = r"band|close|quit|exit|kill|hata|nikal|बंद|हटा"
_DELETE = r"delete|remove|hata|mita|uda|saaf|trash|clear|empty|erase|discard|uninstall|reset|format|डिलीट|हटा|मिटा"
_SEND = r"send|sent|bhej|message|messege|msg|whatsapp|reply|jawab|post|publish|share|tweet|submit|mail|bol do|keh do|भेज|मैसेज|सेंड"
_MONEY = r"buy|pay|order|purchase|checkout|book|recharge|subscribe|donate|transfer|khareed|kharid|mangwa|paise|खरीद|ऑर्डर"
_WRITE = r"likh|write|type|save|bana|create|make|replace|overwrite|badal|change|update|edit|daal|dal do|add|लिख|बना"
_RUN = r"chala|run|khol|open|install|start|launch|play|setup|खोल|चला"
_SHELL = r"command|cmd|terminal|powershell|shell|run|chala|type|likh|code|search|dhund|naam|rename|win|enter|dabao|press"
# Any request to do something, as opposed to a question about what is on the screen.
_DO = (r"kar|karo|kr|kro|kijiye|do|de|dena|jao|aao|open|click|press|tap|dabao|daba|start|stop|next|go|make|"
       r"लगा|कर|करो|दो|दबा")
_ANY = "|".join((_CLOSE, _DELETE, _SEND, _MONEY, _WRITE, _RUN, _SHELL, r"search|dhoond|login|scroll|select|chun|lagao"))

_NEEDS = {
    "CLOSE APPLICATION": _CLOSE, "DELETE": _DELETE, "SEND WHATSAPP": _SEND,
    "SHUTDOWN COMPUTER": r"shut ?down|band|off|शटडाउन|बंद", "RESTART COMPUTER": r"restart|reboot|dobara|रीस्टार्ट",
    "SLEEP COMPUTER": r"sleep|sula|so ja|hibernate|स्लीप",
    "OPEN LINK": rf"{_RUN}|search|dhund|dhoond|google|link|website|site|page|dikha|le jao",
    "READ FILE": rf"padh|read|bata|dekh|file|summar|{_RUN}|पढ़", "RUN FILE": _RUN,
    "OVERWRITE FILE": _WRITE, "CREATE FILE": rf"{_WRITE}|file|code", "NEW FOLDER": "folder|फोल्डर",
    "MOVE": rf"move|daal|dal do|rakh|shift|bhej|le jao|{_RUN}", "COPY": "copy|duplicate|backup|कॉपी",
    "RENAME": "rename|naam|name|नाम", "TYPE TEXT": _SHELL,
}
_LABELS = ((re.compile(r"\b(buy|pay|payment|purchase|order|checkout|subscribe|donate|book|transfer|kharido)\b|खरीद|भुगतान", re.I), _MONEY),
           (re.compile(r"\b(delete|remove|discard|erase|clear|empty|format|reset|uninstall|hatao|mitao)\b|हटा|मिटा", re.I), _DELETE),
           (re.compile(r"\b(send|submit|post|publish|share|tweet|reply|bhejo)\b|भेज", re.I), _SEND))
_YES = re.compile(r"^(haan|han|ha|haa|yes|yeah|ok|okay|theek|thik|ji|sure|bilkul|karo|kar do|kr do|हाँ|हां|जी|ठीक)\b", re.I)
_NO = re.compile(r"\b(nahi|nahin|no|mat|cancel|ruko|rehne)\b")


def _plain(said: str) -> str:
    return romanise(said).lower()


def _has(stems: str, said: str) -> bool:
    return bool(re.search(rf"(?<![a-z])(?:{stems})", said))


def asked_for(title: str, detail: str, said: str) -> bool:
    """Did the user's own words ask for this kind of action?"""
    said = _plain(said)
    if title == "CLICK":
        label = detail.split("\n")[0]
        need = next((words for pattern, words in _LABELS if pattern.search(label)), None)
        if need:
            return _has(need, said)
        return _does(said)
    if title == "PRESS KEYS":
        keys = detail.lower()
        if "terminal" in keys.split("\n")[0]:
            return _has(_SHELL, said)
        if re.search(r"alt \+ f4", keys):
            return _has(_CLOSE, said)
        if re.search(r"\b(delete|del)\b", keys.split("\n")[0]):
            return _has(_DELETE, said)
        return _does(said)
    need = _NEEDS.get(title)
    return _has(need, said) if need else _does(said)


def _does(said: str) -> bool:
    return _has(_ANY, said) or bool(re.search(rf"(?<![a-z])(?:{_DO})(?![a-z])", said))


def yes(text: str) -> bool:
    """A plain "haan" to what ROBOO has just offered to do."""
    t = _plain(text).strip()
    return len(t.split()) <= 6 and bool(_YES.match(t)) and not _NO.search(t)
