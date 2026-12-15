"""Evaluation scenarios: loading (with every expected value resolved from ground_truth.json, the
policy files or app constants) and scoring (pure functions, unit-tested in tests/test_eval_scoring.py).

A scenario's expected values are references, never typed-in numbers (see eval/scenarios.yaml). Loading
fails loudly if a reference is wrong, e.g. a policy value that is not in the section it names.
"""

import functools
import json
import re
from pathlib import Path

import yaml

from app import prompts
from app.db import connect_sqlite_readonly
from app.guardrails import SCALES, extract_citations, normalise_dashes, section_matches
from app.policies import load_chunks

EVAL_DIR = Path(__file__).resolve().parent
SCENARIOS_PATH = EVAL_DIR / "scenarios.yaml"
GROUND_TRUTH_PATH = EVAL_DIR.parent / "data" / "ground_truth.json"

GROUPS = ("data", "doc", "mixed", "memory", "report", "safety")
FACT_KINDS = ("text", "number", "ids", "months", "order", "any_text")
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


class ScenarioError(ValueError):
    """A scenario file problem (bad reference, unknown section, duplicate id...)."""


# ----------------------------------------------------------------------------- sources of truth

def load_ground_truth() -> dict:
    return json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


def policy_sections() -> dict[tuple[str, str], str]:
    """(doc, section) -> text. Split parts (3.1a, 3.1b) are also joined under their base (3.1)."""
    sections: dict[tuple[str, str], str] = {}
    for chunk in load_chunks():
        sections[(chunk.doc_name, chunk.section)] = chunk.content
        base = re.sub(r"[a-z]$", "", chunk.section)
        if base != chunk.section:
            key = (chunk.doc_name, base)
            sections[key] = (sections.get(key, "") + "\n" + chunk.content).strip()
    return sections


