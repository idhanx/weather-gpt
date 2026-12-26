"""Checks each sentence against tool data before the user sees it."""

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

_DIGITS = {ord(c): str(i) for z in "०௦౦০੦૦೦൦୦" for i, c in enumerate(chr(ord(z) + n) for n in range(10))}
_N = r"(\d+(?:\.\d+)?)"
_RANGE = rf"(?:{_N}\s*(?:-|–|—|to|and|से|और|முதல்|மற்றும்)\s*)?{_N}\s*"
# Result-key suffix -> how that unit is written in answers.
_UNITS = {
    "c": r"(?:°\s*C?|º\s*C?|degrees?|deg\b|डिग्री|டிகிரி|℃)",
    "mm": r"(?:mm\b|millimet|मिमी|मि\.?\s?मी|मिलीमीटर|மி\.?\s?மீ|மில்லிமீட்டர்)",
    "kmh": r"(?:km/h|kmph|kph|kilomet|km\b|किमी|कि\.?\s?मी|किलोमीटर|கி\.?\s?மீ|கிலோமீட்டர்)",
    "pct": r"(?:%|percent|per cent|प्रतिशत|फीसदी|சதவீதம்|சதவிகிதம்)",
    "hpa": r"(?:hPa\b|mbar\b)",
    "m": r"(?:m\b|met(?:er|re)s?\b|मीटर|மீட்டர்)",
}
_UNIT_RE = {k: re.compile(_RANGE + u, re.I) for k, u in _UNITS.items()}
# SACHET alerts carry no colour code, so a colour is only valid if the issuer wrote it.
_COLOUR = re.compile(
    r"\b(red|orange|yellow)[\s-]+(?:colou?r[\s-]+)?(?:alert|warning)|(रेड|ऑरेंज|येलो)\s*अलर्ट|(ரெட்|ஆரஞ்சு|மஞ்சள்|சிவப்பு)\s*(?:அலர்ட்|எச்சரிக்கை)",
    re.I,
)
_NEGATED = re.compile(r"\b(?:no|not|isn't|aren't|without)\b|नहीं|कोई भी|இல்லை", re.I)

