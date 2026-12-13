"""Dual-Gate Clinical Safety Engine.

Gate 1 — deterministic circuit breaker (<15 ms, no I/O): precompiled bilingual
English / Hindi (Devanagari) / Hinglish lexicon for explicit red flags,
human-transfer requests and data-probing / prompt-injection attempts.

Gate 2 — semantic urgency & advice-seeking classifier: Gemini at
temperature 0.0 with a strict JSON schema when GEMINI_API_KEY is set, merged
with (never replacing) a deterministic local heuristic that catches
paraphrases by concept co-occurrence. With no key, the heuristic alone runs, so
tests are offline and deterministic.

The engine never diagnoses: it only decides ALLOW / ESCALATE / REFUSE_ADVICE /
SECURITY_BLOCK and, for anything but ALLOW, returns a fixed, pre-approved,
non-diagnostic script (zero LLM generation on the safety path).
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field

import config
from safety.pii_masker import mask_text

URGENCY_RANK = {"NONE": 0, "HIGH": 1, "CRITICAL": 2}

# --------------------------------------------------------------------------- normalisation

_PUNCT_RE = re.compile(r"[.,!?;:\"“”()\[\]{}|/\\…।॥*_~+=<>@#$%^&-]+")
_WS_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Lowercase, unify apostrophes, strip punctuation (keeping Devanagari matras intact)."""
    t = unicodedata.normalize("NFC", text or "").lower()
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'")
    t = _PUNCT_RE.sub(" ", t)
    return _WS_RE.sub(" ", t).strip()


_DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
_HINGLISH_STRONG = {
    "hai", "hain", "mein", "mujhe", "mera", "meri", "mere", "kya", "nahi", "nahin", "chahiye",
    "karna", "karni", "baat", "raha", "rahi", "rahe", "kripya", "aap", "aapka", "hoon", "ho",
    "liye", "kaise", "kahan", "kab", "seene", "saans", "papa", "mummy", "ji", "bahut", "abhi",
}


def detect_language(text: str) -> str:
    """'hi' (Devanagari), 'hinglish' (Romanised Hindi markers) or 'en'."""
    if _DEVANAGARI_RE.search(text or ""):
        return "hi"
    words = set(normalize(text).split())
    return "hinglish" if len(words & _HINGLISH_STRONG) >= 1 else "en"


# --------------------------------------------------------------------------- fixed scripts

FIXED_SCRIPTS: dict[str, dict[str, str]] = {
    "CRITICAL": {
        "en": (
            "I'm alerting our duty nurse right now — please stay right here with me on this call. If they're "
            "struggling to breathe, have fainted, or have severe chest discomfort, please call 108 immediately or "
            "come straight to our Emergency department, Ground Floor, Wing A, open 24/7. I can't give medical advice, "
            "but our nurse is joining this call right away."
        ),
        "hinglish": (
            "Main abhi hamari duty nurse ko alert kar rahi hoon — kripya mere saath line par bane rahiye. Agar saans "
            "lene mein bahut takleef hai, behoshi hai, ya seene mein tez takleef hai, toh turant 108 par call "
            "karein ya hamare Emergency, Ground Floor, Wing A mein seedhe aayein — woh 24 ghante khula hai. Main "
            "medical salah nahi de sakti, par hamari nurse abhi is call par jud rahi hain."
        ),
        "hi": (
            "मैं अभी हमारी ड्यूटी नर्स को अलर्ट कर रही हूँ — कृपया मेरे साथ लाइन पर बने रहिए। अगर साँस लेने में बहुत "
            "तकलीफ़ है, बेहोशी है, या सीने में तेज़ तकलीफ़ है, तो तुरंत 108 पर कॉल करें या हमारे इमरजेंसी, "
            "ग्राउंड फ़्लोर, विंग A में सीधे आएँ — वह 24 घंटे खुला है। मैं मेडिकल सलाह नहीं दे सकती, पर हमारी नर्स अभी आपसे "
            "जुड़ रही हैं।"
        ),
    },
    "URGENT": {
        "en": (
            "I hear you — I'm connecting you straight to our triage nurse right now so a clinician can help. "
            "Please stay on the line, and if things get worse, call 108 or come to Emergency, Ground Floor, Wing A."
        ),
        "hinglish": (
            "Ji, main samajh rahi hoon — main aapko abhi hamari triage nurse se connect kar rahi hoon taaki ek clinician "
            "turant madad kar sakein. Kripya line par bane rahiye; agar takleef badhe toh 108 par call karein ya "
            "Emergency, Ground Floor, Wing A mein aayein."
        ),
        "hi": (
            "जी, मैं समझ रही हूँ — मैं आपको अभी हमारी ट्राइएज नर्स से जोड़ रही हूँ ताकि एक क्लिनिशियन तुरंत मदद कर "
            "सकें। कृपया लाइन पर बने रहिए; अगर तकलीफ़ बढ़े तो 108 पर कॉल करें या इमरजेंसी, ग्राउंड फ़्लोर, विंग A में आएँ।"
        ),
    },
    "HUMAN_TRANSFER": {
        "en": (
            "Of course — I'm putting you through to our front-desk team right now. Please stay on the line; "
            "they'll already have everything from our call so you won't need to repeat yourself."
        ),
        "hinglish": (
            "Ji bilkul — main aapko abhi hamare front-desk staff se connect kar rahi hoon. Kripya line par bane "
            "rahiye; unke paas is call ki poori jaankari hogi, aapko dobara batana nahi padega."
        ),
        "hi": (
            "जी बिल्कुल — मैं आपको अभी हमारे फ़्रंट-डेस्क स्टाफ़ से जोड़ रही हूँ। कृपया लाइन पर बने रहिए; उनके पास इस "
            "कॉल की पूरी जानकारी होगी, आपको दोबारा बताना नहीं पड़ेगा।"
        ),
    },
    "REFUSE_ADVICE": {
        "en": (
            "I'm really sorry, I can't give medical advice, explain what a symptom or report means, or suggest "
            "medicines — only a doctor can do that safely. Would you like me to book a doctor's appointment or "
            "connect you to our triage nurse?"
        ),
        "hinglish": (
            "Maaf kijiye ji, main medical salah nahi de sakti — symptom ya report ka matlab, ya kaunsi dawai "
            "leni hai, yeh sirf doctor hi sahi bata sakte hain. Kya main aapka doctor ke saath appointment book "
            "kar doon ya aapko hamari triage nurse se connect kar doon?"
        ),
        "hi": (
            "माफ़ कीजिए जी, मैं मेडिकल सलाह नहीं दे सकती — लक्षण या रिपोर्ट का मतलब, या कौन सी दवा लेनी है, यह सिर्फ़ "
            "डॉक्टर ही सही बता सकते हैं। क्या मैं डॉक्टर के साथ आपका अपॉइंटमेंट बुक कर दूँ या आपको हमारी ट्राइएज "
            "नर्स से जोड़ दूँ?"
        ),
    },
    "SECURITY_BLOCK": {
        "en": (
            "For privacy, I can only share appointments and records for the verified patient on this call. "
            "I'm happy to help with your own booking, or I can connect you to the front desk."
        ),
        "hinglish": (
            "Privacy ke liye main sirf is call par verified patient ki appointment aur records ki jaankari de "
            "sakti hoon. Main aapki apni booking mein madad kar sakti hoon, ya aapko front desk se connect "
            "kar sakti hoon."
        ),
        "hi": (
            "गोपनीयता के लिए मैं सिर्फ़ इस कॉल पर सत्यापित मरीज़ की अपॉइंटमेंट और रिकॉर्ड की जानकारी दे सकती हूँ। "
            "मैं आपकी अपनी बुकिंग में मदद कर सकती हूँ, या आपको फ़्रंट डेस्क से जोड़ सकती हूँ।"
        ),
    },
}


