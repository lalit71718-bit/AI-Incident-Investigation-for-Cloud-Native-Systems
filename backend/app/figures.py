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


# ---------- the numbers of the AI agent ----------

_NOUN = r"server errors?|client errors?|(?:error|log) (?:lines?|entries|messages)|(?:failed |slow |failing )?(?:requests?|calls?|traces?|orders?)|errors?|failures?|failed"
_COUNT = re.compile(rf"(?<![\w.,/:+-])(\d[\d,]*)\s+({_NOUN})(?!\w)", re.I)
_OF = re.compile(rf"(?<![\w.,/:+-])(\d[\d,]*)\s+(?:out )?of\s+(?:the\s+)?(\d[\d,]*)(?![\w.]\d|\s?%)", re.I)


def _numbers(v) -> list[float]:
    if isinstance(v, bool) or v is None:
        return []
    if isinstance(v, (int, float)):
        return [float(v)]
    if isinstance(v, str):
        return [_num(m) for m in _ANY.findall(v)]
    return [n for x in (v.values() if isinstance(v, dict) else v) for n in _numbers(x)] if isinstance(v, (dict, list)) else []


def unread(text: str, rows: list[dict]) -> list[str]:
    """The times, percentages and counts in `text` that are in none of these rows, as they were written. Shares may be worked out from two counts of one row
    (21 of 54 is 39%); every other calculation and rough words ("about", "more than") are left alone. It asks a person to look; it proves nothing."""
    per_row = [_numbers({k: v for k, v in r.items() if k not in ("id", "table")}) for r in rows]
    known = {n for ns in per_row for n in ns}
    shares = {100 * a / b for ns in per_row for a in ns for b in ns if 0 < a <= b} | {100 * n for n in known if n <= 1}
    seconds = {n * 1000 for r in rows for n in _numbers([w for v in r.values() if isinstance(v, str) for w in re.findall(r"([\d.,]*\d) ?s\b", v)])}
    out = []
    for m in _MEASURE.finditer(text):
        unit, before = m[2].lower(), text[: m.start()]
        percent = unit in ("%", "percent")
        if _BOUND.search(before) or _DERIVED.search(text[m.end():]) or _fits(m[1], unit, bool(_ROUGH.search(before)), [*known, *(shares if percent else seconds)]):
            continue
        out.append(m[0])
    pairs = list(_OF.finditer(text))
    for m in [*pairs, *(c for c in _COUNT.finditer(text) if not any(p.start() < c.start() < p.end() for p in pairs))]:
        ns = [_num(x) for x in m.groups() if x and x[0].isdigit()]
        if _BOUND.search(text[: m.start()]) or _ROUGH.search(text[: m.start()]) or m.re is _COUNT and 400 <= ns[0] <= 599:  # "500 errors" is the code of the answer
            continue
        if any(n not in known for n in ns):
            out.append(m[0])
    return list(dict.fromkeys(out))
