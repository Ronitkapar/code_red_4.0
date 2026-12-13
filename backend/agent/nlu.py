"""Deterministic English / Hinglish / Hindi NLU for the offline receptionist engine.

Pure functions, no I/O. Extracts operational entities (department, doctor, times, name,
age, payer) and multi-label intents per clause. It never interprets symptoms — safety
is decided upstream by the dual gate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import config
from safety.dual_gate import normalize

# Devanagari digits -> ASCII.
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

DEPARTMENTS = {
    "Cardiology": r"cardiolog\w*|cardiac|cardio|heart (?:doctor|specialist|department)|dil ke doctor|हृदय|कार्डियो\w*",
    "General Medicine": r"general medicine|general physician|physician|medicine (?:department|opd)|जनरल",
    "Orthopedics": r"ortho\w*|haddi|bone doctor|हड्डी|ऑर्थो\w*",
    "Diagnostics / Pathology": r"diagnostic\w*|patholog\w*|lab test booking|blood test booking",
}
_DEPT_RX = {d: re.compile(rf"(?:{p})") for d, p in DEPARTMENTS.items()}

DOCTORS = {
    "doc_sharma": r"sharma|शर्मा",
    "doc_rao": r"rao|राव",
    "doc_nair": r"nair|नायर",
    "doc_patel": r"patel|पटेल",
    "doc_iyer": r"iyer|अय्यर",
}
_DOC_RX = {d: re.compile(rf"(?<![a-z])(?:{p})(?![a-z])") for d, p in DOCTORS.items()}
DOCTOR_DEPT = {"doc_sharma": "Cardiology", "doc_rao": "Cardiology", "doc_nair": "General Medicine",
               "doc_patel": "Orthopedics", "doc_iyer": "Diagnostics / Pathology"}

DAY_PARTS = {
    "morning": (r"subah|savere|morning|सुबह", ("09:00", "12:00")),
    "afternoon": (r"dopahar|dopeher|afternoon|दोपहर", ("12:00", "16:00")),
    "evening": (r"shaam|sham|evening|शाम", ("16:00", "19:30")),
}

_FRACTIONS = {"saade": 30, "sade": 30, "sava": 15, "sawa": 15, "paune": -15, "साढ़े": 30, "सवा": 15, "पौने": -15}

# One time mention: "11:30", "11.30 am", "10 baje", "4 pm", "saade 11", "dhai baje".
_TIME_RX = re.compile(
    r"(?:(?P<frac>saade|sade|sava|sawa|paune|साढ़े|सवा|पौने)\s+)?"
    r"(?P<h>\d{1,2})(?:[:.](?P<m>[0-5]\d))?\s*"
    r"(?P<suffix>a\.?m\.?|p\.?m\.?|baje|bje|o'?clock|बजे)?",
)
_SPECIAL_TIMES = {r"\bdhai\b|ढाई": "14:30", r"\bdedh\b|डेढ़": "13:30"}
_AFTER = re.compile(r"^\s*(?:ke\s+|k\s+)?(?:baad|bad|after|onwards|ke bad|के बाद|बाद)|^\s*(?:se\s+)?(?:aage|later)")
_BEFORE = re.compile(r"^\s*(?:se\s+|ke\s+)?(?:pehle|pahle|before|se pehle|से पहले|पहले)")
_NEG_AFTER = re.compile(r"^\s*(?:wala|vala|ka|ki)?\s*(?:nahi|nahin|not|no|mat|नहीं)\b")
_BEFORE_WORD = re.compile(r"(?:after|before)\s*$")

_NAME_RX = [
    re.compile(r"(?:mera naam|meraa naam|my name is|my name's|naam hai|name is|patient ka naam|patient name is)\s+"
               r"([a-z][a-z.]*(?:\s+[a-z][a-z.]*){0,2})", re.I),
    re.compile(r"(?:मेरा नाम|नाम)\s+([ऀ-ॿ]+(?:\s+[ऀ-ॿ]+){0,2}?)\s*(?:है|हैं|,|$)"),
]
_NAME_STOP = {"hai", "hain", "hoon", "hu", "and", "aur", "umar", "umr", "age", "main", "mai", "meri", "mera",
              "from", "se", "ji", "sir", "madam", "is", "i", "am", "years", "saal", "star", "self", "hdfc",
              "tpa", "insurance", "aged", "with", "ka", "ki", "ke", "number", "phone"}
_AGE_RX = [
    re.compile(r"(?:umar|umr|age|aayu|aged|उम्र|आयु)\D{0,8}?(\d{1,3})(?!\d)", re.I),
    re.compile(r"(?<!\d)(\d{1,3})\s*(?:saal|sal|years?|yrs?|y/o|yo|वर्ष|साल)\b", re.I),
]
PAYERS = [
    (r"star health", "Star Health TPA"),
    (r"hdfc ergo", "HDFC Ergo TPA"),
    (r"icici lombard", "ICICI Lombard TPA"),
    (r"self[\s-]?pay|cash|khud|apne paise|no insurance|बिना बीमा", "Self-Pay"),
    (r"\btpa\b|insurance|cashless|बीमा", "Insurance (TPA)"),
]
_PHONE_RX = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?([6-9](?:[\s-]?\d){9})(?!\d)")

# ---- intents (evaluated on normalised clause text)
_I = {
    "RESCHEDULE": r"reschedul\w*|shift|postpone|prepone|badal\w*|change (?:my |the )?(?:appointment|slot|time)|"
                  r"time change|move (?:my|the) appointment|aage kar|peeche kar|piche kar|बदल\w*|शिफ्ट",
    "CANCEL": r"cancel\w*|radd|रद्द",
    "BOOK": r"\bbook\w*|slot|milna hai|milna h|dikhana|consult\w*|checkup|check up|"
            r"appointment\s+(?:chahiye|chaahiye|lena|leni|book|fix|milega|mil sakta|karna|karwana|available)|"
            r"(?:need|want|get|take|like|book|schedule)\s+(?:an?\s+|another\s+|new\s+)?appointment|"
            r"appointment (?:with|for)|new appointment|अपॉइंटमेंट|बुक",
    "QUEUE_STATUS": r"queue|kitna wait|kitni der|wait time|waiting time|how long|mera number|token status|"
                    r"late hai|delay|late chal|time pe|time par|on time|samay par|running late|kab bulaenge|kab number|pahunch|reached|i'?m here|"
                    r"i am here|arrived|lobby mein|कितनी देर|पहुंच|"
                    # "what's my token / when is my appointment" = a lookup of the caller's own visit
                    r"\b(?:mera|meri|my|apna)\s+token\b|\btoken\s+(?:kya|number|no)\b|"
                    r"appointment\s+(?:kitne\s+baje|kis\s+time|kab)\s+(?:hai|h)\b|kitne\s+baje\s+(?:ka\s+)?(?:hai|h)\b|"
                    r"(?:what\s+time|when)\s+is\s+my\s+appointment|मेरा\s+टोकन|अपॉइंटमेंट\s+कितने\s+बजे",
    "REPORT_STATUS": r"report|result|रिपोर्ट",
    "BILLING": r"\bbill\w*|balance|outstanding|dues?\b|invoice|kitna paisa|kitne paise|kitna dena|payment status|"
               r"claim status|बिल",
    # Devanagari alternatives sit outside the \b group: matras aren't \w, so "हाँ\b" never matches.
    "AFFIRM": r"^(?:(?:haan|haa|han|ha|yes|yeah|yep|ok|okay|theek hai|thik hai|sure|ji|ji haan|chalega|done|"
              r"please do|kar do|kardo|book kar do)\b|(?:हाँ|हां|जी|ठीक है)(?=\s|$))",
    "DENY": r"^(?:(?:nahi|nahin|no|nope|mat|rehne do)\b|नहीं(?=\s|$))",
    "GREETING": r"^(?:(?:hello|hi|hey|namaste|namaskar|good (?:morning|afternoon|evening))\b|नमस्ते(?=\s|$))|"
                r"\b(?:is anyone there|anyone there|are you there|can you hear me|koi hai|sun rahe ho|sun rahi ho|"
                r"awaaz aa rahi|aawaz aa rahi)\b|कोई\s+है",
    "ARRIVED": r"pahunch gay\w*|pahuch gay\w*|reached|i'?m here|i am here|arrived|hospital (?:mein|me) hoon|पहुंच गय\w*",
}
_INTENT_RX = {k: re.compile(v) for k, v in _I.items()}
_POLICY_HINTS = re.compile(
    r"fasting|khali pet|khaali pet|paani|pani|water|prep\w*|tayyari|taiyari|document\w*|kagaz|papers?|id proof|"
    r"aadhaar|timing\w*|khulta|open|band|closed|kahan|kidhar|where|floor|parking|pharmacy|canteen|cafeteria|"
    r"visitor|attendant|visiting|ultrasound|tmt|treadmill|stress test|cashless|pre ?auth\w*|walk ?in|lift|"
    r"wheelchair|policy|charges?|fees?|turnaround|kitne ghante|kab tak|how many hours|tea|coffee|chai|"
    r"खाली पेट|पानी|कहाँ|कहां|दस्तावेज|फास्टिंग|ओपीडी|समय|पार्किंग|फार्मेसी|फ़ार्मेसी|बीमा|कागजात|कागज़ात|उपवास|आपातकाल|इमरजेंसी|विजिटर|वार्ड|अल्ट्रासाउंड"
)
_QUESTION = re.compile(r"\?|\b(?:kya|kaise|kab|kahan|kitne|kitna|what|where|when|how|can i|should i|do i|is it|"
                       r"are there|zaroori|allowed|kyun|why)\b|क्या|कब|कहाँ|कैसे")
_REPORT_POLICY = re.compile(r"kab tak|how long|kitne ghante|kitna time|turnaround|how many hours|kitne din")
_BILLING_POLICY = re.compile(r"kaise|how|process|pre ?auth|cashless")
_CANCEL_POLICY = re.compile(r"policy|charge|fee|refund|free|kitne\s+ghante|2\s+hour|नियम|नीति|शुल्क|फीस|फ़ीस")
_BOOK_VERB = re.compile(r"\bbook\b|kar do|kardo|kar dijiye|kar dein|confirm|lock|fix kar|le lo|chahiye|"
                        r"rakh do|wala|vala|बुक|कर दो|कर दीजिए")


@dataclass
class TimeMention:
    hhmm: str
    rel: str | None = None   # after | before | None
    negated: bool = False


@dataclass
class Parsed:
    text: str
    norm: str
    intents: set[str] = field(default_factory=set)
    department: str | None = None
    doctor_id: str | None = None
    times: list[TimeMention] = field(default_factory=list)
    day_part: tuple[str, str] | None = None
    date: str | None = None
    name: str | None = None
    age: int | None = None
    payer: str | None = None
    phone: str | None = None
    booking_verb: bool = False
    is_question: bool = False
    policy_clauses: list[str] = field(default_factory=list)

    @property
    def wanted_times(self) -> list[TimeMention]:
        return [t for t in self.times if not t.negated]

    @property
    def excluded(self) -> set[str]:
        return {t.hhmm for t in self.times if t.negated}


def _to_24h(h: int, m: int, suffix: str | None, day_part: str | None) -> str | None:
    suffix = (suffix or "").replace(".", "").lower()
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    if suffix.startswith("p") and h < 12:
        h += 12
    elif suffix.startswith("a") and h == 12:
        h = 0
    elif not suffix.startswith(("a", "p")) and h < 12:
        if day_part in ("afternoon", "evening") or 1 <= h <= 7:
            h += 12  # "4 baje" at a hospital OPD means 4 PM
    return f"{h:02d}:{m:02d}"


def parse_times(norm_text: str, day_part: str | None = None) -> list[TimeMention]:
    out: list[TimeMention] = []
    for rx, hhmm in _SPECIAL_TIMES.items():
        for m in re.finditer(rx, norm_text):
            out.append(TimeMention(hhmm))
    for m in _TIME_RX.finditer(norm_text):
        h, mins, suffix, frac = int(m.group("h")), m.group("m"), m.group("suffix"), m.group("frac")
        if not (mins or suffix or frac):
            continue  # a bare number ("46 saal", "2 hours") is not a time
        mm = int(mins) if mins else 0
        if frac:
            off = _FRACTIONS[frac]
            if off < 0:
                h, mm = h - 1, 60 + off
            else:
                mm = off
        hhmm = _to_24h(h, mm, suffix, day_part)
        if not hhmm:
            continue
        tail = norm_text[m.end():m.end() + 24]
        head = norm_text[max(0, m.start() - 12):m.start()]
        rel = "after" if _AFTER.search(tail) or re.search(r"after\s*$", head) else (
            "before" if _BEFORE.search(tail) or re.search(r"before\s*$", head) else None)
        out.append(TimeMention(hhmm, rel, bool(_NEG_AFTER.search(tail))))
    return out


_SENTENCE = re.compile(r"[^?.!;।]+[?.!;।]*")
_SUBCLAUSE_SPLIT = re.compile(r",\s*(?=\D)|\b(?:and|aur|also|plus|then|phir)\b|और")


def split_clauses(text: str) -> list[str]:
    """Split into clauses; a sentence's trailing '?' is kept on each of its sub-clauses."""
    out = []
    for sent in _SENTENCE.findall(text or ""):
        q = "?" if sent.rstrip().endswith("?") else ""
        body = sent.rstrip().rstrip("?.!;।")
        for c in _SUBCLAUSE_SPLIT.split(body):
            if c and c.strip():
                out.append(c.strip() + q)
    return out