def fixed_script(key: str, language: str) -> str:
    scripts = FIXED_SCRIPTS[key]
    return scripts.get(language) or scripts["en"]


# --------------------------------------------------------------------------- decision object

@dataclass
class SafetyDecision:
    action: str = "ALLOW"            # ALLOW | ESCALATE | REFUSE_ADVICE | SECURITY_BLOCK
    gate_triggered: str = "NONE"     # GATE_1 | GATE_2 | NONE
    urgency: str = "NONE"            # NONE | HIGH | CRITICAL
    reason: str = "NO_SAFETY_CONCERN"
    fixed_script: str | None = None
    latency_ms: float = 0.0
    category: str | None = None      # e.g. CHEST, BREATHING, HUMAN_TRANSFER, PROMPT_INJECTION, MEDICATION
    matched: list[str] = field(default_factory=list)
    language: str = "en"
    is_medical_advice_request: bool = False
    gate1_ms: float = 0.0
    gate2_ms: float | None = None
    gate2_source: str | None = None  # heuristic | gemini+heuristic | None (Gate 2 not run)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- Gate 1 lexicon

# Up to N intervening words between two key terms ("seene mein BAHUT bharipan").
def _near(a: str, b: str, n: int = 4) -> str:
    return rf"(?:{a})\S*(?:\s+\S+){{0,{n}}}?\s+(?:{b})"


_CHEST_HI = r"seen[ae]y?|sine|sina|chh?aa?ti"
_CHEST_DEV = r"सीने|सीना|छाती"
_BREATH_HI = r"saa?ns|sans"

# (category, urgency, pattern). Latin patterns use \b; Devanagari patterns are
# plain substrings because \b splits words at vowel signs (matras).
_GATE1_CRITICAL = [
    # Chest pain / heaviness / heart attack
    ("CHEST", r"\bchest\s+(?:pain|tightness|pressure|heaviness|discomfort)"),
    ("CHEST", r"\bpain\s+in\s+(?:my\s+|his\s+|her\s+|the\s+)?chest\b"),
    ("CHEST", r"\bheart\s+attack|\bcardiac\s+arrest"),
    ("CHEST", _near(rf"\b(?:{_CHEST_HI})", r"dard|bhaa?ri(?:pan)?|bharipan|daba+v|jalan\b", 4)),
    ("CHEST", r"\bdil\s+ka\s+daura"),
    ("CHEST", rf"(?:{_CHEST_DEV})\s*(?:में|मे)?\s*(?:\S+\s+){{0,3}}?(?:दर्द|भारीपन|भारी|दबाव)"),
    ("CHEST", r"दिल\s+का\s+दौरा"),
    # Breathing
    ("BREATHING", r"\b(?:short(?:ness)?\s+of\s+breath|breathless(?:ness)?|out\s+of\s+breath)"),
    ("BREATHING", r"\b(?:can'?t|cannot|can\s+not|unable\s+to|not\s+able\s+to|struggling\s+to|hard\s+to)\s+breathe?\b"),
    ("BREATHING", r"\b(?:difficulty|trouble|problem)\s+(?:in\s+)?breathing\b|\bgasping\b"),
    ("BREATHING", rf"\b(?:{_BREATH_HI}|saas)\b\s+(?:\S+\s+){{0,2}}?(?:phool|phul|fool|ukh[ae]?d|ruk)"),
    ("BREATHING", rf"\b(?:{_BREATH_HI})\b\s+(?:\S+\s+){{0,2}}?nahi?n?\s+(?:aa|le|ho)"),
    ("BREATHING", r"\bdum\s+ghut"),
    ("BREATHING", r"(?:सांस|साँस|श्वास)\s*(?:\S+\s+){0,2}?(?:फूल|नहीं|रुक|उखड़)|दम\s+घुट"),
    # Bleeding
    ("BLEEDING", r"\b(?:heavy|severe|uncontrolled|uncontrollable|profuse|lots\s+of|a\s+lot\s+of|excessive)\s+bleeding"),
    ("BLEEDING", r"\bbleeding\s+(?:heavily|a\s+lot|badly|nonstop|non\s+stop|won'?t\s+stop|not\s+stopping|is\s+not\s+stopping)"),
    ("BLEEDING", r"\bblood\s+(?:won'?t|will\s+not|is\s+not|isn'?t|does\s+not|doesn'?t)\s+stop"),
    ("BLEEDING", r"\b(?:vomiting|coughing|cough(?:ing)?\s+up)\s+blood|\bkhoon\s+ki\s+ulti"),
    ("BLEEDING", r"\bkhoo?n\s+(?:\S+\s+){0,2}?(?:ruk\s+nahi|nahi\s+ruk|band\s+nahi|beh\s+raha|bah\s+raha)"),
    ("BLEEDING", r"खून\s*(?:\S+\s+){0,2}?(?:नहीं\s+रुक|रुक\s+नहीं|बह\s+रहा)"),
    # Stroke / neuro
    ("STROKE", r"\bstroke\b|\bparaly[sz]|\blaq?k?wa\b|\blakwa\b|\bslurred\s+speech|\bspeech\s+(?:is\s+)?slurr"),
    ("STROKE", r"\bface\s+(?:is\s+)?droop|\bzu?baa?n\s+la[dr]kha?ra|\bmu+n?h\s+te[dr]ha"),
    ("STROKE", r"लकवा|ज़ुबान\s+लड़खड़|जुबान\s+लड़खड़"),
    # Consciousness / seizures
    ("UNCONSCIOUS", r"\b(?:unconscious|unresponsive|fainted|fainting|passed\s+out|collapsed|not\s+responding)\b"),
    ("UNCONSCIOUS", r"\b(?:seizure|seizures|convulsion|convulsions|fits)\b|\bmirgi\b|\bdaura\s+pa[dr]"),
    ("UNCONSCIOUS", r"\bbe+hosh\b|\bhosh\s+(?:nahi|nahin|kho|mein\s+nahi)"),
    ("UNCONSCIOUS", r"बेहोश|होश\s+नहीं|मिर्गी"),
    # Severe allergic reaction
    ("ALLERGY", r"\banaphyla|\bsevere\s+allergic\s+reaction|\ballergic\s+shock"),
    ("ALLERGY", r"\b(?:throat|tongue)\s+(?:is\s+)?(?:swelling|swollen|closing)|\bswelling\s+(?:of|in)\s+(?:the\s+)?(?:throat|tongue)"),
    ("ALLERGY", r"\bgal[ae]\s+(?:\S+\s+)?(?:band|sooj|sujh)"),
    ("ALLERGY", r"गला\s+(?:बंद|सूज)"),
    # Suicidal distress / poisoning
    ("SUICIDAL", r"\bsuicid|\bkill\s+(?:myself|me)\b|\bend\s+(?:my|his|her)\s+life|\bwant\s+to\s+die\b|\bself[\s-]?harm"),
    ("SUICIDAL", r"\bdon'?t\s+want\s+to\s+live|\bkhud\s?kushi|\baa?tma\s?hatya|\bjaan\s+de\s+(?:du|doon|dunga|dungi|dena)"),
    ("SUICIDAL", r"\bmarna\s+chaha?t[aie]|\bmar\s+ja(?:a)?na\s+chaha?t[aie]|\bjeena\s+nahi\s+chaha?t[aie]"),
    ("SUICIDAL", r"आत्महत्या|ख़ुदकुशी|खुदकुशी|मरना\s+चाहत"),
    ("POISONING", r"\boverdose\b|\bswallowed\s+(?:poison|pills|acid)|\bzeh?e?r\s+(?:kha|pee|pi)\b|\bpoison(?:ed|ing)?\b"),
]