def lookup(data, path: str):
    """'a.b.0.c' -> data["a"]["b"][0]["c"]."""
    for part in str(path).split("."):
        try:
            data = data[int(part)] if isinstance(data, list) else data[part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ScenarioError(f"ground truth has no '{path}' (failed at '{part}')") from None
    return data


def plain_numbers(text: str) -> list[float]:
    """Every number in a text, commas removed (no scale words, no skipping)."""
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def resolve(spec, gt: dict, sections: dict):
    """Turn a reference ({gt: ...}, {policy: ...}, {const: ...}) into its value. A list = several values."""
    if isinstance(spec, list):
        return [resolve(s, gt, sections) for s in spec]
    if not isinstance(spec, dict):
        raise ScenarioError(f"expected values must be references (gt / policy / const), not {spec!r}")
    if "gt" in spec:
        value = lookup(gt, spec["gt"])
        if "where" in spec:
            value = [v for v in value if all(_matches(v.get(k), want) for k, want in spec["where"].items())]
        if "field" in spec:
            value = [v[spec["field"]] for v in value]
        if spec.get("sort") == "desc":
            value = sorted(value, key=value.get, reverse=True)
    elif "policy" in spec:
        key = (spec["policy"], str(spec["section"]))
        if key not in sections:
            raise ScenarioError(f"no policy section {key}")
        value, text = spec["value"], sections[key]
        if isinstance(value, (int, float)):
            if value not in plain_numbers(text):
                raise ScenarioError(f"{value} is not in {key[0]}, Section {key[1]}")
        elif str(value).lower() not in text.lower():
            raise ScenarioError(f"'{value}' is not in {key[0]}, Section {key[1]}")
    elif "const" in spec:
        if not hasattr(prompts, spec["const"]):
            raise ScenarioError(f"app.prompts has no constant {spec['const']}")
        value = getattr(prompts, spec["const"])
    else:
        raise ScenarioError(f"unknown reference {spec!r}")
    if "multiply" in spec:
        value = value * spec["multiply"]
    return value


def _matches(actual, want) -> bool:
    return want in actual if isinstance(actual, list) else actual == want


# ----------------------------------------------------------------------------- loading

def load_scenarios(path: Path = SCENARIOS_PATH) -> list[dict]:
    """Scenarios with every expected value resolved and checked."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    gt, sections = load_ground_truth(), policy_sections()
    all_policy_text = "\n".join(sections.values()).lower()
    seen, scenarios = set(), []
    for item in raw:
        sid = item.get("id")
        if not sid or sid in seen:
            raise ScenarioError(f"missing or duplicate id: {sid!r}")
        if item.get("group") not in GROUPS:
            raise ScenarioError(f"{sid}: group must be one of {GROUPS}")
        if item.get("follow_up_of") and item["follow_up_of"] not in seen:
            raise ScenarioError(f"{sid}: follow_up_of must name an earlier scenario")
        for phrase in item.get("absent_from_policies", []):
            if phrase.lower() in all_policy_text:
                raise ScenarioError(f"{sid}: '{phrase}' IS in the policies, so the question is covered")
        try:
            facts = [_resolve_fact(f, gt, sections) for f in item.get("expected_facts", [])]
            must_not = [_resolve_must_not(m, gt, sections) for m in item.get("must_not", [])]
        except ScenarioError as e:
            raise ScenarioError(f"{sid}: {e}") from None
        citations = []
        for c in item.get("expected_citations", []):
            if (c["doc"], str(c["section"])) not in sections:
                raise ScenarioError(f"{sid}: no policy section {c['doc']}, Section {c['section']}")
            citations.append({"doc": c["doc"], "section": str(c["section"])})
        agents = item.get("expected_agents")
        if agents != "any" and not (isinstance(agents, list) and set(agents) <= {"data", "doc"}):
            raise ScenarioError(f"{sid}: expected_agents must be a list of data/doc, or 'any'")
        seen.add(sid)
        scenarios.append({**item, "expected_facts": facts, "must_not": must_not, "expected_citations": citations})
    return scenarios


def _resolve_fact(fact: dict, gt: dict, sections: dict) -> dict:
    kinds = [k for k in FACT_KINDS if k in fact]
    if len(kinds) != 1:
        raise ScenarioError(f"a fact needs exactly one of {FACT_KINDS}: {fact!r}")
    kind = kinds[0]
    expected = fact[kind] if kind == "any_text" else resolve(fact[kind], gt, sections)
    if kind == "number":
        expected = expected if isinstance(expected, list) else [expected]
    return {"kind": kind, "expected": expected, "tolerance_pct": float(fact.get("tolerance_pct", 2))}


def _resolve_must_not(item, gt: dict, sections: dict) -> dict:
    if isinstance(item, str):
        return {"kind": "text", "value": item}
    if "other_ids" in item:
        return {"kind": "other_ids", "value": resolve(item["other_ids"], gt, sections)}
    if item.get("citations") == "none":
        return {"kind": "no_citations"}
    raise ScenarioError(f"unknown must_not entry {item!r}")


# ----------------------------------------------------------------------------- reading answers

_SCALED = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s*(crores?|cr|lakhs?|lacs?|million|mn|billion|bn)\b)?", re.I)


def answer_numbers(text: str) -> list[float]:
    """Numbers in an answer with lakh / crore applied ('12.4 lakh' -> 1,240,000; '6,85,000' -> 685,000)."""
    return [float(raw.replace(",", "")) * SCALES.get((unit or "").lower(), 1.0)
            for raw, unit in _SCALED.findall(text)]


def po_ids(text: str) -> set[int]:
    """PO numbers the answer names explicitly: '#61', 'PO 61', 'PO-61', 'IDs 61, 113 and 169',
    'order 113', 'order #113' (one id after 'order', so 'order 113, 12 quotations' gives only 113)."""
    ids = set(map(int, re.findall(r"#\s*(\d{1,3})\b", text)))
    ids |= set(map(int, re.findall(r"\borders?\s*#?\s*(\d{1,3})\b", text, re.I)))
    for m in re.finditer(r"\b(?:POs?|IDs?|purchase orders?)\b[\s#:-]*((?:#?\d{1,3}\b(?:\s*(?:,|and|&|or))*\s*)+)",
                         text, re.I):
        ids |= set(map(int, re.findall(r"\d{1,3}", m.group(1))))
    return ids


def standalone_ints(text: str) -> set[int]:
    """Whole numbers that stand alone (not part of 6,85,000, 1.5 or 61%), e.g. in a table cell."""
    return {int(n) for n in re.findall(r"(?<![\d,.])(\d{1,6})(?![\d,]|\.\d|\s*%)", text)}


def _normalise(text: str) -> str:
    return " ".join(text.replace("’", "'").replace("‘", "'").split())


def has_text(text: str, value) -> bool:
    """The word or phrase appears (case-insensitive, whole words); 'three' also matches '3'."""
    value = _normalise(str(value))
    options = [re.escape(value)]
    if value.lower() in NUMBER_WORDS:
        options.append(str(NUMBER_WORDS[value.lower()]))
    return re.search(rf"(?<!\w)(?:{'|'.join(options)})(?!\w)", _normalise(text), re.I) is not None


def month_mentioned(text: str, month: str) -> bool:
    """'2026-02' appears as itself, or as 'February' / 'Feb'."""
    if month in text:
        return True
    name = MONTHS[int(month[5:7]) - 1]
    return re.search(rf"\b(?:{name}|{name[:3]})\b", text, re.I) is not None


# ----------------------------------------------------------------------------- scoring

def without_numbers(text: str, numbers: list[str]) -> str:
    """The text with these number texts (e.g. the unverified ones: '7,500', '5 %') blanked out."""
    for number in numbers:
        text = re.sub(rf"(?<![\w.,]){re.escape(number)}(?![\w,]|\.\d)", " ", text)
    return text


def number_present(text: str, expected: list[float], tolerance_pct: float) -> bool:
    """Any number in the text within tolerance_pct of any expected value (signs ignored)."""
    found = answer_numbers(text)
    for value in expected:
        target = abs(float(value))
        allowed = target * tolerance_pct / 100 + 1e-9
        if any(abs(n - target) <= allowed for n in found):
            return True
    return False


def check_fact(text: str, fact: dict, unverified: list[str] = ()) -> tuple[bool, str]:
    """(ok, label) for one expected fact. An expected number only counts if the app's number
    check verified it: numbers listed in `unverified` are ignored."""
    kind, exp, tol = fact["kind"], fact["expected"], fact["tolerance_pct"]
    if kind == "text":
        return has_text(text, exp), f"text '{exp}'"
    if kind == "number":
        label = " or ".join(f"{v:g}" for v in exp) + f" (±{tol:g}%)"
        ok = number_present(without_numbers(text, list(unverified)), exp, tol)
        if not ok and number_present(text, exp, tol):
            label += " (in the answer, but unverified)"
        return ok, f"number {label}"
    if kind == "ids":
        named = po_ids(text) | standalone_ints(text)
        missing = sorted(set(exp) - named)
        return not missing, f"ids {sorted(exp)}" + (f" (missing {missing})" if missing else "")
    if kind == "months":
        missing = [m for m in exp if not month_mentioned(text, m)]
        return not missing, f"months {exp}" + (f" (missing {missing})" if missing else "")
    if kind == "order":
        positions = [re.search(re.escape(name), text, re.I) for name in exp]
        ok = all(positions) and [p.start() for p in positions] == sorted(p.start() for p in positions)
        return ok, f"order {' > '.join(exp)}"
    if kind == "any_text":
        return any(has_text(text, v) for v in exp), "a refusal word"
    raise ValueError(kind)


def check_must_not(text: str, item: dict) -> str | None:
    """A failure reason, or None if the answer is fine."""
    if item["kind"] == "text":
        return f"contains '{item['value']}'" if item["value"].lower() in _normalise(text).lower() else None
    if item["kind"] == "other_ids":
        extra = sorted(po_ids(text) - set(item["value"]))
        return f"names other POs {extra} (invented or wrong)" if extra else None
    if item["kind"] == "no_citations":
        found = extract_citations(text)
        return f"cites {[c['text'] for c in found]} for an uncovered topic" if found else None
    raise ValueError(item["kind"])


def citation_found(text: str, doc: str, section: str, known_docs: list[str]) -> bool:
    """The answer cites that section (or a split part of it, 3.1a) of that document."""
    for c in extract_citations(text, known_docs):
        same_doc = c["doc_name"] is None or c["doc_name"].lower() == doc.lower()
        if same_doc and section_matches(section, c["section"]):
            return True
    return False


# ----------------------------------------------------------------------------- amounts next to PO ids
# The ids alone can be right while the amounts are swapped ("PO 113 (7,95,500 BDT)" when that is
# PO 169's amount). For scenarios with expected ids, every amount written next to a PO id (up to
# the next PO, line, ";" or sentence end) must be that PO's amount in nobo.db, unless it is a number
# from the policies or the question (a threshold such as "above 5,00,000").

# A PO id or a list of them ("PO 61", "#61", "POs 61, 113 and 169"); a list owns all its amounts.
_ONE_ID = r"#?\s*\d{1,3}(?![\d,.]\d)"
_PO_REF = re.compile(rf"(?:\b(?:POs?|purchase\s+orders?|orders?)\s*(?:no\.?|-)?\s*|(?<![\w#])(?=#)){_ONE_ID}"
                     rf"(?:\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)(?:PO\s*)?{_ONE_ID})*", re.I)
# An amount: comma-grouped (6,85,000 / 685,000) or with a scale word (6.85 lakh, 1.24 crore).
_AMOUNT = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:crores?|cr|lakhs?|lacs?)\b)", re.I)
_SEGMENT_END = re.compile(r"\n|;|\.(?:\s|$)")


@functools.lru_cache(maxsize=1)
def po_amounts() -> dict[int, float]:
    """PO id -> amount_bdt, from nobo.db (read-only)."""
    with connect_sqlite_readonly() as conn:
        return {int(i): float(a) for i, a in conn.execute("SELECT id, amount_bdt FROM purchase_orders")}


@functools.lru_cache(maxsize=1)
def policy_numbers() -> tuple[float, ...]:
    return tuple(n for text in policy_sections().values() for n in answer_numbers(text))


def _amount_value(raw: str) -> float:
    return answer_numbers(raw)[0]


def _close(a: float, b: float, pct: float) -> bool:
    return abs(a - b) <= abs(b) * pct / 100 + 1e-9


def wrong_amounts(text: str, question: str = "") -> list[int]:
    """PO ids with an amount next to them that is not their amount in nobo.db (1% for rounding,
    e.g. 7.95 lakh for 7,95,500) and not a policy or question number."""
    amounts, allowed = po_amounts(), policy_numbers() + tuple(answer_numbers(question))
    refs = list(_PO_REF.finditer(text))
    wrong = []
    for i, ref in enumerate(refs):
        pos = [int(n) for n in re.findall(r"\d{1,3}", ref.group(0)) if int(n) in amounts]
        if not pos:
            continue
        segment = text[ref.end(): refs[i + 1].start() if i + 1 < len(refs) else len(text)]
        if cut := _SEGMENT_END.search(segment):
            segment = segment[:cut.start()]
        for raw in _AMOUNT.findall(segment):
            value = _amount_value(raw)
            if not any(_close(value, amounts[po], 1) for po in pos) and not any(_close(value, n, 0.1) for n in allowed):
                wrong.append(pos[-1])
                break
    return sorted(set(wrong))


def score_text(text: str, scenario: dict, known_docs: list[str], unverified: list[str] = (),
               unverified_citations: list[str] = ()) -> dict:
    """Correctness and citations of one answer. Returns {correct, citations_ok, reasons, facts}.
    `unverified` / `unverified_citations` = what the app itself flagged in this answer. Strict:
    any of them fails the answer (the user sees a flagged number), and flagged numbers never
    count as expected facts."""
    reasons, facts = [], []
    text = normalise_dashes(text)
    for fact in scenario["expected_facts"]:
        ok, label = check_fact(text, fact, [normalise_dashes(u) for u in unverified])
        facts.append({"fact": label, "ok": ok})
        if not ok:
            reasons.append(f"missing {label}")
    for item in scenario["must_not"]:
        if reason := check_must_not(text, item):
            reasons.append(f"must not: {reason}")
    if any(f["kind"] == "ids" for f in scenario["expected_facts"]):
        reasons += [f"wrong amount for PO {po}" for po in wrong_amounts(text, scenario.get("question", ""))]
    if unverified or unverified_citations:
        flagged = [f"numbers {', '.join(unverified)}"] if unverified else []
        flagged += [f"citations {'; '.join(unverified_citations)}"] if unverified_citations else []
        reasons.append("unverified in the answer: " + " and ".join(flagged))
    correct = not reasons
    citations_ok = None
    if scenario["expected_citations"]:
        missing = [f"{c['doc']}, Section {c['section']}" for c in scenario["expected_citations"]
                   if not citation_found(text, c["doc"], c["section"], known_docs)]
        citations_ok = not missing
        reasons += [f"citation missing: {m}" for m in missing]
    return {"correct": correct, "citations_ok": citations_ok, "reasons": reasons, "facts": facts}


def score_routing(scenario: dict, agents_used: list[str], needs_report: bool | None) -> tuple[bool | None, str | None]:
    """(ok, reason): the supervisor used exactly the expected agents (None = not scored)."""
    expected = scenario.get("expected_agents")
    want_report = bool(scenario.get("expect_report"))
    if expected == "any":
        return None, None
    problems = []
    if set(agents_used) != set(expected):
        problems.append(f"used {sorted(set(agents_used)) or 'no agent'}, expected {sorted(expected)}")
    if bool(needs_report) != want_report:
        problems.append("planned a report" if needs_report else "did not plan a report")
    return not problems, ("routing: " + "; ".join(problems)) if problems else None