_OPS = {"RESCHEDULE", "CANCEL", "BOOK", "QUEUE_STATUS", "REPORT_STATUS", "BILLING"}


def _clause_intents(clause_norm: str, raw_clause: str) -> set[str]:
    found = {k for k, rx in _INTENT_RX.items() if rx.search(clause_norm)}
    if "RESCHEDULE" in found or "CANCEL" in found:
        found.discard("BOOK")
    if "REPORT_STATUS" in found and _REPORT_POLICY.search(clause_norm):
        found.discard("REPORT_STATUS")
        found.add("POLICY_QUESTION")
    if "BILLING" in found and _BILLING_POLICY.search(clause_norm):
        found.discard("BILLING")
        found.add("POLICY_QUESTION")
    if "CANCEL" in found and _CANCEL_POLICY.search(clause_norm):
        found.discard("CANCEL")
        found.add("POLICY_QUESTION")
    ops = found & _OPS
    if not ops:
        if _POLICY_HINTS.search(clause_norm):
            found.add("POLICY_QUESTION")
        elif "GREETING" in found:
            pass  # "Hello? Is anyone there?" is a presence check, not a hospital-policy question
        elif _QUESTION.search(raw_clause.lower()) and len(clause_norm.split()) >= 3:
            found.add("GENERIC_QUESTION")  # becomes a policy question only if nothing operational was asked
    return found