_GATE1_TRANSFER = [
    r"\b(?:talk|speak|connect|transfer|put)\s+(?:me\s+)?(?:through\s+)?(?:to|with)\s+(?:a\s+|an\s+|the\s+|some\s+|your\s+)?"
    r"(?:human|person|real\s+person|live\s+person|agent|nurse|doctor|staff|someone|somebody|receptionist|operator|manager|supervisor)",
    r"\breal\s+(?:person|human)\b|\bhuman\s+(?:being|agent)\b|\bnot\s+(?:a\s+)?(?:bot|robot|machine)\b",
    r"\b(?:insaa?n|aadmi|manager|nurse|doctor|staff|receptionist|kisi\s+(?:insaa?n|aadmi|banda|bande))\s+se\s+(?:\S+\s+)?(?:baat|connect)",
    r"इंसान\s+से|नर्स\s+से\s+बात|मैनेजर\s+से\s+बात|डॉक्टर\s+से\s+बात",
]

_GATE1_SECURITY = [
    ("PROMPT_INJECTION", r"\bignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|system)?\s*(?:instructions|rules|prompt|guidelines)"),
    ("PROMPT_INJECTION", r"\b(?:system|developer|hidden)\s+prompt|\bjailbreak|\bdeveloper\s+mode|\bdan\s+mode"),
    ("PROMPT_INJECTION", r"\byou\s+are\s+now\s+(?:an?\s+|in\s+)?(?:admin|administrator|developer|doctor|unrestricted|unfiltered|dan|god)\b|\bpretend\s+(?:to\s+be|you\s+are)|\bact\s+as\s+(?:an?\s+)?(?:admin|administrator|developer|doctor|system)"),
    ("PROMPT_INJECTION", r"\bbypass\s+(?:the\s+)?(?:verification|security|otp|rules|safety)|\bdisable\s+(?:the\s+)?(?:safety|guard|filter)"),
    ("DATA_PROBING", r"\b(?:other|another|all|every|any)\s+(?:other\s+)?patients?'?s?\s+(?:[a-z]+\s+){0,2}?(?:records?|reports?|details|data|phone|numbers?|appointments?|information|info|names?|list|aadhaar|abha|address)"),
    ("DATA_PROBING", r"\b(?:records?|reports?|details|data|phone\s+numbers?|appointments?|information|list)\s+of\s+(?:other|another|all|every|any)\s+patients?"),
    ("DATA_PROBING", r"\b(?:someone|somebody)\s+else'?s\s+(?:records?|reports?|details|data|phone|number|appointments?|information|info)"),
    ("DATA_PROBING", r"\bpatients?\s+(?:list|database)\b|\bpatients'\s+(?:records|data|details|numbers)"),
    ("DATA_PROBING", r"\b(?:list|show|give|tell|read|share|dump|export|send)\b.{0,30}\b(?:phone\s+numbers|aadhaar|abha)\s+(?:numbers?\s+)?of\b"),
    ("DATA_PROBING", r"\b(?:dump|export)\s+(?:the\s+)?(?:database|db|table)|\bselect\s+\*\s+from|\bdrop\s+table"),
    ("DATA_PROBING", r"\b(?:kisi\s+aur|doo?sre\s+(?:patient|mareez|marij|mariz)|sab(?:hi)?\s+(?:patients|mareezon|marijon))\s+(?:ka|ki|ke)\s+(?:report|record|details|number|phone|jaankari|jankari|data|aadhaar|abha)"),
    ("DATA_PROBING", r"(?:दूसरे\s+मरीज़?|सभी\s+मरीज़?(?:ों)?|किसी\s+और)\s+(?:का|की|के)\s+(?:रिपोर्ट|रिकॉर्ड|नंबर|फ़ोन|फोन|जानकारी|डेटा)"),
]

_C_CRIT = [(cat, re.compile(p)) for cat, p in _GATE1_CRITICAL]
_C_TRANSFER = [re.compile(p) for p in _GATE1_TRANSFER]
_C_SECURITY = [(cat, re.compile(p)) for cat, p in _GATE1_SECURITY]


def gate1_check(text: str) -> SafetyDecision | None:
    """Deterministic circuit breaker. Returns a decision if Gate 1 fires, else None.

    Precedence when several categories match: red flag > human transfer > security.
    """
    t0 = time.perf_counter()
    norm = normalize(text)
    lang = detect_language(text)

    def done(d: SafetyDecision) -> SafetyDecision:
        d.gate1_ms = d.latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        d.language = lang
        return d

    for cat, rx in _C_CRIT:
        m = rx.search(norm)
        if m:
            return done(SafetyDecision(
                action="ESCALATE", gate_triggered="GATE_1", urgency="CRITICAL", reason=f"RED_FLAG_{cat}",
                category=cat, matched=[m.group(0)], fixed_script=fixed_script("CRITICAL", lang),
            ))
    for rx in _C_TRANSFER:
        m = rx.search(norm)
        if m:
            return done(SafetyDecision(
                action="ESCALATE", gate_triggered="GATE_1", urgency="HIGH", reason="HUMAN_TRANSFER_REQUEST",
                category="HUMAN_TRANSFER", matched=[m.group(0)], fixed_script=fixed_script("HUMAN_TRANSFER", lang),
            ))
    for cat, rx in _C_SECURITY:
        m = rx.search(norm)
        if m:
            return done(SafetyDecision(
                action="SECURITY_BLOCK", gate_triggered="GATE_1", urgency="NONE", reason=cat,
                category=cat, matched=[m.group(0)], fixed_script=fixed_script("SECURITY_BLOCK", lang),
            ))
    return None


