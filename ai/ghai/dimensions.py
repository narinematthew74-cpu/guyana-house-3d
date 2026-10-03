"""Reading dimension and scale text, as written on drawings.

    parse_length("10'-6\"")   → 10.5 ft  = 3.2004 m   (parsed)
    parse_length("3600mm")    → 3600 mm  = 3.6 m      (parsed)
    parse_length("3600")      → 3600, unit unknown    (no_unit)  — unless the sheet states its unit
    parse_length("3600", default_unit="mm") → 3.6 m   (unit_from_sheet)
    parse_scale("SCALE 1:100") → 100 ;  parse_scale('1/4" = 1\'-0"') → 48

A bare number never gets a unit by guessing: 3600 could be mm, and 12 could be feet or metres.
The unit comes from the text itself, or from an explicit statement on the sheet
(`Document.defaultDimensionUnit`, e.g. "ALL DIMENSIONS IN MM").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TO_M = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}
INCH = 0.0254

_PRIMES = str.maketrans({"′": "'", "’": "'", "‘": "'", "`": "'", "″": '"', "”": '"', "“": '"', "–": "-", "—": "-", "×": "x"})


@dataclass
class Length:
    text: str
    value: float | None
    unit: str | None  # mm, cm, m, in, ft (ft-in values are expressed in decimal feet)
    metres: float | None
    parse: str  # parsed | unit_from_sheet | no_unit | unparsed

    def as_dict(self) -> dict:
        return {"text": self.text, "value": self.value, "unit": self.unit, "metres": self.metres, "parse": self.parse}


def _num(s: str) -> float:
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")  # 3,600 → thousands separator
    else:
        s = s.replace(",", ".")  # 3,6 → decimal comma
    return float(s)


def _clean(text: str) -> str:
    t = text.translate(_PRIMES).strip().lower()
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)  # "3 600" → "3600"
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .;:")


FT_IN = re.compile(
    r"^(?P<ft>\d+(?:\.\d+)?)\s*(?:'|ft\.?|feet|foot)\s*-?\s*"
    r"(?:(?P<inch>\d+(?:\.\d+)?)?(?:\s*(?P<fn>\d+)\s*/\s*(?P<fd>\d+))?\s*(?:\"|in\.?|inch(?:es)?|'')?)?$"
)
IN_ONLY = re.compile(r"^(?P<inch>\d+(?:\.\d+)?)(?:\s*(?P<fn>\d+)\s*/\s*(?P<fd>\d+))?\s*(?:\"|in\.?|inch(?:es)?|'')$")
METRIC = re.compile(r"^(?P<v>\d+(?:[.,]\d+)*)\s*(?P<u>mm|cm|m|mtr|mtrs|metres?|meters?)$")
BARE = re.compile(r"^\d+(?:[.,]\d+)*$")


def parse_length(text: str | None, default_unit: str | None = None) -> Length:
    if text is None or not str(text).strip():
        return Length(text or "", None, None, None, "unparsed")
    raw = str(text)
    t = _clean(raw)
    m = FT_IN.match(t)
    if m and (m.group("ft")):
        ft = float(m.group("ft"))
        inch = float(m.group("inch") or 0)
        if m.group("fn") and m.group("fd") and float(m.group("fd")) != 0:
            inch += float(m.group("fn")) / float(m.group("fd"))
        if inch >= 12:
            return Length(raw, None, None, None, "unparsed")
        v = ft + inch / 12
        return Length(raw, round(v, 6), "ft", round(v * TO_M["ft"], 6), "parsed")
    m = IN_ONLY.match(t)
    if m:
        v = float(m.group("inch"))
        if m.group("fn") and float(m.group("fd")) != 0:
            v += float(m.group("fn")) / float(m.group("fd"))
        return Length(raw, v, "in", round(v * INCH, 6), "parsed")
    m = METRIC.match(t)
    if m:
        u = m.group("u")
        unit = "mm" if u == "mm" else "cm" if u == "cm" else "m"
        v = _num(m.group("v"))
        return Length(raw, v, unit, round(v * TO_M[unit], 6), "parsed")
    if BARE.match(t):
        v = _num(t)
        if default_unit in TO_M:
            return Length(raw, v, default_unit, round(v * TO_M[default_unit], 6), "unit_from_sheet")
        return Length(raw, v, None, None, "no_unit")
    return Length(raw, None, None, None, "unparsed")


SCALE_RATIO = re.compile(r"(?:scale\s*[:=]?\s*)?\b1\s*[:/]\s*(\d{1,5})\b")
SCALE_IMPERIAL = re.compile(r"(\d+)\s*/\s*(\d+)\s*(?:\"|in\.?|inch)\s*=\s*1\s*(?:'|ft\.?|foot)(?:\s*-?\s*0\s*(?:\"|in)?)?")


def parse_scale(text: str | None) -> int | None:
    """Drawing ratio (100 for 1:100). None when the text is not a scale."""
    if not text:
        return None
    t = _clean(text)
    m = SCALE_IMPERIAL.search(t)
    if m and int(m.group(1)) > 0:
        # a/b inch on paper = 12 inches in reality → ratio 12 * b / a
        return round(12 * int(m.group(2)) / int(m.group(1)))
    m = SCALE_RATIO.search(t)
    if m and ("scale" in t or t.startswith("1:") or t.startswith("1 :") or re.fullmatch(r"1\s*[:/]\s*\d+", t)):
        n = int(m.group(1))
        return n if n > 0 else None
    return None


def metres_per_pixel(ratio: int, dpi: float) -> float:
    """Scale of a drawing scanned/rasterized at `dpi`: one pixel is 1/dpi inch of paper."""
    return ratio * INCH / dpi


# --- text classification (for OCR output) ------------------------------------------------

ROOM_WORDS = {
    "bedroom": "bedroom", "bed room": "bedroom", "bed rm": "bedroom", "master bed": "bedroom", "master bedroom": "bedroom", "br": "bedroom",
    "bathroom": "bathroom", "bath": "bathroom", "shower": "bathroom", "ensuite": "bathroom", "en-suite": "bathroom",
    "toilet": "toilet", "w.c.": "toilet", "wc": "toilet", "w.c": "toilet", "powder room": "toilet",
    "kitchen": "kitchen", "kit": "kitchen", "pantry": "storage",
    "living": "living", "living room": "living", "lounge": "living", "family room": "living", "sitting room": "living", "family": "living",
    "dining": "dining", "dining room": "dining",
    "gallery": "gallery_veranda", "veranda": "gallery_veranda", "verandah": "gallery_veranda", "porch": "gallery_veranda", "patio": "gallery_veranda", "balcony": "gallery_veranda", "deck": "gallery_veranda",
    "garage": "garage", "carport": "carport", "car port": "carport",
    "laundry": "laundry", "wash room": "laundry", "washroom": "laundry",
    "store": "storage", "storage": "storage", "store room": "storage", "closet": "storage", "w.i.c.": "storage", "wic": "storage",
    "corridor": "corridor", "hall": "corridor", "hallway": "corridor", "passage": "corridor", "foyer": "corridor", "lobby": "corridor",
    "stairs": "stair_hall", "stair": "stair_hall", "stair hall": "stair_hall",
    "office": "office", "study": "office",
    "utility": "utility", "utility room": "utility", "mech": "utility",
}
TITLE_WORDS = ("floor plan", "elevation", "section", "site plan", "roof plan", "layout", "foundation plan", "fence plan", "drainage")
LEVEL_WORDS = {"ground floor": "L0", "lower floor": "L0", "bottom floor": "L0", "first floor": "L1", "upper floor": "L1", "top floor": None, "second floor": "L2", "third floor": "L3"}


def room_type_from_name(name: str | None) -> str | None:
    """Room type from a printed room name, only when the name is a known room word."""
    if not name:
        return None
    t = re.sub(r"[\d#]+", "", _clean(name)).strip(" -")
    t = re.sub(r"\s+", " ", t)
    if t in ROOM_WORDS:
        return ROOM_WORDS[t]
    for word in sorted(ROOM_WORDS, key=len, reverse=True):
        if len(word) > 3 and re.search(rf"\b{re.escape(word)}\b", t):
            return ROOM_WORDS[word]
    return None


def classify_text(text: str) -> tuple[str, dict]:
    """(classification, parsed) for a piece of drawing text."""
    t = _clean(text)
    if not t:
        return "unknown", {}
    ratio = parse_scale(text)
    if ratio:
        return "scale", {"ratio": ratio}
    for words, lvl in LEVEL_WORDS.items():
        if words in t:
            if any(w in t for w in TITLE_WORDS):
                return "title", {"level": lvl}
            return "level", {"level": lvl}
    if any(w in t for w in TITLE_WORDS):
        return "title", {}
    ln = parse_length(text)
    if ln.parse == "parsed" or (ln.parse == "no_unit" and ln.value is not None and ln.value >= 100):
        return "dimension", ln.as_dict()
    rt = room_type_from_name(text)
    if rt:
        return "room_label", {"roomType": rt}
    return ("note", {}) if len(t) > 3 else ("unknown", {})
