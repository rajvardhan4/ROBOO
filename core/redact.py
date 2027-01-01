"""Private things the AI must not get: one-time codes, passwords, PINs, CVVs, card numbers, API keys,
tokens and private keys become [hidden] before any text from the screen, a file or a mail is sent.

It knows words and patterns, so it can miss something written in an unusual way. What must stay as it
is - phone numbers, dates, prices, order numbers - is tested in tests/test_roboo.py."""
from __future__ import annotations

import re

HIDDEN = "[hidden]"

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY[A-Z ]*-----.*?(?:-----END [A-Z ]*PRIVATE KEY[A-Z ]*-----|\Z)", re.S)
# Keys and tokens that can be told by their beginning.
_KEY = re.compile(r"""(?<![A-Za-z0-9])(?:
    sk-[A-Za-z0-9_-]{16,} | (?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{10,} | whsec_[A-Za-z0-9+/=]{16,} |
    AIza[A-Za-z0-9_-]{30,} | AQ\.[A-Za-z0-9_-]{20,} | ya29\.[A-Za-z0-9_-]{20,} | 1//0[A-Za-z0-9_-]{20,} |
    (?:gsk|hf|npm|gh[opusr]|github_pat|glpat|dop_v1|xai|nvapi|pplx|pypi|r8|tgp_v1)[_-][A-Za-z0-9_-]{16,} |
    xox[abeoprs]-[A-Za-z0-9-]{10,} | (?:AKIA|ASIA)[A-Z0-9]{16} | SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,} |
    eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)? | \d{8,10}:AA[A-Za-z0-9_-]{30,})""", re.X)
_BEARER = re.compile(r"\b(bearer|basic)\s+(?=\S*[\d=+/])([A-Za-z0-9._~+/=-]{16,})", re.I)
_LOGIN_IN_LINK = re.compile(r"((?<![a-z0-9+.-])[a-z][a-z0-9+.-]{1,15}://[^\s/:@]{1,80}:)([^\s/@]{1,120})(?=@)", re.I)

_PASS = r"pass ?words?|passwd|pass ?phrase|paas ?word|pwd|पासवर्ड|पासवर्ड्स"
# password: x / "password": "x" / DB_PASSWORD=x
_SET_PASS = re.compile(rf"((?:\b|_)(?:{_PASS}|[A-Za-z0-9]+_pass)[\"']?[ \t]*(?::|=(?!=)|->|→|–|—|-[ \t])[ \t]*)"
                       r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"'<>]+)", re.I)
_SET_KEY = re.compile(r"((?:\b|_)(?:api[ _-]?keys?|access[ _-]?key|secret(?:[ _-]?(?:access[ _-]?)?key)?|private[ _-]?key|client[ _-]?secret|"
                      r"(?:access|auth|refresh|session|bearer|id|csrf)?[ _-]?token|एपीआई की)(?:[ _-]?id)?[\"']?[ \t]*(?:[:=]|->|→|\bis\b|\bhai\b|है)[ \t]*[\"']?)"
                      r"([^\s\"'<>,;&]{8,})", re.I)
# mera password raj@123 hai / पासवर्ड है राज123 / password \n raj@123
_SAY_PASS = re.compile(rf"((?<![\w])(?:{_PASS})[ \t]*(?:(?:is|hai|h|ye hai|yeh hai|rakha hai|है|ye|yeh|:)[ \t]+)*(?P<nl>:?[ \t]*\r?\n\s*)?)"
                       r"(?P<v>[\"']?[^\s\"'|,()<>\[\]]{4,}[\"']?)(?P<rest>[ \t]*(?:\r?\n|$))?", re.I)
_PIN = re.compile(r"((?<![\w])(?:(?:upi|atm|card|login|mpin|m|t|debit card|credit card|screen|sim|tpin)?[ -]?pin|mpin|tpin|पिन|cvv2?|cvc2?|सीवीवी|"
                  r"card verification (?:value|code)|security code)(?![ -]?(?:code|कोड))(?:[ \t]+(?:number|no\.?|नंबर))?[ \t]*"
                  r"(?:(?:is|hai|है|ye|yeh|:|=|-)[ \t]*)*(?:\r?\n\s*)?)(\d{3,6}|\d(?: \d){2,5})(?![\d/]|[.,:-]\d|[ -]?(?:chat|tab|digit|item|message|din|day|baje))", re.I)

_OTP = re.compile(r"\botp\b|ओटीपी|ओ टी पी|\bo\.?t\.?p\.?(?=\W)|वेरिफिकेशन कोड|सत्यापन कोड|सुरक्षा कोड|"
                  r"\b(?:verification|security|log-?in|sign-?in|access|authentication|authenticator|authori[sz]ation|auth|confirmation|"
                  r"one[- ]time|single[- ]use|2fa|two-factor|2-step|secret|your|aapka|aapke|apka|tumhara|activation)[ -](?:\w+ )?"
                  r"(?:pass)?(?:code|कोड|pin|password)\b|\bpasscode\b|\bcode (?:is|hai)\b|(?:आपका|आपके) (?:\S+ )?कोड|\bis your (?:\S+ ){1,3}code\b", re.I)