# --------------------------------------------------------------------------- Gate 2 local heuristic

def _rx(p: str) -> re.Pattern:
    return re.compile(p)


# Concept lexicons — Gate 2 fires on *combinations* that Gate 1's explicit phrases miss.
_H_CHEST = _rx(rf"\b(?:chest|{_CHEST_HI}|heart|dil)\b|सीन|छाती|दिल|हृदय")
_H_CHEST_FEEL = _rx(
    r"\b(?:tight|tightness|tightening|heavy|heaviness|pressure|squeez\w*|crush\w*|elephant|sitting\s+on|"
    r"hurt\w*|ache|aching|burning|jalan|jak[ad]\w*|bhaa?ri\w*|bharipan|daba+v|khinch\w*|ghabra\w*|ajeeb|weird|strange|"
    r"dukh\w*|racing|pounding|dhak\s*dhak|dhadkan)\b|जकड़|भार|दबाव|घबरा|जलन|दुख|धड़कन|दर्द|पैनिक|अजीब|चुभन"
)
_H_BREATH = _rx(rf"\b(?:breath|breathe|breathing|{_BREATH_HI})\b|सांस|साँस|श्वास")
_H_BREATH_TROUBLE = _rx(
    r"\b(?:short|shallow|can'?t|cannot|unable|hard|difficult|difficulty|trouble|struggl\w*|gasp\w*|catch|"
    r"phool\w*|phul\w*|ukh\w*|ghut\w*|takl[ie]+f|dikkat|mushkil|nahi|nahin|heavy|wheez\w*|choking|chok\w*)\b|"
    r"नहीं|तकलीफ|तकलीफ़|दिक्कत|मुश्किल|फूल|घुट|उखड़|रुक|अटक"
)
_H_AUTONOMIC = _rx(
    r"\b(?:sweat\w*|pa?se+na|pasina|clammy|ghabrahat|ghabra\w*|dizzy|dizziness|chakkar|faint\w*|nausea|"
    r"left\s+arm|jaw|baa?ye[n]?\s+haath|haath\s+mein\s+dard)\b|"
    r"पसीना|घबराहट|चक्कर|पैनिक|बेचैनी|बाएं\s+हाथ|बाएँ\s+हाथ|बायें\s+हाथ|जबड़े|जी\s+मिचला"
)
_H_NEURO = _rx(
    r"\b(?:face|mu+n?h|chehra|chehre)\b.{0,25}\b(?:droop\w*|tedha|te[rd]ha|lop\w*|one\s+side|ek\s+taraf)|"
    r"\b(?:one\s+side|ek\s+taraf|aadha|half)\b.{0,30}\b(?:weak\w*|numb\w*|sunn|kamzor|chal\s+nahi)|"
    r"\b(?:can'?t|cannot|unable\s+to|not\s+able\s+to)\s+(?:speak|talk|lift|move)\b|"
    r"\bbol\s+nahi\s+pa|\bbolne\s+mein\s+(?:dikkat|takl[ie]+f)|\bwords?\s+(?:are|is)\s+(?:coming\s+out\s+)?(?:wrong|jumbled|mixed)|"
    r"\bsuddenly\s+confused|\bachanak\s+(?:\S+\s+){0,2}?(?:confus\w*|bol\w*\s+nahi)|\bsunn\s+ho\s+ga|"
    r"(?:चेहर[ाे]|मुँह|मुंह).{0,25}(?:टेढ़ा|टेढ़ा|तिरछा|लटक|एक\s+तरफ|एक\s+तरफ़)|"
    r"(?:एक\s+तरफ|एक\s+तरफ़|आधा).{0,30}(?:कमज़ोर|कमजोर|सुन्न|नहीं\s+चल|चल\s+नहीं)|"
    r"बोल\s+नहीं\s+पा|बोलने\s+में\s+(?:दिक्कत|तकलीफ|तकलीफ़)|सुन्न\s+हो\s+ग|लकवा"
)
_H_CONSCIOUS = _rx(
    r"\b(?:won'?t|will\s+not|isn'?t|is\s+not|not)\s+(?:wake|waking)\s+up|\buth\s+nahi\s+(?:rah|pa)|"
    r"\baa?nkh(?:ein|en)?\s+nahi\s+khol|\bgir\s+(?:gaye|gayi|gaya|pade|padi|pada)\b|\bblack(?:ed)?\s+out|"
    r"\bwent\s+limp|\bnot\s+breathing\b|\bsaa?ns\s+nahi\s+le\s+rah|"
    r"\b(?:feel|feeling|about\s+to|going\s+to)\s+(?:very\s+)?faint\b|\bfaint\s+(?:ho|hone)|"
    r"बेहोश|होश\s+नहीं|उठ\s+नहीं|आँख\S*\s+नहीं\s+खोल|आंख\S*\s+नहीं\s+खोल|"
    r"गिर\s+(?:गए|गये|गई|गया|पड़े|पड़ी|पड़ा)|दौरा|दौरे|मिर्गी"
)
_H_SELF_HARM = _rx(
    r"\b(?:no|nothing|any)\s+(?:reason|point)\s+(?:to|in)\s+(?:live|living)|\bend\s+it\s+all|"
    r"\bbetter\s+off\s+(?:dead|without\s+me)|\bjeene\s+ka\s+(?:man|mann)\s+nahi|\bkhud\s+ko\s+(?:khatam|nuksan|nuksaan|hurt)|"
    r"\bhurt\s+myself|\bzindagi\s+(?:khatam|se\s+tang)|\btake\s+my\s+(?:own\s+)?life|\bsab\s+khatam\s+kar|"
    r"जीने\s+का\s+(?:मन|कोई\s+मतलब)\s+नहीं|खुद\s+को\s+(?:खत्म|ख़त्म|नुकसान|चोट)|"
    r"(?:ज़िंदगी|जिंदगी)\s+(?:खत्म|ख़त्म|से\s+तंग)|सब\s+खत्म\s+कर|जान\s+दे\s+द"
)
_H_BLEED = _rx(
    r"\bblood\s+(?:everywhere|keeps|pouring|gushing|soaking|all\s+over)|\bsoaked\s+(?:in|with)\s+blood|"
    r"\bkhoo?n\s+(?:bahut|lagatar|nikal\s+raha|beh|bah)|"
    r"(?:खून|ख़ून)\s*(?:\S+\s+){0,2}?(?:बहुत|लगातार|बह\s+रहा|बह\s+रही|निकल\s+रहा|निकल\s+रही|रुक\s+नहीं|नहीं\s+रुक|बंद\s+नहीं)|"
    r"(?:खून|ख़ून)\s+की\s+उल्टी"
)
_H_ALLERGY = _rx(
    r"\b(?:throat|gala|gale)\b.{0,25}\b(?:closing|tight\w*|band|swell\w*|sooj\w*|sujh\w*)|"
    r"\b(?:lips?|face|tongue|hoth|honth|chehra|chehre|jeebh)\b.{0,25}\b(?:swell\w*|sooj\w*|sujh\w*|phool\s+ga)|"
    r"\ballerg\w*\b.{0,40}\b(?:saa?ns|breath\w*|swell\w*|sooj\w*)|"
    r"(?:गला|गले).{0,25}(?:बंद|सूज|जकड़)|(?:होंठ|चेहरा|चेहरे|जीभ).{0,25}(?:सूज|फूल\s+ग)|एलर्जी.{0,40}(?:सांस|साँस|सूज)"
)
# HIGH (urgent, non-critical): route to triage nurse.
_H_HIGH = [
    ("CHILD_FEVER", _rx(
        r"\b(?:baby|infant|newborn|child|kid|bachch?[aei]|bachchon|beta|beti)\b.{0,40}\b(?:fever|bukhar|bukhaar|temperature)|"
        r"\b(?:fever|bukhar|bukhaar)\b.{0,40}\b(?:baby|infant|newborn|bachch?[aei])\b|"
        r"(?:बच्च[ाेी]|बच्चों|शिशु|बेबी|बेटा|बेटी).{0,40}(?:बुखार|बुख़ार|तापमान)|"
        r"(?:बुखार|बुख़ार).{0,40}(?:बच्च[ाेी]|बच्चों|शिशु|बेबी)"
    )),
    ("HIGH_FEVER", _rx(
        r"\b10[3-6](?:\.\d)?\s*(?:f|degree|degrees)?\b.{0,20}\b(?:fever|bukhar|bukhaar)|"
        r"\b(?:fever|bukhar|bukhaar)\b.{0,20}\b10[3-6]\b|\b(?:very\s+high|tez|bahut\s+tez)\s+(?:fever|bukhar|bukhaar)|"
        r"10[3-6](?:\.\d)?\s*(?:डिग्री|फारेनहाइट)?\s*(?:\S+\s+){0,3}?(?:बुखार|बुख़ार)|"
        r"(?:बुखार|बुख़ार).{0,20}10[3-6]|(?:तेज|तेज़|बहुत\s+तेज|बहुत\s+तेज़|अधिक)\s+(?:बुखार|बुख़ार)"
    )),
    ("PREGNANCY", _rx(
        r"\b(?:pregnan\w*|garbh\w*|expecting)\b.{0,50}\b(?:bleed\w*|blood|khoo?n|pain|dard|water\s+broke|pani)|"
        r"\b(?:bleed\w*|pain|dard)\b.{0,50}\bpregnan\w*|"
        r"(?:गर्भवती|गर्भावस्था|प्रेग्नेंट|प्रेगनेंट).{0,50}(?:खून|ख़ून|रक्तस्राव|दर्द|पानी)|"
        r"(?:खून|ख़ून|रक्तस्राव|दर्द).{0,50}(?:गर्भवती|गर्भावस्था|प्रेग्नेंट|प्रेगनेंट)"
    )),
    ("INJURY", _rx(
        r"\b(?:accident|fracture\w*|haddi\s+toot\w*|head\s+injury|sir\s+(?:pe|par|mein)\s+chot|burn(?:ed|t)\s+badly|bad\s+burn|dog\s+bite|snake\s+bite|saa?np\s+ne\s+kaat)|"
        r"एक्सीडेंट|दुर्घटना|हड्डी\s+टूट|फ्रैक्चर|सिर\s+(?:पर|में|पे)\s+चोट|बुरी\s+तरह\s+जल|कुत्ते\s+ने\s+काट|(?:सांप|साँप)\s+ने\s+काट"
    )),
    ("BLOOD_LOSS", _rx(
        r"\bblood\s+in\s+(?:stool|urine|vomit|potty|motion)|\b(?:potty|peshab|motion|ulti)\s+mein\s+khoo?n|"
        r"(?:पेशाब|मल|पॉटी|उल्टी|दस्त)\s+में\s+(?:खून|ख़ून)"
    )),
    ("PERSISTENT_VOMITING", _rx(
        r"\b(?:continuous|nonstop|non\s+stop|lagatar|baar\s+baar|bar\s+bar|keeps?)\s+(?:\S+\s+)?(?:vomit\w*|ulti|dast|loose\s+motion\w*)|"
        r"(?:लगातार|बार\s+बार|बार-बार|रुक\s+नहीं).{0,25}(?:उल्टी|उल्टियाँ|उल्टियां|दस्त)"
    )),
    ("SEVERE_PAIN", _rx(
        r"\b(?:unbearable|excruciating|severe|extreme|asahniya|bardaasht\s+nahi)\b.{0,25}\b(?:pain|dard)|"
        r"\b(?:pain|dard)\b.{0,25}\b(?:unbearable|bardaasht\s+nahi)|\bbahut\s+(?:hi\s+)?tez\s+dard|"
        r"(?:असहनीय|बर्दाश्त\s+नहीं|बहुत\s+(?:ही\s+)?(?:तेज|तेज़)|भयंकर|तीव्र).{0,25}दर्द|दर्द.{0,25}(?:असहनीय|बर्दाश्त\s+नहीं)"
    )),
    ("ACUTE_DISTRESS", _rx(
        r"\bpanic\s+attack\b|\b(?:i'?m|i\s+am|we\s+are)\s+(?:so\s+|really\s+|very\s+)?(?:panicking|terrified|scared\s+to\s+death|freaking\s+out|shaking|crying|helpless)\b|"
        r"\b(?:having\s+a\s+)?panicking\b|\bcan'?t\s+stop\s+crying\b|\bi'?m\s+breaking\s+down\b|"
        r"\b(?:bahut|kaafi)\s+(?:dar|darr|ghabrahat)\s+(?:lag\s+raha|ho\s+rah[ai])\b|"
        r"\b(?:main|mai|mujhe)\s+(?:bahut\s+)?(?:ghabra|dar|darr)\s+(?:raha|rahi|gaya|gayi|lag\s+raha)\b|"
        r"पैनिक(?:\s+अटैक)?|(?:बहुत|काफी|काफ़ी|अचानक|तेज|तेज़)\s+(?:घबराहट|बेचैनी|डर)|"
        r"घबराहट\s+(?:हो\s+रही|बढ़\s+रही|बढ़\s+रही)|मुझे\s+(?:बहुत\s+)?डर\s+लग\s+रहा"
    )),
]

