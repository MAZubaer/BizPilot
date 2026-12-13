"""Policy documents (data/policies/*.md): parse them into citable chunks.

Each policy is Markdown with numbered sections:
    # Nobo Industries Ltd. – Procurement Policy
    ## Section 3. Approval levels
    **3.1 Approval limits.** Every PO must be approved ...   (+ any table below it)

One chunk = one numbered section such as 3.1, the unit that answers cite
("Procurement Policy, Section 3.1"). A section longer than DOC_CHUNK_MAX_WORDS is split
at paragraph (or sentence) boundaries into 3.1a, 3.1b, ... Text before Section 1
(the document info table) is not a policy rule and is skipped.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app import config

_DOC_TITLE_RE = re.compile(r"^#\s+.*?[–-]\s*(?P<name>.+?)\s*$")
_SECTION_RE = re.compile(r"^##\s+Section\s+(?P<num>\d+)\.\s*(?P<title>.+?)\s*$")
_SUBSECTION_RE = re.compile(r"^\*\*(?P<num>\d+\.\d+)\s+(?P<title>[^*]+?)\.?\*\*\s*(?P<rest>.*)$")


@dataclass(frozen=True)
class Chunk:
    doc_name: str        # "Procurement Policy"
    section: str         # "3.1", or "3.1a" when split
    title: str           # "Approval limits"
    parent: str          # "Approval levels" (the "## Section 3." heading)
    content: str         # the section text, starting with "3.1 Approval limits."

    @property
    def citation(self) -> str:
        return f"{self.doc_name}, Section {self.section}"

    def embedding_text(self) -> str:
        """What gets embedded: the text plus where it sits, so 'approval' finds Section 3."""
        return f"{self.doc_name}, Section {self.section} ({self.parent}: {self.title})\n{self.content}"


def word_count(text: str) -> int:
    return len(text.split())


def chunk_policy(markdown: str, max_words: int = config.DOC_CHUNK_MAX_WORDS) -> list[Chunk]:
    """Split one policy document into chunks, one per numbered section."""
    doc_name, parent, current, chunks = None, "", None, []

    def close():
        text = "\n".join(current["lines"]).strip() if current else ""
        if text:  # a heading followed only by subsections has no text of its own
            chunks.extend(_split(doc_name, parent=current["parent"], section=current["num"],
                                 title=current["title"], text=text, max_words=max_words))

    for line in markdown.splitlines():
        if doc_name is None and (m := _DOC_TITLE_RE.match(line)):
            doc_name = m["name"]
        elif m := _SECTION_RE.match(line):
            close()
            parent = m["title"]
            # Text directly under "## Section N." (before any N.1) becomes chunk "N".
            current = {"num": m["num"], "title": parent, "parent": parent, "lines": []}
        elif m := _SUBSECTION_RE.match(line):
            close()
            current = {"num": m["num"], "title": m["title"].strip(), "parent": parent,
                       "lines": [f"{m['num']} {m['title'].strip()}. {m['rest']}".rstrip()]}
        elif current is not None:
            current["lines"].append(line)
    close()
    if doc_name is None:
        raise ValueError("Policy has no '# Company – Policy name' title line.")
    return chunks


def _split(doc_name, parent, section, title, text, max_words) -> list[Chunk]:
    """One chunk if short enough, else 3.1a, 3.1b, ... packed paragraph by paragraph."""
    if word_count(text) <= max_words:
        return [Chunk(doc_name, section, title, parent, text)]
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        if word_count(paragraph) <= max_words:
            pieces.append(paragraph)
        else:  # a very long paragraph: fall back to sentences
            pieces.extend(re.split(r"(?<=[.!?])\s+", paragraph))
    parts, current = [], ""
    for piece in pieces:
        if current and word_count(current) + word_count(piece) > max_words:
            parts.append(current)
            current = piece
        else:
            current = f"{current}\n\n{piece}" if current else piece
    parts.append(current)
    return [Chunk(doc_name, f"{section}{chr(ord('a') + i)}", title, parent, part.strip())
            for i, part in enumerate(parts)]


def policy_files() -> list[Path]:
    return sorted(config.POLICIES_DIR.glob("*.md"))


def load_chunks() -> list[Chunk]:
    return [c for path in policy_files() for c in chunk_policy(path.read_text(encoding="utf-8"))]


@lru_cache(maxsize=1)
def policy_outline() -> str:
    """One line per document with its top-level sections (for the doc agent's system prompt)."""
    lines = []
    for path in policy_files():
        chunks = chunk_policy(path.read_text(encoding="utf-8"))
        parents = list(dict.fromkeys((c.section.split(".")[0], c.parent) for c in chunks))
        lines.append(f"- {chunks[0].doc_name}: " + "; ".join(f"{n} {t}" for n, t in parents))
    return "\n".join(lines)