_CODE = re.compile(r"(?<![\w.,/:₹$€£-])(?<!\d[ -])(?:[A-Z]{1,3}-)?(\d{3}[ -]\d{3}|\d(?: \d){3,7}|\d{4,8})(?![\w/%]|[.,:-]\d|[ -]\d)")
# Numbers that are something else, by what stands before or after them.
_NOT_CODE = re.compile(r"(?:₹|\brs\.?|\binr|\busd|\$|€|£|\brupees?|\brupaye|रुपये|\border|\binvoice|\bbill|\bref\w*|\btxn|\btransaction|\ba/c|\baccount|"
                       r"\bending(?: in| with)?|\bcard|\bbooking|\bticket|\bticket|\btracking|\bawb|\bpnr|\bphone|\bmobile|\bcall|\bnumber on|\bto|\bof|\bfrom|"
                       r"\bjan\w*|\bfeb\w*|\bmar\w*|\bapr\w*|\bmay|\bjun\w*|\bjul\w*|\baug\w*|\bsep\w*|\boct\w*|\bnov\w*|\bdec\w*|#|\bid|\bin|\bsince|©)"
                       r"(?: ?(?:id|no\.?|number|nos?\.?|नंबर|of|is|hai))?[ :#.-]*$", re.I)
_NOT_CODE_AFTER = re.compile(r"\s*(?:/-|rs\b|rupees?|rupaye|रुपये|inr\b|usd\b|minutes?|mins?|hours?|seconds?|ghante|din\b|days?|people|users|km\b|mb\b|gb\b)", re.I)
_YEAR = re.compile(r"(?:19|20)\d\d")

_CARD = re.compile(r"(?<![\w.,/-])(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?:\1\d{3})?|\d{4}([ -])\d{6}\2\d{4,5})(?![\w/]|[.,-]\d)")
_CARD_KIND = re.compile(r"4(?:\d{12}|\d{15}|\d{18})|(?:5[1-5]|2[2-7])\d{14}|3[47]\d{13}|3(?:0[0-5]|[68]\d)\d{11}|35\d{14}|(?:6\d|8[12]|50)\d{14}")
_NOT_CARD = re.compile(r"(?:order|tracking|awb|invoice|imei|ref\w*|transaction|txn|utr|consignment|booking|ticket)(?: ?(?:id|no\.?|number))?[ :#.-]*$", re.I)
_PLAIN = {"str", "string", "none", "null", "true", "false", "required", "optional", "text", "input", "field", "password", "passwords", "show", "hide",
          "strong", "weak", "forgot", "change", "changed", "reset", "incorrect", "wrong", "invalid", "missing", "****", "galat", "sahi", "bool", "int"}


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (1 + i % 2)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _card(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m.group())
    ok = _CARD_KIND.fullmatch(digits) and _luhn(digits) and not _NOT_CARD.search(m.string[max(0, m.start() - 30):m.start()])
    return HIDDEN if ok else m.group()


def _phone(s: str) -> bool:
    return bool(re.fullmatch(r"\+?\d[\d -]{8,}", s))


def _set_pass(m: re.Match) -> str:
    v = m.group(2).strip("\"'")
    if v.lower().strip(".,;:!?") in _PLAIN or v.startswith(HIDDEN) or "(" in v or not re.search(r"\w", v):
        return m.group()
    return m.group(1) + HIDDEN


def _set_key(m: re.Match) -> str:
    v = m.group(2)
    mixed = re.search(r"\d", v) and re.search(r"[A-Za-z]", v)
    return m.group(1) + HIDDEN if not v.startswith(HIDDEN) and "(" not in v and (mixed or len(v) >= 20) else m.group()


def _say_pass(m: re.Match) -> str:
    v = m.group("v").strip("\"'")
    odd = re.search(r"\d", v) or re.search(r"\w[@#$%^&*!_+=]+\w", v)      # an ordinary word is no password: "password badlo"
    if not odd or v.startswith(HIDDEN) or _YEAR.fullmatch(v) or _phone(v) or re.fullmatch(r"\d+[/:.-]\d+.*|.*\.(?:txt|md|csv|pdf|docx?|xlsx?|pptx?|zip|json|png|jpe?g|kdbx)", v) or (m.group("nl") and m.group("rest") is None):
        return m.group()
    return m.group(1) + HIDDEN + (m.group("rest") or "")


def _otp(text: str) -> str:
    spans = set()
    for label in _OTP.finditer(text):
        a, b = max(0, label.start() - 70), min(len(text), label.end() + 130)
        for c in _CODE.finditer(text, a, b):
            num, before, after = c.group(1), text[max(0, c.start() - 24):c.start()], text[c.end():c.end() + 12]
            between = text[label.end():c.start()] if c.start() >= label.end() else text[c.end():label.start()]
            if c.start() < label.end() and c.end() > label.start():
                between = ""
            next_to = len(between) < 24 and not re.search(r"\d", between) and bool(re.fullmatch(r"(?:\W|is|hai|है|ye|yeh|your|aapka|code|number|as|the|use)*", between, re.I))
            if not next_to and (_NOT_CODE.search(before) or _NOT_CODE_AFTER.match(after) or _YEAR.fullmatch(num)):
                continue
            if next_to and _NOT_CODE_AFTER.match(after):
                continue
            line = text[text.rfind("\n", 0, c.start()) + 1:(text + "\n").find("\n", c.end())].strip()
            if re.search(r"[.!?।]\s", between) and line != c.group():      # another sentence: only when it stands alone
                continue
            spans.add((c.start(), c.end()))
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + HIDDEN + text[b:]
    return text


def hide(text: str) -> str:
    """`text` as the AI may see it."""
    if not text or len(text) < 4:
        return text
    text = _PRIVATE_KEY.sub(HIDDEN, text)
    text = _KEY.sub(HIDDEN, text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {HIDDEN}", text)
    text = _LOGIN_IN_LINK.sub(rf"\1{HIDDEN}", text)
    text = _CARD.sub(_card, text)
    text = _SET_PASS.sub(_set_pass, text)
    text = _SET_KEY.sub(_set_key, text)
    text = _otp(text)
    text = _PIN.sub(rf"\1{HIDDEN}", text)
    return _SAY_PASS.sub(_say_pass, text)
