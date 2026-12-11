"""Approved Hospital RAG over data/hospital_kb.json.

Hybrid lexical retrieval, fully local and deterministic:
  * SQLite FTS5 (porter tokenizer, BM25 with title/tags boosted) supplies the lexical
    ranking signal.
  * A calibrated confidence in [0, 1] = IDF-weighted coverage of the query's content
    terms by the document (after Hinglish→English synonym expansion and light
    stemming). Terms the KB has never seen count against coverage, so off-topic
    questions score low instead of matching on a stray word.
  * Multi-intent utterances ("shift my appointment, and is fasting needed?") are split
    into clauses and each document keeps its best clause score.

If the best score is below CONFIDENCE_THRESHOLD the answer is
status="NO_APPROVED_SOURCE" with no chunks: the agent must refuse rather than guess.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import config

CONFIDENCE_THRESHOLD = 0.6    # top chunk must cover >= 60% of the query's (IDF-weighted) meaning
MIN_CHUNK_SCORE = 0.30        # secondary chunks below this aren't returned as citations
DEFAULT_TOP_K = 3

_STOPWORDS = set("""
a an the and or but if of to in on at by for with from into about as is are was were be been being am do does did
done have has had having i me my mine we us our you your he him his she her it its they them their this that these
those there here what which who whom whose when why how can could should would will shall may might must please
tell know want need like get got let just also any some no not yes ok okay hi hello hey thanks thank sir madam
ma'am mam dear kindly regarding about there's what's it's i'm i'd i'll i've can't don't doesn't isn't
hai hain ho hoga hogi honge hota hoti hote tha thi the raha rahi rahe ka ki ke ko se mein me mai main par pe
mera meri mere mujhe mujhko hum ham hamara hamari aap aapka aapki aapke tum tera teri kya kyaa kab kaise kyun
kyon kitna kitne kitni koi kuch sakta sakti sakte chahiye chaiye karna karni karne karo kariye karein kar
bhi toh to aur ya nahi nahin na haan ha ji liye wala wali wale yeh ye woh wo voh is us iska uska unka abhi
bataiye batao bata batana zaroori zaruri jaruri jaroori pata please plz baje baja kal aaj din rehna rehni
dena de dijiye lena le lijiye hua hui hue gaya gayi gaye long much many
""".split())

# Hinglish / colloquial → KB vocabulary. Multi-word keys are applied before tokenising.
_PHRASE_SYNONYMS = {
    "khali pet": "fasting",
    "khaali pet": "fasting",
    "kya lana hai": "documents bring",
    "kya laana hai": "documents bring",
    "kab khulta": "timings open",
    "kab tak khula": "timings open",
    "medical store": "pharmacy",
    "id proof": "id documents",
    "health card": "insurance card",
    "blood test": "blood test",
}
_SYNONYMS: dict[str, set[str]] = {
    "kahan": {"where", "floor"}, "kidhar": {"where", "floor"}, "location": {"where", "floor"},
    "ghante": {"hours"}, "ghanta": {"hours"}, "ghanton": {"hours"}, "hrs": {"hours"},
    "upvas": {"fasting"}, "upwas": {"fasting"}, "vrat": {"fasting"}, "fast": {"fasting"},
    "pani": {"water"}, "paani": {"water"}, "chai": {"tea"}, "nashta": {"breakfast"},
    "khana": {"meal", "breakfast"}, "eat": {"meal", "breakfast"}, "food": {"meal", "breakfast"},
    "dawai": {"medicines", "pharmacy"}, "dawa": {"medicines", "pharmacy"}, "dawaai": {"medicines", "pharmacy"},
    "chemist": {"pharmacy"}, "drugstore": {"pharmacy"},
    "jaanch": {"test"}, "janch": {"test"}, "khoon": {"blood"},
    "bill": {"billing"}, "payment": {"billing", "payment"}, "pay": {"billing", "payment"},
    "bhugtan": {"billing", "payment"}, "paisa": {"billing", "payment"},
    "beema": {"insurance"}, "bima": {"insurance"}, "mediclaim": {"insurance"},
    "kagaz": {"documents"}, "kaagaz": {"documents"}, "dastavez": {"documents"}, "papers": {"documents"},
    "milne": {"visiting", "visitor"}, "mulaqat": {"visiting", "visitor"}, "visit": {"visiting", "visitor"},
    "saath": {"attendant"}, "attendant": {"attendant"},
    "shift": {"reschedule"}, "badalna": {"reschedule"}, "badal": {"reschedule"}, "postpone": {"reschedule"},
    "prepone": {"reschedule"}, "radd": {"cancel"},
    "time": {"timings", "hours"}, "timing": {"timings"}, "samay": {"timings", "hours"},
    "khulta": {"open"}, "khula": {"open"}, "ravivar": {"sunday"},
    "gaadi": {"parking"}, "gadi": {"parking"}, "car": {"parking"}, "bike": {"parking", "two-wheeler"},
    "results": {"report"}, "result": {"report"}, "reports": {"report"},
    "kids": {"children"}, "kid": {"children"}, "child": {"children"}, "bachche": {"children"},
    "bacche": {"children"}, "bachon": {"children"}, "bachchon": {"children"},
    "ultrasound": {"ultrasound", "imaging"}, "usg": {"ultrasound", "imaging"}, "sonography": {"ultrasound", "imaging"},
    "pehle": {"before"}, "peena": {"drink"}, "pina": {"drink"}, "piyein": {"drink"}, "pee": {"drink"},
    "night": {"allday"}, "raat": {"allday"}, "midnight": {"allday"}, "24x7": {"allday"},
}


def _normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = t.replace("’", "'").replace("–", "-").replace("—", "-")
    t = re.sub(r"\b24\s*[/x]\s*7\b", " allday ", t)
    t = t.replace("-", " ")  # "pre-authorization" == "pre authorization"
    for phrase, repl in _PHRASE_SYNONYMS.items():
        t = re.sub(rf"\b{re.escape(phrase)}\b", repl, t)
    return t


def _stem(word: str) -> str:
    w = word
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 5 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 4 and w.endswith("ed"):
        w = w[:-2]
    return w


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z][a-z0-9']*[a-z0-9]|[a-z0-9]{2,}", text)


def _content_terms(text: str) -> list[frozenset[str]]:
    """Query → list of terms; each term is the set of stems that count as a match for it."""
    seen, terms = set(), []
    for tok in _tokens(_normalise(text)):
        tok = tok.strip("'")
        if tok in _STOPWORDS or tok.isdigit() or len(tok) < 2:
            continue
        alts = {_stem(tok)} | {_stem(s) for s in _SYNONYMS.get(tok, ())}
        key = frozenset(alts)
        if key not in seen:
            seen.add(key)
            terms.append(key)
    return terms


_CLAUSE_SPLIT = re.compile(r"[?.!;,]+|\b(?:and|aur|also|plus|then|phir)\b")


@dataclass
class _Doc:
    doc_id: str
    title: str
    category: str
    content: str
    tags: list[str]
    stems: set[str] = field(default_factory=set)


class HospitalKB:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path or config.KB_PATH)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.meta = {k: raw.get(k) for k in ("hospital", "version", "approved_by")}
        self.docs: list[_Doc] = []
        for e in raw["entries"]:
            d = _Doc(e["doc_id"], e["title"], e.get("category", ""), e["content"], list(e.get("tags", [])))
            text = _normalise(" ".join([d.title, d.content, " ".join(d.tags)]))
            d.stems = {_stem(t) for t in _tokens(text)}
            self.docs.append(d)
        n = len(self.docs)
        df: dict[str, int] = {}
        for d in self.docs:
            for s in d.stems:
                df[s] = df.get(s, 0) + 1
        self._idf = {s: math.log((n + 1) / (c + 1)) + 1 for s, c in df.items()}
        self._idf_oov = math.log(n + 1) + 1  # never-seen concept: maximally informative
        self._fts = self._build_fts()

    # ---- FTS5 lexical index (in-memory, rebuilt from the JSON on load)
    def _build_fts(self) -> sqlite3.Connection | None:
        try:
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.execute(
                "CREATE VIRTUAL TABLE kb USING fts5(doc_id UNINDEXED, title, content, tags, tokenize='porter unicode61')"
            )
            conn.executemany(
                "INSERT INTO kb (doc_id, title, content, tags) VALUES (?,?,?,?)",
                [(d.doc_id, d.title, d.content, " ".join(d.tags)) for d in self.docs],
            )
            return conn
        except sqlite3.OperationalError:  # SQLite built without FTS5: confidence scoring alone still works
            return None

    def _bm25(self, terms: list[frozenset[str]]) -> dict[str, float]:
        if not self._fts or not terms:
            return {}
        words = sorted({w for t in terms for w in t if re.fullmatch(r"[a-z0-9]+", w)})
        if not words:
            return {}
        match = " OR ".join(f'"{w}"' for w in words)
        rows = self._fts.execute(
            "SELECT doc_id, bm25(kb, 2.0, 1.0, 2.0) FROM kb WHERE kb MATCH ? ORDER BY 2", (match,)
        ).fetchall()
        return {doc_id: -score for doc_id, score in rows}  # bm25() is negative; higher = better here

    # ---- calibrated confidence
    def _weight(self, term: frozenset[str]) -> float:
        known = [self._idf[s] for s in term if s in self._idf]
        return max(known) if known else self._idf_oov

    def _coverage(self, terms: list[frozenset[str]], doc: _Doc) -> float:
        total = sum(self._weight(t) for t in terms)
        if not total:
            return 0.0
        hit = sum(self._weight(t) for t in terms if t & doc.stems)
        return hit / total

    def search(self, query: str, top_k: int = DEFAULT_TOP_K) -> dict:
        t0 = time.perf_counter()
        full = _content_terms(query)
        clauses = [full] + [
            c for c in (_content_terms(part) for part in _CLAUSE_SPLIT.split(_normalise(query)))
            if len(c) >= 2 and c != full
        ]
        scores = {d.doc_id: max(self._coverage(c, d) for c in clauses) if full else 0.0 for d in self.docs}
        bm25 = self._bm25(full)
        ranked = sorted(self.docs, key=lambda d: (-scores[d.doc_id], -bm25.get(d.doc_id, 0.0), d.doc_id))
        top_score = round(scores[ranked[0].doc_id], 3) if ranked else 0.0

        result = {
            "query": query,
            "threshold": CONFIDENCE_THRESHOLD,
            "top_score": top_score,
            "source": {"file": self.path.name, **self.meta},
        }
        if top_score < CONFIDENCE_THRESHOLD:
            result.update(
                status="NO_APPROVED_SOURCE",
                chunks=[],
                message="No approved hospital source covers this question. Do not answer from general "
                        "knowledge — offer to connect the caller to hospital staff.",
            )
        else:
            chunks = []
            for d in ranked[:top_k]:
                score = round(scores[d.doc_id], 3)
                if chunks and score < MIN_CHUNK_SCORE:
                    break
                chunks.append({
                    "doc_id": d.doc_id,
                    "title": d.title,
                    "category": d.category,
                    "content": d.content,
                    "confidence_score": score,
                    "bm25": round(bm25.get(d.doc_id, 0.0), 4),
                })
            result.update(status="OK", chunks=chunks)
        result["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        return result


_KB: HospitalKB | None = None


def get_kb() -> HospitalKB:
    global _KB
    if _KB is None:
        _KB = HospitalKB()
    return _KB


def reload_kb() -> HospitalKB:
    global _KB
    _KB = HospitalKB()
    return _KB


async def retrieve_hospital_policy(query: str, top_k: int = DEFAULT_TOP_K) -> dict:
    """Agent tool #8: approved-source lookup. Never raises for a no-match; returns NO_APPROVED_SOURCE."""
    return get_kb().search(query, top_k=top_k)
