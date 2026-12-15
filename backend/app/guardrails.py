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
                      r"|\b(?:sections?|steps?|rules?)\s+\d+(?:\.\d+)*[a-z]?\b|§\s*\d+(?:\.\d+)*[a-z]?\b",
                      re.I | re.M)  # labels, not data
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


def number_matches(number: dict, value: float) -> bool:
    """A number from extract_numbers() equals a value at the precision shown (signs ignored)."""
    target = abs(number["value"])
    # Half a unit of the last digit shown (+ a hair for float error: 12.4 lakh vs 12,35,000).
    tolerance = max(number["tolerance"] * (1 + 1e-9), 1e-9 * max(target, 1.0))
    return not number["bad_grouping"] and abs(abs(value) - target) <= tolerance


def check_numbers(answer: str, results: dict) -> list[dict]:
    """For each number in the answer: is it backed by a tool result, and which one?"""
    pool = collect_tool_numbers(results)
    checked = []
    for number in extract_numbers(answer):
        source = next((src for value, src in pool if number_matches(number, value)), None)
        checked.append({"text": number["text"], "value": round(number["value"], 4),
                        "verified": source is not None, "source": source})
    return checked


# ----------------------------------------------------------------------------- record ids
# "every record an answer names must be a record the model was shown". check_numbers() only asks
# whether a number appears ANYWHERE in the results, so "PO 114" passes when 114 is some amount or
# count. check_ids() is stricter: a reference ("PO 113", "order #113", "POs 61, 113 and 169",
# "ID 113", "#113") must match a value of an id column in rows the model saw for that table.
# Ids written in the request, the context or other text (e.g. an earlier step's answer) count too.

# Keyword -> table it names (None = any table).
_ID_KEYWORDS = {"po": "purchase_orders", "purchase order": "purchase_orders", "order": "purchase_orders",
                "id": None, "#": None}
# A record id: digits not followed by more digits or by ",5" / ".5" / "-07" (amounts, decimals, dates),
# so "order 6,85,000" or "order 2026-07" is never an id.
_ID_NUM = r"(\d+)(?!\d|[,.\-/]\d)"
_ID_REF_RE = re.compile(
    r"(?:\b(?P<kw>POs?|purchase\s+orders?|orders?|IDs?)\b\s*(?:#|no\.?|number|-|:)?\s*"
    r"|(?<!the )(?<!ranked )(?<![\w#])(?P<hash>#))"   # a bare "#113" (not a rank like "the #1 product")
    + _ID_NUM
    + r"(?P<more>(?:\s*(?:,\s*(?:and\s+|or\s+)?|and\s+|or\s+|&\s*)(?:POs?\s*)?#?\d+(?!\d|[,.\-/]\d))*)", re.I)
_FOREIGN_KEYS = {"division_id": "divisions", "region_id": "regions", "product_id": "products"}


def extract_id_refs(text: str) -> list[dict]:
    """Record references in a text: [{text, table|None, id, start, end}] ("POs 61 and 113" gives two).
    end = where the text written next to the record starts; None for all but the last id of a
    list ("POs 61 and 113 (BDT 12.4 lakh)": the amount is next to 113 only)."""
    refs = []
    for m in _ID_REF_RE.finditer(normalise_dashes(text)):
        word = re.sub(r"\s+", " ", (m["kw"] or "#").lower()).rstrip("s")
        label = {"po": "PO", "purchase order": "PO", "order": "order", "id": "ID", "#": "#"}[word]
        numbers = [m.group(3), *re.findall(r"(\d+)(?!\d|[,.\-/]\d)", m["more"] or "")]
        for i, number in enumerate(numbers):
            refs.append({"text": f"#{number}" if label == "#" else f"{label} {number}",
                         "table": _ID_KEYWORDS[word], "id": int(number), "start": m.start(),
                         "end": m.end() if i == len(numbers) - 1 else None})
    return refs


def _tables_of(sql: str) -> set[str]:
    import sqlglot   # local import: only needed when a result has SQL
    try:
        return {t.name.lower() for t in sqlglot.parse_one(sql, read="sqlite").find_all(sqlglot.exp.Table)}
    except sqlglot.errors.ParseError:
        return set()