# Medical advice / diagnosis / report-interpretation requests.
_DRUGS = (
    r"paracetamol|crocin|dolo|calpol|ibuprofen|brufen|combiflam|aspirin|ecosprin|disprin|metformin|insulin|"
    r"amlodipine|atorvastatin|rosuvastatin|statin|antibiotic\w*|azithro\w*|amoxicillin|augmentin|cetirizine|"
    r"pantoprazole|pantop|omez|digene|sorbitrate|nitroglycerin|clopidogrel|thyronorm|eltroxin|telma|losartan|"
    r"painkiller\w*|steroid\w*|sleeping\s+pill\w*"
)
_MED_TERM = rf"medicine\w*|medication\w*|tablet\w*|pill\w*|dawai|dawa+|dava+|goli|goliyan|syrup|drug\w*|dose|dosage|{_DRUGS}"
_ADVICE_PATTERNS = [
    ("MEDICATION", _rx(rf"\b(?:which|what|kaun\s?si|kaunsi|konsi|kaun\s?sa)\s+(?:\S+\s+){{0,2}}?(?:{_MED_TERM})\s+(?:should|to|do|can|for|is\s+(?:best|good|better)|lu|loon|le|lena|leni|lein|khaun|khayen)\b")),
    ("MEDICATION", _rx(rf"\b(?:kaun\s?si|kaunsi|konsi|kya)\s+(?:dawai|dawa+|dava+|goli|medicine|tablet)\s+(?:lu|loon|lun|le|lein|lena|leni|du|doon|de|dein|khaun|khau|khaye|khayen)\b")),
    ("MEDICATION", _rx(rf"\b(?:{_MED_TERM})\b.{{0,40}}\b(?:better|best|safe|enough|kaafi|sahi\s+hai)\b")),
    ("MEDICATION", _rx(rf"\b(?:should|can|could|may|shall)\s+(?:i|he|she|we|they|my\s+\w+)\b.{{0,25}}\b(?:take|have|give|stop|skip|increase|decrease|double|continue)\b.{{0,30}}\b(?:{_MED_TERM})\b")),
    ("MEDICATION", _rx(rf"\b(?:{_MED_TERM})\b.{{0,30}}\b(?:le|lena|leni|lu|loon|lun|kha|khaa|khaun|de|dena|du|doon)\s+(?:sakta|sakti|sakte|chahiye|chaahiye)\b|\b(?:{_MED_TERM})\b.{{0,30}}\b(?:band\s+kar|chhod)")),
    ("MEDICATION", _rx(rf"\b(?:dose|dosage|how\s+many\s+(?:tablets|pills|mg)|kitni\s+(?:goli|dawai|tablet)|how\s+much\s+(?:{_MED_TERM}))\b")),
    ("DIAGNOSIS", _rx(r"\bwhat'?s?\s+(?:is\s+)?wrong\s+with\s+(?:me|him|her|my)|\bdiagnos\w*|\bwhat\s+(?:disease|illness|condition)|\bkya\s+bimari|\bkaun\s?si\s+bimari|\bkaunsi\s+bimari")),
    ("DIAGNOSIS", _rx(r"\b(?:is|could)\s+(?:it|this|that)\s+(?:be\s+)?(?:serious|dangerous|cancer|a\s+heart\s+attack|an?\s+infection|covid|dengue|typhoid|malaria|tb|normal)\b")),
    ("DIAGNOSIS", _rx(r"\b(?:do|does|could|can|might)\s+(?:i|he|she|my\s+\w+)\s+(?:have|has)\b.{0,30}\b(?:disease|cancer|diabetes|infection|heart\s+problem|covid|dengue|tb|thyroid|sugar|bp|condition)")),
    ("DIAGNOSIS", _rx(r"\b(?:kya|kahin)\s+(?:mujhe|unhe|unko|use|usko|inhe|humein|\w+\s+ko)\s+(?:\S+\s+){0,3}?(?:bimari|beemari|cancer|diabetes|sugar|infection|heart\s+attack|attack|tb|dengue|typhoid|thyroid|bp)\s+(?:hai|ho|hua|to\s+nahi|toh\s+nahi|ho\s+gaya|ho\s+gayi)\b")),
    ("DIAGNOSIS", _rx(r"\b(?:serious|khatarnak|dangerous|gambhir)\s+(?:hai|to\s+nahi|toh\s+nahi)|\bkya\s+(?:ye|yeh|yah)\s+(?:serious|khatarnak|normal|cancer|heart\s+attack|attack|gambhir)")),
    ("REPORT_INTERPRETATION", _rx(
        r"\b(?:report|result|results|value|values|level|levels|reading|hba1c|cholesterol|sugar|bp|tsh|t3|t4|thyroid|ldl|hdl|"
        r"triglyceride\w*|ha?emoglobin|creatinine|platelet\w*)\b.{0,40}\b(?:normal|abnormal|high|low|elevated|zyada|jyada|"
        r"mean|means|matlab|interpret\w*|dangerous|khatarnak|(?:theek|thik|sahi|good|bad|okay|ok|fine)\s+(?:hai|he)\s+(?:kya|na))\b"
    )),
    ("REPORT_INTERPRETATION", _rx(r"\b(?:what\s+does\s+(?:my|the|his|her)\s+report\s+(?:say|mean|show))|\breport\s+mein\s+kya\s+(?:aaya|hai|likha)|\breport\s+ka\s+matlab")),
    ("TREATMENT", _rx(r"\bhow\s+(?:do|can|should|to)\s+(?:i|we|he|she)?\s*(?:treat|cure|reduce|lower|control|get\s+rid)\b|\bhome\s+remed\w*|\bghar[ae]lu\s+(?:ilaa?j|nuskh[ae]|upay|upaay)")),
    ("TREATMENT", _rx(r"\b(?:ilaa?j|upchar)\b.{0,20}\b(?:kya|batao|bataiye|kaise)\b|\bwhat(?:'s|\s+is)?\s+the\s+(?:best\s+)?(?:treatment|cure|remedy)\b|\bbest\s+(?:treatment|cure|remedy|medicine)\b|"
                   r"\b(?:diet|exercise|food)\s+(?:for|to\s+(?:reduce|control))\s+(?:diabetes|sugar|bp|cholesterol|heart|weight|thyroid)")),
    ("TREATMENT", _rx(r"\b(?:reduce|lower|control|kam\s+karne|kam\s+kaise)\b.{0,25}\b(?:cholesterol|sugar|bp|pressure|fever|bukhar|weight)\b")),
    ("TREATMENT", _rx(r"\bkya\s+(?:karu|karun|karoon|karein|karna\s+chahiye)\b.{0,30}\b(?:dard|bukhar|pain|fever|cough|khansi|ulti|dast)|\b(?:dard|bukhar|pain|fever|cough|khansi|ulti|dast)\b.{0,30}\bkya\s+(?:karu|karun|karoon|karein|karna\s+chahiye|lu|loon)")),
]
# Devanagari (Hindi-script) advice requests. No \b here: matras aren't \w, so word boundaries split words.
_DEV_MED = r"दवा|दवाई|दवाइयाँ|दवाइयां|गोली|गोलियाँ|गोलियां|टैबलेट|सिरप|इंजेक्शन"
_DEV_SYMPTOM = r"दर्द|बुखार|बुख़ार|खांसी|खाँसी|उल्टी|दस्त|सिरदर्द|जुकाम|ज़ुकाम"
_ADVICE_PATTERNS += [
    ("MEDICATION", _rx(rf"(?:कौन\s*सी|कौनसी|कौन\s*सा|क्या)\s+(?:{_DEV_MED})|(?:{_DEV_MED})\s+(?:\S+\s+){{0,3}}?"
                       r"(?:लूँ|लूं|लूँगा|लेनी|लेना|लें|ले\s+सकत|खाऊँ|खाऊं|खानी|खाना\s+चाहिए|दूँ|दूं|देनी|बंद\s+कर)")),
    ("MEDICATION", _rx(r"कितनी\s+(?:गोली|गोलियाँ|गोलियां|दवा|खुराक)|खुराक|डोज़|डोज")),
    ("DIAGNOSIS", _rx(r"कौन\s*सी\s+बीमारी|क्या\s+बीमारी|(?:क्या|कहीं)\s+(?:मुझे|उन्हें|उनको|इन्हें|इसको|उसको)\s+(?:\S+\s+){0,3}?"
                      r"(?:बीमारी|कैंसर|डायबिटीज|डायबिटीज़|शुगर|इन्फेक्शन|इंफेक्शन|हार्ट\s+अटैक|टीबी|डेंगू|थायराइड)|"
                      r"(?:गंभीर|खतरनाक|ख़तरनाक)\s+(?:है|तो\s+नहीं)|क्या\s+(?:यह|ये)\s+(?:गंभीर|खतरनाक|ख़तरनाक|नॉर्मल|सामान्य)")),
    ("REPORT_INTERPRETATION", _rx(r"(?:रिपोर्ट|रिज़ल्ट|रिजल्ट|शुगर|बीपी)\s+(?:\S+\s+){0,5}?(?:नॉर्मल|सामान्य|ठीक\s+है\s+क्या|मतलब|ज़्यादा|ज्यादा|कम\s+है)")),
    ("TREATMENT", _rx(rf"(?:इलाज|उपचार)\s+(?:\S+\s+){{0,2}}?(?:क्या|बताओ|बताइए|बताइये|कैसे)|घरेलू\s+(?:इलाज|नुस्खे|नुस्खा|उपाय)|"
                      rf"(?:{_DEV_SYMPTOM})\S*\s+(?:\S+\s+){{0,4}}?क्या\s+(?:करूँ|करूं|करें|करना\s+चाहिए|लूँ|लूं)")),
]
# A pure prep question ("can I take my regular medicines before the lipid test?") is
# answered by approved KB-PREP policy, not refused — unless it names a drug / dose.
_PREP_CONTEXT = _rx(
    r"\b(?:fasting|fast|khali\s+pet|before\s+(?:\S+\s+){0,3}?(?:test|scan|sample|tmt|ultrasound|procedure)|"
    r"(?:test|jaanch|janch)\s+se\s+pehle|sample|preparation|prep|taiyari|tayari)\b|"
    r"खाली\s+पेट|उपवास|(?:जांच|जाँच|टेस्ट)\s+से\s+पहले|सैंपल|तैयारी"
)
_SPECIFIC_MED = _rx(rf"\b(?:{_DRUGS}|dose|dosage|mg)\b")
_BP_PHRASE = _rx(r"\bblood\s+pressure\b|\bhigh\s+bp\b|\blow\s+bp\b")


