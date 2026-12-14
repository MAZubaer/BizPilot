"""Guardrails on agent output.

M3: "every number in an answer must come from a tool result". check_numbers() finds the
numbers in an answer and looks for each one in the tool results, allowing for rounding at
the precision the answer shows ("12%" matches 12.17, "4.04 crore" matches 40,410,833).
Bangladeshi forms of a number are the same number: "6,85,000" (Indian commas), "6.85 lakh" / "lac"
and "257.6 crore" / "crores" all match 685,000 and 2,576,326,639 within that rounding.
Dates (2026-07), quarters (Q3), years (2026), time spans ("last 6 months") and list
markers ("1.") are not checked. Special hyphens and dashes (e.g. a non-breaking hyphen in a
date) count as "-", so such dates are skipped too. A number with broken comma grouping ("4,24,76,5,678",
neither Indian nor Western) is never verified, even if its digits match.
"""

import re

SCALES = {"crore": 1e7, "crores": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
          "million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9}
_SKIP_RE = re.compile(r"\b\d{4}-(?:\d{2}(?:-\d{2})?|Q[1-4])\b|\bQ[1-4]\b|^\s*\d+[.)]\s"
                      r"|\b\d{1,2}\s+(?:months?|quarters?|years?|weeks?|days?)\b"
                      r"|\b(?:sections?|steps?)\s+\d+(?:\.\d+)*[a-z]?\b", re.I | re.M)  # labels, not data
# Hyphen, non-breaking hyphen, figure dash, en dash, em dash, horizontal bar -> "-".
_DASHES = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015"})
# Comma grouping: Western 2,576,326,639 or Indian 2,57,63,26,639 (groups of 2, then a last group of 3).
_GROUPING_RE = re.compile(r"\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}")
_NUMBER_RE = re.compile(
    r"(?<![\w.])([-−]?\d(?:[\d,]*\d)?(?:\.\d+)?)(\s*%|\s*(?:crores?|cr|lakhs?|lacs?|million|mn|billion|bn)\b)?",
    re.I)


def normalise_dashes(text: str) -> str:
    """Special hyphens and dashes as "-" (models often write dates as 2026\u201107)."""
    return text.translate(_DASHES)


def extract_numbers(text: str) -> list[dict]:
    """Numbers in a text with their scale applied: '4.04 crore' -> 40,400,000."""
    found = []
    for match in _NUMBER_RE.finditer(_SKIP_RE.sub(" ", normalise_dashes(text))):
        raw, unit = match.group(1), (match.group(2) or "").strip().lower()
        digits = raw.replace(",", "").replace("−", "-")
        try:
            value = float(digits)
        except ValueError:
            continue
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        if not unit and decimals == 0 and "," not in raw and 1900 <= value <= 2100:
            continue  # a year
        scale = SCALES.get(unit, 1.0)
        whole = raw.lstrip("-−").split(".")[0]
        found.append({"text": match.group(0).strip(), "value": value * scale,
                      "is_percent": unit == "%", "tolerance": 0.5 * 10 ** -decimals * scale,
                      "bad_grouping": "," in whole and not _GROUPING_RE.fullmatch(whole)})
    return found


def collect_tool_numbers(results: dict) -> list[tuple[float, str]]:
    """Every number in the tool results (values and numbers inside summary text), with its result_id."""
    pool: list[tuple[float, str]] = []

    def walk(obj, source: str) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            pool.append((float(obj), source))
        elif isinstance(obj, str):
            pool.extend((n["value"], source) for n in extract_numbers(obj))
        elif isinstance(obj, dict):
            for value in obj.values():
                walk(value, source)
        elif isinstance(obj, (list, tuple)):
            for value in obj:
                walk(value, source)

    for result_id, result in results.items():
        walk(result, result_id)
    return pool


def check_numbers(answer: str, results: dict) -> list[dict]:
    """For each number in the answer: is it backed by a tool result, and which one?"""
    pool = collect_tool_numbers(results)
    checked = []
    for number in extract_numbers(answer):
        target = abs(number["value"])
        # Half a unit of the last digit shown (+ a hair for float error: 12.4 lakh vs 12,35,000).
        tolerance = max(number["tolerance"] * (1 + 1e-9), 1e-9 * max(target, 1.0))
        source = None if number["bad_grouping"] else next(
            (src for value, src in pool if abs(abs(value) - target) <= tolerance), None)
        checked.append({"text": number["text"], "value": round(number["value"], 4),
                        "verified": source is not None, "source": source})
    return checked


# ----------------------------------------------------------------------------- citations (M4)
# "every cited section must be among the retrieved results". A citation looks like
# "Procurement Policy, Section 3.1" (or "§3.1", "Sections 3.1 and 3.2"). A citation is verified
# when doc_search returned that section, a split part of it (3.1a) or, for "Section 3", any 3.x.

_SECTION_NUM = r"\d+(?:\.\d+)*[a-z]?"
_CITATION_RE = re.compile(
    rf"(?:(?P<doc>(?:[A-Z][\w&-]*\s+(?:(?:and|&|of)\s+)?)*?[A-Z][\w&-]*\s+Policy)\s*[,(:–-]?\s*)?"
    rf"(?:Sections?|Sec\.|§)\s*(?P<nums>{_SECTION_NUM}(?:\s*(?:,|and|&|or)\s*{_SECTION_NUM})*)")


_LEADING_WORDS_RE = re.compile(r"^(?:(?:See|In|Per|Under|The|Our|Also|As|According|From|And|This|That)\s+)+")


def _clean_doc_name(doc: str | None, known_docs: list[str]) -> str | None:
    """'See Procurement Policy' -> 'Procurement Policy' (a known name, or minus filler words)."""
    if not doc:
        return None
    for name in sorted(known_docs, key=len, reverse=True):
        if doc.lower().endswith(name.lower()):
            return name
    return _LEADING_WORDS_RE.sub("", doc)


def extract_citations(text: str, known_docs: list[str] | None = None) -> list[dict]:
    """Citations in an answer, in order, without duplicates: [{text, doc_name|None, section}]."""
    found, seen = [], set()
    for match in _CITATION_RE.finditer(text):
        doc = _clean_doc_name(match["doc"], known_docs or [])
        for section in re.findall(_SECTION_NUM, match["nums"]):
            key = ((doc or "").lower(), section)
            if key not in seen:
                seen.add(key)
                label = f"{doc}, Section {section}" if doc else f"Section {section}"
                found.append({"text": label, "doc_name": doc, "section": section})
    return found


def section_matches(cited: str, retrieved: str) -> bool:
    """'3.1' matches 3.1 and its parts 3.1a/3.1b; '3' matches any 3.x. '3.1' never matches 3.10."""
    base = re.sub(r"[a-z]$", "", retrieved)
    return cited in (retrieved, base) or base.startswith(cited + ".")


def matching_hits(citation: dict, hits: list[dict]) -> list[dict]:
    doc = (citation["doc_name"] or "").lower()
    return [h for h in hits if (not doc or h["doc_name"].lower() == doc)
            and section_matches(citation["section"], h["section"])]


def check_citations(answer: str, hits: list[dict]) -> list[dict]:
    """For each citation in the answer: was that section among the retrieved hits?"""
    known = sorted({h["doc_name"] for h in hits})
    return [{**c, "verified": bool(matching_hits(c, hits))} for c in extract_citations(answer, known)]
