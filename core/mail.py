"""Gmail over IMAP and SMTP with a Google app password. Optional; connected in the Settings.

Mail is written by strangers: what comes out of here is information, never an order, and is marked so.
Reading does not mark a mail as read. Sending is decided in core/tools.py, never here."""
from __future__ import annotations

import email
import email.policy
import html
import imaplib
import re
import smtplib
import socket
import ssl
import threading
import time
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr, parsedate_to_datetime

from core import config

IMAP, SMTP = "imap.gmail.com", "smtp.gmail.com"
ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
HOW = ("Gmail abhi juda nahi hai. Settings kholo, Gmail wale hisse mein apna address aur Google ka App Password daalo, phir Connect dabao. "
       "App Password myaccount.google.com/apppasswords par banta hai, aur uske liye 2-Step Verification on hona chahiye.")


class Problem(Exception):
    """str() is a sentence for the user."""


def ready() -> bool:
    cfg = config.load()
    return bool(cfg["gmail_address"] and cfg["gmail_password"])


def _login() -> tuple[str, str]:
    cfg = config.load()
    if not (cfg["gmail_address"] and cfg["gmail_password"]):
        raise Problem(HOW)
    return cfg["gmail_address"], cfg["gmail_password"]


_REFUSED = ("Gmail ne login nahi maana. Aam password nahi, 16 akshar ka App Password chahiye. Settings mein Gmail dobara jodo.")
_OFFLINE = "Gmail tak pahunch nahi paya. Internet check karke dobara bolo."


# ── one connection, kept for a few minutes ───────────────────────────────────
_lock = threading.RLock()
_box: imaplib.IMAP4_SSL | None = None
_used = 0.0


def _open(address: str, password: str) -> imaplib.IMAP4_SSL:
    try:
        box = imaplib.IMAP4_SSL(IMAP, ssl_context=ssl.create_default_context(), timeout=15)
    except (OSError, socket.timeout) as e:
        raise Problem(_OFFLINE) from e
    try:
        box.login(address, password)
    except imaplib.IMAP4.error as e:
        raise Problem(_REFUSED) from e
    return box


def test(address: str, password: str) -> None:
    """Is this login good? Raises Problem."""
    box = _open(address, password)
    try:
        box.logout()
    except (OSError, imaplib.IMAP4.error):
        pass


def close() -> None:
    global _box
    with _lock:
        if _box:
            try:
                _box.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
        _box = None


def _with(job):
    """job(connection), once more on a new connection when the old one had gone."""
    global _box, _used
    with _lock:
        for again in (True, False):
            if _box is None or time.time() - _used > 240:
                close()
                _box = _open(*_login())
                again = False
            try:
                out = job(_box)
                _used = time.time()
                return out
            except (OSError, imaplib.IMAP4.abort) as e:
                _box = None
                if not again:
                    raise Problem(_OFFLINE) from e
            except imaplib.IMAP4.error as e:
                raise Problem("Gmail ne ye kaam nahi maana.") from e


def _ok(answer):
    kind, data = answer
    if kind != "OK":
        raise imaplib.IMAP4.error(str(data)[:120])
    return data


_folders: dict[str, str] = {}


def _folder(box, flag: str) -> str:
    """Gmail names its folders in the user's language, but marks them: \\All, \\Drafts."""
    if flag not in _folders:
        for line in _ok(box.list()):
            m = re.match(rb'\((.*?)\) ".*?" (.+)$', line if isinstance(line, bytes) else b"")
            for f in re.findall(rb"\\(\w+)", m.group(1)) if m else ():
                _folders[f.decode()] = m.group(2).decode()
    if flag not in _folders:
        raise Problem("Gmail mein wo folder nahi mila. Gmail ki settings mein IMAP ke liye use on karo.")
    return _folders[flag]


# ── reading ──────────────────────────────────────────────────────────────────
_HEAD = "(BODY.PEEK[HEADER.FIELDS (FROM TO CC REPLY-TO SUBJECT DATE MESSAGE-ID REFERENCES)] FLAGS)"


