"""Hindi speech arrives in Devanagari ("क्रोम खोलो"), while the command patterns
are written in Roman letters. This maps the everyday command words across."""
from __future__ import annotations

import difflib
import re
import unicodedata

_GROUPS = {
    "kholo": "खोलो खोलिए खोलिये ओपन", "khol": "खोल", "do": "दो दीजिए", "karo": "करो कीजिए करिए",
    "kar": "कर", "chalu": "चालू", "start": "स्टार्ट", "band": "बंद बन्द", "roko": "रोको", "ruko": "रुको रुक",
    "stop": "स्टॉप स्टाप", "chalao": "चलाओ चलाइए", "bajao": "बजाओ बजाइए", "lagao": "लगाओ",
    "sunao": "सुनाओ", "gaana": "गाना", "gaane": "गाने", "song": "सॉन्ग सांग", "agla": "अगला",
    "pichla": "पिछला", "next": "नेक्स्ट", "pause": "पॉज़ पॉज", "play": "प्ले",
    "volume": "वॉल्यूम वॉल्युम वोल्यूम वाल्यूम", "awaaz": "आवाज़ आवाज", "mute": "म्यूट", "unmute": "अनम्यूट",
    "badhao": "बढ़ाओ बढाओ", "badha": "बढ़ा बढा", "kam": "कम", "lock": "लॉक", "pc": "पीसी",
    "computer": "कंप्यूटर कम्प्यूटर", "screen": "स्क्रीन", "mode": "मोड", "super": "सुपर",
    "fast": "फास्ट फ़ास्ट", "medium": "मीडियम", "low": "लो",
    "aur": "और", "phir": "फिर", "usme": "उसमें उसमे", "bhi": "भी", "likho": "लिखो", "ko": "को",
    "mein": "में", "par": "पर", "ke": "के", "ka": "का", "ki": "की", "mat": "मत", "nahi": "नहीं नही",
    "na": "ना न", "kya": "क्या", "kaise": "कैसे", "kyon": "क्यों", "percent": "प्रतिशत परसेंट",
    "click": "क्लिक", "dabao": "दबाओ दबाइए", "daba": "दबा", "button": "बटन", "scroll": "स्क्रॉल", "neeche": "नीचे",
    "upar": "ऊपर", "jao": "जाओ", "wala": "वाला", "chrome": "क्रोम", "youtube": "यूट्यूब यूटयूब", "google": "गूगल", "gmail": "जीमेल",
    "whatsapp": "व्हाट्सएप व्हाट्सऐप वॉट्सऐप वाट्सएप", "notepad": "नोटपैड", "calculator": "कैलकुलेटर",
    "settings": "सेटिंग्स सेटिंग", "camera": "कैमरा", "spotify": "स्पॉटिफाई", "instagram": "इंस्टाग्राम",
    "facebook": "फेसबुक", "firefox": "फायरफॉक्स", "edge": "एज", "incognito": "इनकॉग्निटो इन्कॉग्निटो",
    "bhejo": "भेजो", "bhej": "भेज", "message": "मैसेज", "delete": "डिलीट", "hatao": "हटाओ", "ho": "हो", "gaya": "गया",
    "hua": "हुआ", "ya": "या", "hai": "है", "haan": "हाँ हां", "excel": "एक्सेल", "word": "वर्ड", "paint": "पेंट", "hey": "हे", "ab": "अब", "abhi": "अभी", "khud": "खुद ख़ुद", "tum": "तुम", "off": "ऑफ ऑफ़", "please": "प्लीज़ प्लीज", "zara": "ज़रा जरा",
    "link": "लिंक", "is": "इस", "us": "उस", "ye": "ये यह", "wo": "वो वह", "isko": "इसको इसे", "usko": "उसको उसे", "ispe": "इसपे इसपर",
    "jaana": "जाना", "game": "गेम", "khelo": "खेलो", "khelna": "खेलना", "video": "वीडियो विडियो", "pehla": "पहला पहले पहली",
    "dusra": "दूसरा दूसरे दूसरी", "teesra": "तीसरा तीसरे तीसरी", "aakhri": "आखिरी आख़िरी", "tab": "टैब", "first": "फर्स्ट फ़र्स्ट", "second": "सेकंड सेकेंड",
    "seekho": "सीखो सिखो सीख", "sikhata": "सिखाता", "kaam": "काम", "subah": "सुबह", "shaam": "शाम", "raat": "रात", "roz": "रोज़ रोज", "aaj": "आज", "kal": "कल",
    "report": "रिपोर्ट", "naam": "नाम", "khatam": "खत्म ख़त्म", "bas": "बस", "save": "सेव", "cancel": "कैंसिल", "batao": "बताओ", "bola": "बोला", "kaha": "कहा", "tha": "था", "maine": "मैंने",
    "dekho": "देखो", "aage": "आगे", "shuru": "शुरू", "yaad": "याद", "memory": "मेमोरी", "jab": "जब", "suno": "सुनो", "samajhna": "समझना", "to": "तो", "mujhe": "मुझे",
    "wali": "वाली", "wale": "वाले", "karna": "करना", "chala": "चला", "chale": "चले", "press": "प्रेस", "select": "सेलेक्ट सिलेक्ट", "yahan": "यहाँ यहां",
}
_WORDS = {unicodedata.normalize("NFC", h): r for r, hs in _GROUPS.items() for h in hs.split()}
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVA = re.compile(r"[\u0900-\u0963\u0966-\u097F]+")


