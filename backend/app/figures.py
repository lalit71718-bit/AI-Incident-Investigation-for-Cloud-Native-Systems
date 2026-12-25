"""Compares the numbers in the text of an answer with its evidence. Plain code, no model.

Checked are times (ms, s), percentages and "normal value of N". Other numbers (counts, versions, status codes) and results of a calculation
("896 ms slower", "30 times") are not checked, because the evidence cannot settle them. A warning asks a person to look; it proves nothing."""
from __future__ import annotations

import re

_N = r"(\d[\d,]*(?:\.\d+)?)"
_MEASURE = re.compile(rf"(?<![\w.,/:]){_N}\s?(ms|milliseconds?|s|secs?|seconds?|%|percent)(?!\w)", re.I)
_USUAL = re.compile(rf"\b(normal(?:\s+value)?\s+(?:of|is|was)\s+){_N}(?![\w%]|[.,]\d|\s?(?:ms|milli|s\b|sec|%|percent))", re.I)
_ROUGH = re.compile(r"(?:about|around|approximately|approx\.?|roughly|nearly|almost|~|≈)\s*$", re.I)
_BOUND = re.compile(r"(?:more than|less than|over|above|under|below|exceed(?:s|ed|ing)?|at least|at most|up to|within|by|[<>]=?)\s*(?:a|an)?\s*$", re.I)
_DERIVED = re.compile(r"^\s*(?:slower|faster|more|less|higher|lower|above|below|longer|increase|decrease|rise|drop|spike in|over (?:the )?normal)", re.I)
_ANY = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def _known(items: list[dict], unit: str) -> list[float]:
    """Every number in these items; times written in seconds also in ms. A percentage cannot prove a time: "40 ms" is not "memory 40 %"."""
    out: list[float] = []
    for i in items:
        if unit and unit not in ("%", "percent") and "percent" in i["text"]:
            continue
        if isinstance(i.get("value"), (int, float)):
            out.append(float(i["value"]))
        if isinstance(i.get("baseline"), (int, float)):
            out.append(float(i["baseline"]))
        out += [_num(m) for m in _ANY.findall(i["text"])]
        out += [_num(n) * 1000 for n, u in _MEASURE.findall(i["text"]) if u.lower().startswith("s")]
    return out


def _fits(written: str, unit: str, rough: bool, known: list[float]) -> bool:
    v = _num(written)
    step = 10 ** -len(written.split(".")[1]) if "." in written else 1.0
    scales = (1000.0, 1.0) if unit.startswith("s") else (1.0,)  # "0.9 s" fits a value of 900 (ms) or of 0.9
    return any(abs(v * f - k) <= max(step * f / 2 if f > 1 or "." in written or unit in ("%", "percent") else 0.5, 0.15 * k if rough else 0) for f in scales for k in known)


def wrong_figures(hypothesis: dict, items: list[dict]) -> list[str]:
    """One sentence for each number that is not in the cited evidence."""
    cited = [e["item"] for e in hypothesis["evidence"] if e.get("verified") and e.get("item")]
    if not cited:
        return []
    text = f"{hypothesis['title']}. {hypothesis['rationale']}"
    out: list[str] = []
    found = [(m.start(), m.end(), m.group(1), m.group(2).lower(), f"{m.group(1)}{'' if m.group(2) == '%' else ' '}{m.group(2)}") for m in _MEASURE.finditer(text)]
    found += [(m.start(), m.end(), m.group(2), "", m.group(0)) for m in _USUAL.finditer(text)]
    for start, end, written, unit, shown in sorted(found):
        before = text[:start]
        if _BOUND.search(before) or _DERIVED.search(text[end:]):
            continue
        rough = bool(_ROUGH.search(before))
        if _fits(written, unit, rough, _known(cited, unit)):
            continue
        others = sorted({i["service"] for i in items if _fits(written, unit, rough, _known([i], unit))})
        note = f"{shown} is not in the cited evidence, but in an item of {', '.join(others[:3])}." if others else f"{shown} is not in the collected data."
        if note not in out:
            out.append(note)
    return out