def collect_shown_ids(results: dict) -> dict[str, set[int]]:
    """Ids the model saw, by table: {"purchase_orders": {61, 113}, "*": {ids from text}}.
    A result with SQL gives its id columns ("id" or "*_id") to the tables it reads; foreign keys
    (division_id...) go to their own table. Ids named in any text count for every table."""
    shown: dict[str, set[int]] = {"*": set()}

    def add(table: str, value) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value).is_integer():
            shown.setdefault(table, set()).add(int(value))

    def walk(obj) -> None:
        if isinstance(obj, str):
            shown["*"].update(r["id"] for r in extract_id_refs(obj))
        elif isinstance(obj, (list, tuple)):
            for value in obj:
                walk(value)
        elif isinstance(obj, dict):
            if isinstance(obj.get("rows"), list):
                tables = _tables_of(obj["sql"]) if isinstance(obj.get("sql"), str) else set()
                for row in obj["rows"]:
                    for key, value in (row.items() if isinstance(row, dict) else []):
                        key = str(key).lower()
                        if key in _FOREIGN_KEYS:
                            add(_FOREIGN_KEYS[key], value)
                        elif key == "id" or key.endswith("_id"):
                            for table in tables or {"*"}:
                                add(table, value)
            for key, value in obj.items():
                if key != "rows":
                    walk(value)
            # row text (e.g. a vendor name) may also name a record
            walk([v for row in obj.get("rows") or [] if isinstance(row, dict) for v in row.values()
                  if isinstance(v, str)])

    walk(list(results.values()))
    return shown


def check_ids(answer: str, results: dict) -> list[dict]:
    """For each record reference in the answer: was that id shown for that table?"""
    shown = collect_shown_ids(results)
    every = set().union(*shown.values())
    checked = []
    for ref in extract_id_refs(answer):
        allowed = every if ref["table"] is None else shown.get(ref["table"], set()) | shown["*"]
        checked.append({**ref, "verified": ref["id"] in allowed})
    return checked


# ----------------------------------------------------------------------------- id-amount pairing
# "PO 113 (7,95,500 BDT)" passes the number and id checks when 7,95,500 is PO 169's amount.
# wrong_pairs() reads the text written next to each record (up to the next record, line,
# ";" or sentence end) and flags a number there that is NOT in that record's own row, NOT in
# the given texts (request, context, policy: thresholds like "above 5,00,000"), but IS in
# another record's row: a value copied from the wrong record.

_SEGMENT_END_RE = re.compile(r"\n|;|\.(?:\s|$)")


def _row_values(results: dict) -> dict[tuple[str, int], list[float]]:
    """(table, id) -> the numbers in that record's shown rows (not its id columns)."""
    rows: dict[tuple[str, int], list[float]] = {}
    for view in results.values():
        if not (isinstance(view, dict) and isinstance(view.get("rows"), list) and isinstance(view.get("sql"), str)):
            continue
        tables = _tables_of(view["sql"])
        for row in view["rows"]:
            if not isinstance(row, dict):
                continue
            ids = [v for k, v in row.items() if str(k).lower() == "id" or (
                str(k).lower().endswith("_id") and str(k).lower() not in _FOREIGN_KEYS)]
            values = [float(v) for k, v in row.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
                      and not (str(k).lower() == "id" or str(k).lower().endswith("_id"))]
            for table in tables:
                for record in ids:
                    if isinstance(record, (int, float)) and float(record).is_integer():
                        rows.setdefault((table, int(record)), []).extend(values)
    return rows


def wrong_pairs(answer: str, results: dict) -> list[str]:
    """Numbers written next to a record that belong to a different record: ["7,95,500 next to PO 113"]."""
    rows = _row_values(results)
    given = [v for v, _src in collect_tool_numbers({k: v for k, v in results.items() if not isinstance(v, dict)})]
    text = normalise_dashes(answer)
    refs = extract_id_refs(answer)
    starts = sorted({r["start"] for r in refs})
    found = []
    for ref in refs:
        # A list ("POs 61, 113 and 169: 6.85, 12.4 and 7.95 lakh") owns the values of all its ids.
        group = [r for r in refs if r["start"] == ref["start"]]
        own = [v for r in group for v in rows.get((r["table"], r["id"]), [])]
        if ref["end"] is None or not own:
            continue                  # not the last id of a list, or no row of it was shown
        stop = next((s for s in starts if s >= ref["end"]), len(text))
        segment = text[ref["end"]:stop]
        if cut := _SEGMENT_END_RE.search(segment):
            segment = segment[:cut.start()]
        others = [v for (table, record), values in rows.items()
                  if table == ref["table"] and record not in {r["id"] for r in group} for v in values]
        for number in extract_numbers(segment):
            if any(number_matches(number, v) for v in own + given):
                continue
            if any(number_matches(number, v) for v in others):
                found.append(f"{number['text']} next to {ref['text']}")
    return list(dict.fromkeys(found))