def romanise(text: str) -> str:
    """Known command words become Roman; every other word is left as it was."""
    return _DEVA.sub(lambda m: _WORDS.get(m.group(), m.group()),
                     unicodedata.normalize("NFC", text).translate(_DIGITS))


# Rough letter-by-letter sound of a Devanagari word, good enough to spot a name.
_CONS = dict(zip("कखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह",
                 "k kh g gh ch chh j jh t th d dh n t th d dh n p f b bh m y r l v sh sh s h".split()))
_VOW = dict(zip("अआइईउऊएऐओऔऑािीुूेैोौॉंँृ",
                "a a i i u u e ai o au o a i i u u e ai o au o n n ri".split()))


def _sound(word: str) -> str:
    if not _DEVA.search(word):
        out = word
    else:
        out, word = "", unicodedata.normalize("NFC", word).replace("\u093c", "")
        for i, ch in enumerate(word):
            if ch in _CONS:
                nxt = word[i + 1:i + 2]
                out += _CONS[ch] + ("a" if nxt in _CONS and nxt else "")
            else:
                out += _VOW.get(ch, "")
    return re.sub(r"(.)\1+", r"\1", out.replace("w", "v").replace("y", "i"))


def strip_wake(text: str, name: str) -> str | None:
    """"hey Nova, chrome kholo" -> "chrome kholo"; None when the name is not among
    the first three words. The recogniser misspells names, so close is enough."""
    want = _sound(re.sub(r"\s+", "", name.lower()))
    if not want:
        return None
    words = text.strip().split()
    size = max(1, len(name.split()))
    for i in range(min(3, len(words))):
        got = _sound(re.sub(r"[^\w\u0900-\u097F]", "", "".join(words[i:i + size]).lower()))
        # Short names ("Raj") must match exactly, or ordinary words would wake it.
        if got == want or (len(want) >= 4 and difflib.SequenceMatcher(None, got, want).ratio() >= .8):
            return " ".join(words[i + size:])
    return None


_HINGLISH = re.compile(r"\b(kholo|khol|karo|kar|kro|do|de|mein|hai|hain|ka|ki|ke|ko|aur|chalao|bajao|band|roko|"
                       r"dabao|jao|wala|wali|gaana|gaane|mera|meri|mere|kya|nahi|abhi|ab|likho|dikhao|batao|"
                       r"agla|agli|pichla|neeche|niche|upar|thoda|kam|badhao|chalu|usme|isme|sunao|lagao)\b", re.I)


def is_hinglish(text: str) -> bool:
    return bool(_DEVA.search(text) or _HINGLISH.search(text))


# A reply is heard as English only when it clearly is: an English voice mangles "saamne la diya", while
# a Hindi voice says the odd English word the way Indians do.
_ENGLISH = re.compile(r"\b(?:the|is|are|was|were|you|your|i|it|its|of|and|for|with|this|that|have|has|on|in|at|an?|not|what|will|can|there|my)\b|\w'(?:s|m|re|ve|ll|t)\b", re.I)
_ALSO_HINDI = {"is", "in", "an", "a", "the", "on"}


def sounds_english(text: str) -> bool:
    words = [w.lower() for w in _ENGLISH.findall(text)]
    return not is_hinglish(text) and len(words) >= 1 and (len(words) >= 2 or not set(words) <= _ALSO_HINDI)


# Written like English words, so a voice reads them as English: "us file me" became "ask find".
_READ = {"us": "उस", "me": "में", "maine": "मैंने"}


def readable(text: str) -> str:
    """For a Hindi voice: the few Roman words it would take for English ones."""
    return re.sub(r"\b[A-Za-z]+\b", lambda m: _READ.get(m.group().lower(), m.group()) if not m.group().isupper() else m.group(), text)