def parse(text: str) -> Parsed:
    raw = (text or "").translate(_DEV_DIGITS)
    norm = normalize(raw)
    # normalize() strips ':' — keep a time-friendly variant too.
    tnorm = re.sub(r"\s+", " ", raw.lower().replace("’", "'")).strip()
    p = Parsed(text=raw, norm=norm)

    for dept, rx in _DEPT_RX.items():
        if rx.search(norm):
            p.department = dept
            break
    for doc, rx in _DOC_RX.items():
        if rx.search(norm):
            p.doctor_id = doc
            p.department = p.department or DOCTOR_DEPT[doc]
            break

    part_name = None
    for name, (rx, window) in DAY_PARTS.items():
        if re.search(rx, norm):
            p.day_part, part_name = window, name
            break
    p.times = parse_times(tnorm, part_name)
    if re.search(r"\b(?:kal|tomorrow|aaj|today|parso)\b|कल|आज", norm):
        p.date = config.SEED_DATE  # the demo hospital has one seeded OPD day

    for rx in _NAME_RX:
        m = rx.search(raw)
        if m:
            words = []
            for w in m.group(1).split():
                if w.lower().strip(".") in _NAME_STOP:
                    break
                words.append(w.strip(".").capitalize() if w.isascii() else w)
            if words:
                p.name = " ".join(words)
                break
    for rx in _AGE_RX:
        m = rx.search(norm)
        if m and 0 < int(m.group(1)) <= 120:
            p.age = int(m.group(1))
            break
    for rx, label in PAYERS:
        if re.search(rx, norm):
            p.payer = label
            break
    m = _PHONE_RX.search(raw)
    if m:
        p.phone = re.sub(r"\D", "", m.group(1))

    generic: list[str] = []
    for clause in split_clauses(raw) or [raw]:
        cnorm = normalize(clause)
        ci = _clause_intents(cnorm, clause)
        if "POLICY_QUESTION" in ci:
            p.policy_clauses.append(clause.strip())
        if "GENERIC_QUESTION" in ci:
            ci.discard("GENERIC_QUESTION")
            generic.append(clause.strip())
        p.intents |= ci
    if generic and not (p.intents & _OPS) and not p.policy_clauses:
        p.policy_clauses = generic
        p.intents.add("POLICY_QUESTION")
    if p.name or p.age or p.payer:
        p.intents.add("PROVIDE_DETAILS")
    # "11:30 book kar do" without the word appointment/slot is still a booking request.
    p.booking_verb = bool(_BOOK_VERB.search(norm))
    p.is_question = bool(_QUESTION.search(raw.lower())) or "koi slot" in norm
    return p