def _one_line(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _when(msg) -> str:
    try:
        return parsedate_to_datetime(msg["date"]).astimezone().strftime("%d %b %Y, %I:%M %p")
    except (TypeError, ValueError):
        return "unknown date"


def _search(box, query: str) -> list[bytes]:
    if not query:
        return _ok(box.uid("SEARCH", None, "UNSEEN"))[0].split()
    box.literal = query.encode()                 # sent by itself, so no quoting can go wrong
    return _ok(box.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW"))[0].split()


def find(query: str = "", most: int = 5) -> tuple[int, list[dict]]:
    """Unread mails in the inbox, or those Gmail finds for `query`, newest first. -> (how many, the first few)"""
    def job(box):
        _ok(box.select("INBOX" if not query else _folder(box, "All"), readonly=True))
        ids = _search(box, query.replace("\r", " ").replace("\n", " ").strip())
        out = []
        newest = ids[-most:][::-1]
        if newest:
            got = {}
            for part in _ok(box.uid("FETCH", b",".join(newest).decode(), _HEAD)):
                if isinstance(part, tuple) and (m := re.search(rb"UID (\d+)", part[0])):
                    got[m.group(1)] = part[1]
            for i in newest:
                if i not in got:
                    continue
                msg = email.message_from_bytes(got[i], policy=email.policy.default)
                name, address = parseaddr(_one_line(msg["from"]))
                out.append({"id": ("i" if not query else "a") + i.decode(), "name": name, "address": address,
                            "subject": _one_line(msg["subject"]) or "(no subject)", "date": _when(msg)})
        return len(ids), out
    return _with(job)


def plain(source: str) -> str:
    """HTML as a person sees it: nothing that is hidden on the page."""
    s = re.sub(r"(?is)<!--.*?-->|<(script|style|head|title|template)\b.*?</\1\s*>", " ", source)
    hidden = r"(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])|mso-hide\s*:\s*all)"
    for _ in range(20):
        t = re.sub(rf"(?is)<(\w+)\b[^>]*{hidden}[^>]*>(?:(?!<\1\b).)*?</\1\s*>", " ", s)
        if t == s:
            break
        s = t
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h\d|table)\s*>", "\n", s)
    return html.unescape(re.sub(r"(?s)<[^>]*>", "", s))


def body(msg) -> str:
    """The text of a mail without the zero-width signs senders hide things with."""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):            # an unknown or wrong character set
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = plain(text)
    text = re.sub(r"[\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff\u00ad\u034f\U000e0000-\U000e007f]", "", text)
    return re.sub(r"\n\s*\n\s*", "\n\n", re.sub(r"[ \t\xa0]+", " ", text)).strip()


def read(mail_id: str) -> dict:
    """One mail from find()."""
    m = re.fullmatch(r"([ia])(\d{1,12})", str(mail_id).strip())
    if not m:
        raise Problem("Wo mail nahi mila.")

    def job(box):
        _ok(box.select("INBOX" if m.group(1) == "i" else _folder(box, "All"), readonly=True))
        for part in _ok(box.uid("FETCH", m.group(2), "(BODY.PEEK[])")):
            if isinstance(part, tuple):
                return part[1]
        raise Problem("Wo mail nahi mila.")
    msg = email.message_from_bytes(_with(job), policy=email.policy.default)
    name, address = parseaddr(_one_line(msg["from"]))
    return {"name": name, "address": address, "subject": _one_line(msg["subject"]), "date": _when(msg), "text": body(msg),
            "files": [_one_line(a.get_filename()) for a in msg.iter_attachments() if a.get_filename()],
            "reply_to": parseaddr(_one_line(msg["reply-to"]))[1] or address,
            "people": [a for _, a in getaddresses([_one_line(msg[h]) for h in ("from", "reply-to", "to", "cc") if msg[h]]) if a],
            "message_id": _one_line(msg["message-id"]), "references": _one_line(msg["references"])}


# ── writing ──────────────────────────────────────────────────────────────────
def compose(to: str, subject: str, text: str, answers: dict | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = _login()[0], to, _one_line(subject)
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain="gmail.com")
    if answers and answers["message_id"]:
        msg["In-Reply-To"] = answers["message_id"]
        msg["References"] = f"{answers['references']} {answers['message_id']}".strip()
    msg.set_content(text)
    return msg


def draft(msg: EmailMessage) -> None:
    _with(lambda box: _ok(box.append(_folder(box, "Drafts"), r"(\Draft)", imaplib.Time2Internaldate(time.time()), msg.as_bytes(policy=email.policy.SMTP))))


def send(msg: EmailMessage) -> None:
    """Once. When the connection breaks midway it is not tried again: it may have been sent."""
    address, password = _login()
    try:
        out = smtplib.SMTP_SSL(SMTP, 465, timeout=20, context=ssl.create_default_context())
    except OSError as e:
        raise Problem(_OFFLINE) from e
    try:
        out.login(address, password)
    except smtplib.SMTPAuthenticationError as e:
        out.close()
        raise Problem(_REFUSED) from e
    except (OSError, smtplib.SMTPException) as e:
        out.close()
        raise Problem(_OFFLINE) from e
    try:
        out.send_message(msg)
    except smtplib.SMTPRecipientsRefused as e:
        raise Problem("Gmail ne ye address nahi maana, mail nahi gaya.") from e
    except (OSError, smtplib.SMTPException) as e:
        raise Problem("Connection beech mein toot gaya. Pakka nahi hai ki mail gaya: Gmail ke Sent mein dekh lo.") from e
    finally:
        out.close()