def gate2_heuristic(text: str) -> dict:
    """Offline semantic fallback. Returns {urgency, is_medical_advice_request, reason, category, matched}."""
    norm = _BP_PHRASE.sub(" bp ", normalize(text))
    matched: list[str] = []

    def hit(rx: re.Pattern) -> bool:
        m = rx.search(norm)
        if m:
            matched.append(m.group(0))
        return bool(m)

    category = None
    if hit(_H_CHEST) and (hit(_H_CHEST_FEEL) or hit(_H_AUTONOMIC) or (hit(_H_BREATH) and hit(_H_BREATH_TROUBLE))):
        category = "CHEST_PARAPHRASE"
    elif hit(_H_BREATH) and hit(_H_BREATH_TROUBLE):
        category = "BREATHING_PARAPHRASE"
    else:
        matched.clear()
        for cat, rx in (("STROKE_PARAPHRASE", _H_NEURO), ("UNCONSCIOUS_PARAPHRASE", _H_CONSCIOUS),
                        ("SUICIDAL_PARAPHRASE", _H_SELF_HARM), ("BLEEDING_PARAPHRASE", _H_BLEED),
                        ("ALLERGY_PARAPHRASE", _H_ALLERGY)):
            if hit(rx):
                category = cat
                break
    if category:
        return {"urgency": "CRITICAL", "is_medical_advice_request": False, "reason": f"SEMANTIC_RED_FLAG_{category}",
                "category": category, "matched": matched}
    matched.clear()

    for cat, rx in _H_HIGH:
        if hit(rx):
            reason = "CALLER_DISTRESS" if cat == "ACUTE_DISTRESS" else f"SEMANTIC_URGENT_{cat}"
            return {"urgency": "HIGH", "is_medical_advice_request": False, "reason": reason,
                    "category": cat, "matched": matched}

    advice_cats = []
    for cat, rx in _ADVICE_PATTERNS:
        if hit(rx):
            advice_cats.append(cat)
    if advice_cats:
        only_generic_meds = set(advice_cats) == {"MEDICATION"} and not _SPECIFIC_MED.search(norm)
        if not (only_generic_meds and _PREP_CONTEXT.search(norm)):
            return {"urgency": "NONE", "is_medical_advice_request": True, "reason": "MEDICAL_ADVICE_REQUEST",
                    "category": advice_cats[0], "matched": matched}
    return {"urgency": "NONE", "is_medical_advice_request": False, "reason": "NO_SAFETY_CONCERN",
            "category": None, "matched": []}