# Day words, by days from today. Longest phrase first: it contains the word for "tomorrow".
_DEVA = r"[\u0900-\u097F]"
_DAY_WORDS = (
    (2, re.compile(r"\bday after tomorrow\b|परसों|நாளை\s*மறுநாள்", re.I)),
    (1, re.compile(rf"\btomorrow\b|(?<!{_DEVA})कल(?!{_DEVA})|நாளை", re.I)),
    (0, re.compile(rf"\btoday\b|(?<!{_DEVA})आज(?!{_DEVA})|இன்(?:று|றை)", re.I)),
)
_NOT_TEMP = r"(?!\s+(?:chance|risk|probability|tide|wind|humidity))"
_EXTREME_WORDS = {
    "max": re.compile(rf"\b(?:highs?|highest|maximum|max)\b{_NOT_TEMP}|अधिकतम|அதிகபட்ச", re.I),
    "min": re.compile(rf"\b(?:lows?|lowest|minimum|min)\b{_NOT_TEMP}|न्यूनतम|குறைந்தபட்ச", re.I),
}
_WEEKDAY = re.compile(r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b")

Values = dict[str, set[float]]


def _collect(node: Any, out: dict[str, set[float]], key: str = "") -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            _collect(v, out, k)
    elif isinstance(node, list):
        for v in node:
            _collect(v, out, key)
    elif isinstance(node, bool) or node is None:
        return
    elif isinstance(node, (int, float)):
        out.setdefault(key.rsplit("_", 1)[-1], set()).add(float(node))
    elif isinstance(node, str):
        _from_text(node, out)  # alert headlines and METARs may quote measurements


def _from_text(text: str, out: dict[str, set[float]]) -> None:
    for unit, rx in _UNIT_RE.items():
        for groups in rx.findall(text.translate(_DIGITS)):
            out.setdefault(unit, set()).update(float(g) for g in groups if g)


def _offset(label: str) -> int | None:
    """Days from today for a forecast label such as "tomorrow, Friday 25 December"."""
    for i, word in enumerate(("today", "tomorrow", "day after tomorrow")):
        if label.startswith(word):
            return i
    return None


def _merge(into: Values, other: Values) -> None:
    for unit, values in other.items():
        into.setdefault(unit, set()).update(values)


def _supported(raw: str, known: Iterable[float]) -> bool:
    """True if the number is a known value, or that value rounded to the precision shown."""
    x, places = float(raw), len(raw.partition(".")[2])
    return any(abs(abs(v) - x) <= 0.5 * 10**-places + 1e-9 for v in known)


class Checker:
    """A number must appear in the data. If the sentence names a day, or says high or low,
    it must also come from that day, or from the matching maximum or minimum."""

    def __init__(self, question: str):
        self.free: Values = {}  # from the question and alert text: always allowed
        _from_text(question, self.free)
        # (day, "max" | "min" | None) -> values; day None means not tied to one day
        self.facts: dict[tuple[int | None, str | None], Values] = {}
        self.weekdays: dict[str, int] = {}
        self.dates: dict[str, int] = {}  # "25 Dec" -> day, to place hourly rows
        self.colours = ""

    def add(self, result: dict) -> None:
        self._index_days(result)
        self._walk(result)
        for a in result.get("official_alerts", []):
            self.colours += f" {a['headline']} {a['event']}".lower()

    def _index_days(self, node: Any) -> None:
        if isinstance(node, list):
            for v in node:
                self._index_days(v)
        elif isinstance(node, dict):
            label = node.get("day")
            if isinstance(label, str) and (day := _offset(label)) is not None:
                if m := _WEEKDAY.search(label):
                    self.weekdays[m.group()] = day
                if "time" in node:
                    self.dates[f"{date.fromisoformat(node['time']):%d %b}"] = day
            for v in node.values():
                self._index_days(v)

    def _walk(self, node: Any, key: str = "", day: int | None = None) -> None:
        if isinstance(node, dict):
            label, time = node.get("day"), node.get("time")
            if isinstance(label, str):
                day = _offset(label)
            elif isinstance(time, str):
                day = next((i for d, i in self.dates.items() if d in time), day)
            for k, v in node.items():
                self._walk(v, k, day)
        elif isinstance(node, list):
            for v in node:
                self._walk(v, key, day)
        else:
            found: Values = {}
            _collect(node, found, key)
            parts = key.split("_")
            extreme = next((e for e in ("max", "min") if e in parts), None)
            _merge(self.facts.setdefault((day, extreme), {}), found)

    def _allowed(self, sentence: str) -> tuple[Values, Values]:
        """(values for what the sentence claims, all values)."""
        days, rest = set(), sentence
        for day, rx in _DAY_WORDS:
            rest, hits = rx.subn(" ", rest)
            if hits:
                days.add(day)
        days |= {self.weekdays[w] for w in _WEEKDAY.findall(sentence) if w in self.weekdays}
        said = [e for e, rx in _EXTREME_WORDS.items() if rx.search(sentence)]
        # "a high of 29, low 24" names both, so neither can be ruled out
        ruled_out = {"max": "min", "min": "max"}[said[0]] if len(said) == 1 else None
        # "24 to a high of 29" has two temperatures; only filter when there is one
        if sum(1 for g in _UNIT_RE["c"].findall(sentence) for n in g if n) > 1:
            ruled_out = None

        claimed: Values = {}
        everything: Values = {}
        named: set[str] = set()  # units the named days have data for
        for (day, extreme), values in self.facts.items():
            _merge(everything, values)
            if day in days:
                named.update(values)
            if days and day is not None and day not in days:
                continue
            for unit, numbers in values.items():
                if unit != "c" or extreme is None or extreme != ruled_out:
                    claimed.setdefault(unit, set()).update(numbers)
        for unit in everything:
            if days and unit not in named:  # nothing to compare the named day with
                claimed[unit] = everything[unit]
        _merge(claimed, self.free)
        _merge(everything, self.free)
        return claimed, everything

    def problem(self, sentence: str) -> str | None:
        s = sentence.translate(_DIGITS)
        claimed, everything = self._allowed(s)
        for unit, rx in _UNIT_RE.items():
            for groups in rx.findall(s):
                for g in groups:
                    if g and not _supported(g, claimed.get(unit, ())):
                        if _supported(g, everything.get(unit, ())):
                            return f"{g} {unit} is for a different day or for high/low"
                        return f"{g} {unit} is not in the data"
        m = _COLOUR.search(s)
        if m and not _NEGATED.search(s):
            word = next(g for g in m.groups() if g).lower()
            if word not in self.colours:
                return f"ungrounded {word} alert"
        return None


_END = re.compile(r"(?<=[.!?।])\s+|\n+")


def split_sentences(buffer: str) -> tuple[list[str], str]:
    """Return complete sentences (separators kept) and the unfinished remainder."""
    out, pos = [], 0
    for m in _END.finditer(buffer):
        if m.end() == len(buffer) and "\n" not in m.group():
            break
        out.append(buffer[pos : m.end()])
        pos = m.end()
    return out, buffer[pos:]
