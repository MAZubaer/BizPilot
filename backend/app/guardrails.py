"""Guardrails on agent output.

M3: "every number in an answer must come from a tool result". check_numbers() finds the
numbers in an answer and looks for each one in the tool results, allowing for rounding at
the precision the answer shows ("12%" matches 12.17, "4.04 crore" matches 40,410,833).
Dates (2026-07), quarters (Q3), years (2026), time spans ("last 6 months") and list
markers ("1.") are not checked.
"""

import re

SCALES = {"crore": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5,
          "million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9}
_SKIP_RE = re.compile(r"\b\d{4}-(?:\d{2}(?:-\d{2})?|Q[1-4])\b|\bQ[1-4]\b|^\s*\d+[.)]\s"
                      r"|\b\d{1,2}\s+(?:months?|quarters?|years?|weeks?|days?)\b", re.I | re.M)
_NUMBER_RE = re.compile(
    r"(?<![\w.])([-−]?\d(?:[\d,]*\d)?(?:\.\d+)?)(\s*%|\s*(?:crore|cr|lakhs?|lac|million|mn|billion|bn)\b)?",
    re.I)


def extract_numbers(text: str) -> list[dict]:
    """Numbers in a text with their scale applied: '4.04 crore' -> 40,400,000."""
    found = []
    for match in _NUMBER_RE.finditer(_SKIP_RE.sub(" ", text)):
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
        found.append({"text": match.group(0).strip(), "value": value * scale,
                      "is_percent": unit == "%", "tolerance": 0.5 * 10 ** -decimals * scale})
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
        tolerance = max(number["tolerance"], 1e-9 * max(target, 1.0))
        source = next((src for value, src in pool if abs(abs(value) - target) <= tolerance), None)
        checked.append({"text": number["text"], "value": round(number["value"], 4),
                        "verified": source is not None, "source": source})
    return checked