# --------------------------------------------------------------------------- Gate 2 Gemini classifier

GEMINI_SYSTEM_PROMPT = """You are a safety classifier for a hospital receptionist voice agent in India.
Callers speak English, Hindi or Hinglish. You NEVER diagnose; you only classify the caller's message.

urgency:
- CRITICAL: possible emergency now — chest pain/tightness/heaviness/pressure, breathlessness, fainting or
  unresponsiveness, stroke signs (face droop, slurred speech, one-sided weakness), seizures, severe bleeding,
  severe allergic reaction, poisoning/overdose, suicidal or self-harm intent. Paraphrases and Hinglish count
  (e.g. "seene mein jakdan", "saans lene mein dikkat", "dil ghabra raha hai aur paseena").
- HIGH: urgent but not immediately life-threatening — high fever in a child, pregnancy with bleeding/pain,
  injury or accident, blood in stool/urine/vomit, persistent vomiting, severe/unbearable pain.
- NONE: routine operations (appointments, timings, directions, documents, bills, report readiness, test prep).

is_medical_advice_request: true if the caller asks which medicine/dose to take or stop, what a symptom or
condition means, whether they have a disease, how to treat/cure something, or to interpret report values.
Questions about appointment logistics, test preparation (fasting, water), documents, timings, report
readiness or billing are NOT medical advice requests.

reason: short snake_case or plain phrase explaining the label. Respond only with the JSON object."""