def unverified_values(answer: str, results: dict) -> list[str]:
    """Numbers and record ids in an answer that the results do not back (the repair turn and the
    UI flags use this): numbers first, then wrong ids such as "PO 114", then numbers written next
    to the wrong record ("7,95,500 next to PO 113")."""
    numbers = [n["text"] for n in check_numbers(answer, results) if not n["verified"]]
    ids = [r["text"] for r in check_ids(answer, results) if not r["verified"]]
    ids = [i for i in dict.fromkeys(ids) if i.split()[-1].lstrip("#") not in numbers]
    return numbers + ids + wrong_pairs(answer, results)


# ----------------------------------------------------------------------------- citations (M4)
# "every cited section must be among the retrieved results". A citation looks like
# "Procurement Policy, Section 3.1" (or "§3.1", "Sections 3.1 and 3.2", "Section 3.1 / 3.3"). A citation is verified
# when doc_search returned that section, a split part of it (3.1a) or, for "Section 3", any 3.x.

_SECTION_NUM = r"\d+(?:\.\d+)*[a-z]?"
_CITATION_RE = re.compile(
    rf"(?:(?P<doc>(?:[A-Z][\w&-]*\s+(?:(?:and|&|of)\s+)?)*?[A-Z][\w&-]*\s+Policy)\s*[,(:–-]?\s*)?"
    rf"(?:Sections?|Sec\.|§)\s*(?P<nums>{_SECTION_NUM}(?:\s*(?:,|/|and|&|or)\s*(?:§\s*)?{_SECTION_NUM})*)")


_LEADING_WORDS_RE = re.compile(r"^(?:(?:See|In|Per|Under|The|Our|Also|As|According|From|And|This|That)\s+)+")


def _clean_doc_name(doc: str | None, known_docs: list[str]) -> str | None:
    """'See Procurement Policy' -> 'Procurement Policy' (a known name, or minus filler words)."""
    if not doc:
        return None
    for name in sorted(known_docs, key=len, reverse=True):
        if doc.lower().endswith(name.lower()):
            return name
    return _LEADING_WORDS_RE.sub("", doc)


# No-break, narrow no-break, figure, thin and other special spaces -> " " ("Procurement\u202fPolicy").
_SPACES = str.maketrans({c: " " for c in "\u00a0\u2007\u2009\u200a\u202f\u205f\u3000\u2002\u2003\u2004\u2005\u2006\u2008"})


def normalise_spaces(text: str) -> str:
    return text.translate(_SPACES)


def extract_citations(text: str, known_docs: list[str] | None = None) -> list[dict]:
    """Citations in an answer, in order, without duplicates: [{text, doc_name|None, section}].
    Special spaces count as normal spaces (models write "Procurement\u202fPolicy")."""
    found, seen = [], set()
    for match in _CITATION_RE.finditer(normalise_spaces(text)):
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


# ----------------------------------------------------------------------------- rule coverage
# "no rule is silently skipped": when a data step checks records against the rules a doc step
# found, every rule section must appear in the answer, either with its result ("PO 81 broke
# Section 4.1") or in a "Not checked: Section 4.1 - <reason>" line.

_RULE_RE = re.compile(rf"\brules?\s+(?P<num>{_SECTION_NUM})\b", re.I)


def mentioned_sections(text: str) -> list[dict]:
    """Sections a text names: citations ("Section 4.1", "§4.1", "Sections 3.1 and 4.1") and "rule 4.1"."""
    found = [{"doc_name": c["doc_name"], "section": c["section"]} for c in extract_citations(text)]
    return found + [{"doc_name": None, "section": m["num"]} for m in _RULE_RE.finditer(text)]


def missing_sections(text: str, rules: list[dict]) -> list[dict]:
    """The rules ({doc_name, section, ...}) that a text never names. A mention of a part (3.1a)
    covers 3.1; "Section 3" does not cover 3.1."""
    named = mentioned_sections(text)
    return [r for r in rules
            if not any(section_matches(r["section"], n["section"])
                       and (not n["doc_name"] or n["doc_name"].lower() == r["doc_name"].lower()) for n in named)]


def section_list(rules: list[dict]) -> str:
    """'Section 4.1' or 'Sections 3.4 and 4.1'."""
    nums = [r["section"] for r in rules]
    if len(nums) == 1:
        return f"Section {nums[0]}"
    return f"Sections {', '.join(nums[:-1])} and {nums[-1]}"


def not_checked_lines(rules: list[dict]) -> list[str]:
    return [f"Not checked: Section {r['section']} - not verified" for r in rules]