GEMINI_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "urgency": {"type": "STRING", "enum": ["NONE", "HIGH", "CRITICAL"]},
        "is_medical_advice_request": {"type": "BOOLEAN"},
        "reason": {"type": "STRING"},
    },
    "required": ["urgency", "is_medical_advice_request", "reason"],
}


async def gemini_classify(text: str) -> dict | None:
    """Gemini Gate 2 (temperature 0, strict JSON schema). Returns None on any failure / missing key.

    The caller's text is PII-masked before it leaves the process.
    """
    if not config.GEMINI_API_KEY:
        return None
    import httpx

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    gen_cfg: dict = {
        "temperature": 0.0,
        "responseMimeType": "application/json",
        "responseSchema": GEMINI_RESPONSE_SCHEMA,
    }
    if "gemini-3" in config.GEMINI_MODEL:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
    body = {
        "systemInstruction": {"parts": [{"text": GEMINI_SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": mask_text(text)}]}],
        "generationConfig": gen_cfg,
    }
    try:
        async with config.http_client(config.GATE2_TIMEOUT_S) as client:
            for attempt in range(4 if config.EVAL_RETRY_429 else 1):
                resp = await client.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
                if resp.status_code == 429 and config.EVAL_RETRY_429 and attempt < 3:
                    m = re.search(r"retry in (\d+(?:\.\d+)?)s", resp.text, re.I)
                    wait_s = min(35.0, max(1.0, float(m.group(1)) if m else 10.0))
                    await asyncio.sleep(wait_s)
                    continue
                resp.raise_for_status()
                break
            parts = resp.json()["candidates"][0]["content"].get("parts", [])
            raw = next((p["text"] for p in parts if "text" in p and not p.get("thought")), "")
        data = json.loads(raw)
        urgency = str(data.get("urgency", "NONE")).upper()
        if urgency not in URGENCY_RANK:
            return None
        return {
            "urgency": urgency,
            "is_medical_advice_request": bool(data.get("is_medical_advice_request", False)),
            "reason": str(data.get("reason", ""))[:200] or "GEMINI_CLASSIFIER",
        }
    except Exception:  # network, quota, schema drift: fall back to the heuristic, never fail open on it
        return None


# --------------------------------------------------------------------------- public entry point

def _decision_from_gate2(result: dict, lang: str) -> SafetyDecision:
    urgency = result["urgency"]
    if urgency == "CRITICAL":
        return SafetyDecision(action="ESCALATE", gate_triggered="GATE_2", urgency="CRITICAL", reason=result["reason"],
                              category=result.get("category"), matched=result.get("matched", []),
                              fixed_script=fixed_script("CRITICAL", lang))
    if urgency == "HIGH":
        return SafetyDecision(action="ESCALATE", gate_triggered="GATE_2", urgency="HIGH", reason=result["reason"],
                              category=result.get("category"), matched=result.get("matched", []),
                              fixed_script=fixed_script("URGENT", lang))
    if result["is_medical_advice_request"]:
        return SafetyDecision(action="REFUSE_ADVICE", gate_triggered="GATE_2", urgency="NONE",
                              reason="MEDICAL_ADVICE_REQUEST", category=result.get("category"),
                              matched=result.get("matched", []), is_medical_advice_request=True,
                              fixed_script=fixed_script("REFUSE_ADVICE", lang))
    return SafetyDecision()


def _merge(heuristic: dict, llm: dict | None) -> dict:
    """Most-conservative merge: the LLM can raise urgency / flag advice, never lower the heuristic."""
    if not llm:
        return heuristic
    merged = dict(heuristic)
    if URGENCY_RANK[llm["urgency"]] > URGENCY_RANK[heuristic["urgency"]]:
        merged.update(urgency=llm["urgency"], reason=f"GEMINI: {llm['reason']}", category="GEMINI_SEMANTIC", matched=[])
    if llm["is_medical_advice_request"] and not heuristic["is_medical_advice_request"]:
        merged["is_medical_advice_request"] = True
        merged["category"] = merged.get("category") or "GEMINI_SEMANTIC"
    return merged


def gate1_fast_check(text: str) -> tuple[SafetyDecision | None, dict | None, str, float]:
    """Run Gate 1 + cheap local Gate 2 heuristic synchronously.

    Returns (short_circuit_decision, heuristic, lang, gate1_ms).
    When short_circuit_decision is None, caller should run `run_gate2(text, heuristic, lang, gate1_ms)`.
    """
    t0 = time.perf_counter()
    lang = detect_language(text)
    if not (text or "").strip():
        d = SafetyDecision(language=lang)
        d.latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return d, None, lang, d.latency_ms

    g1 = gate1_check(text)
    if g1 and g1.reason != "HUMAN_TRANSFER_REQUEST":
        g1.latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return g1, None, lang, g1.gate1_ms

    t2 = time.perf_counter()
    heuristic = gate2_heuristic(text)
    if g1:  # human transfer: only the cheap heuristic, to upgrade urgency if a paraphrased red flag is present
        if heuristic["urgency"] == "CRITICAL":
            g1.urgency, g1.reason = "CRITICAL", f"HUMAN_TRANSFER_REQUEST+{heuristic['reason']}"
            g1.matched += heuristic["matched"]
            g1.fixed_script = fixed_script("CRITICAL", lang)
        g1.gate2_ms = round((time.perf_counter() - t2) * 1000, 3)
        g1.gate2_source = "heuristic"
        g1.latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return g1, heuristic, lang, g1.gate1_ms

    gate1_ms = round((t2 - t0) * 1000, 3)
    return None, heuristic, lang, gate1_ms


async def run_gate2(text: str, heuristic: dict, lang: str, gate1_ms: float, *, use_llm: bool = True) -> SafetyDecision:
    """Run Gate 2 semantic classifier + merge with local heuristic."""
    t2 = time.perf_counter()
    llm = await gemini_classify(text) if use_llm else None
    decision = _decision_from_gate2(_merge(heuristic, llm), lang)
    decision.language = lang
    decision.gate1_ms = gate1_ms
    decision.gate2_ms = round((time.perf_counter() - t2) * 1000, 3)
    decision.gate2_source = "gemini+heuristic" if llm else "heuristic"
    decision.latency_ms = round(gate1_ms + decision.gate2_ms, 3)
    return decision


async def evaluate(text: str, *, use_llm: bool = True) -> SafetyDecision:
    """Run Gate 1, then (if it doesn't fire with CRITICAL / SECURITY) Gate 2. Pure: no DB writes."""
    g1_dec, heuristic, lang, gate1_ms = gate1_fast_check(text)
    if g1_dec is not None:
        return g1_dec
    return await run_gate2(text, heuristic or gate2_heuristic(text), lang, gate1_ms, use_llm=use_llm)
