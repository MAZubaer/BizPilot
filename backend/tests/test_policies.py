"""Tests for the policy chunker (app.policies) and the ingest plan (no network)."""

import dataclasses

import pytest

from app import config
from app.policies import Chunk, chunk_policy, load_chunks, policy_outline, word_count
from scripts.ingest_policies import content_hash, plan_ingest

SAMPLE = """# Nobo Industries Ltd. – Sample Policy

| | |
|---|---|
| Document | NI-POL-999 |

*Fictional.*

## Section 1. Scope

**1.1 Purpose.** Short purpose.

**1.2 Table rule.** Limits below:

| Value | Approver |
|---|---|
| Up to 10 | Manager |

## Section 2. Rules without subsections

Text directly under the section heading.
"""


def test_one_chunk_per_numbered_section_with_doc_section_and_title():
    chunks = chunk_policy(SAMPLE)
    assert [(c.doc_name, c.section, c.title, c.parent) for c in chunks] == [
        ("Sample Policy", "1.1", "Purpose", "Scope"),
        ("Sample Policy", "1.2", "Table rule", "Scope"),
        ("Sample Policy", "2", "Rules without subsections", "Rules without subsections")]
    assert chunks[0].content == "1.1 Purpose. Short purpose."
    assert "| Up to 10 | Manager |" in chunks[1].content          # tables stay with their section
    assert all("NI-POL-999" not in c.content for c in chunks)       # document info table skipped
    assert chunks[1].citation == "Sample Policy, Section 1.2"
    assert chunks[1].embedding_text().startswith("Sample Policy, Section 1.2 (Scope: Table rule)\n")


def test_long_sections_are_split_into_lettered_parts():
    paragraphs = "\n\n".join(" ".join(f"p{i}w{j}" for j in range(120)) for i in range(4))  # 480 words
    long_policy = f"# Co – Long Policy\n## Section 3. Big\n**3.2 Huge.** Intro.\n\n{paragraphs}\n"
    chunks = chunk_policy(long_policy, max_words=300)
    assert [c.section for c in chunks] == ["3.2a", "3.2b"]
    assert all(c.title == "Huge" and word_count(c.content) <= 300 for c in chunks)
    assert " ".join(c.content for c in chunks).split() == f"3.2 Huge. Intro. {paragraphs}".split()  # nothing lost


def test_a_single_huge_paragraph_is_split_by_sentences():
    sentences = " ".join(f"Sentence {i} has a few more words in it." for i in range(80))  # 720 words
    chunks = chunk_policy(f"# Co – P Policy\n## Section 1. A\n**1.1 B.** {sentences}\n", max_words=300)
    assert [c.section for c in chunks] == ["1.1a", "1.1b", "1.1c"]
    assert all(word_count(c.content) <= 300 for c in chunks)


def test_policy_without_title_is_rejected():
    with pytest.raises(ValueError, match="title line"):
        chunk_policy("## Section 1. A\n**1.1 B.** text\n")


def test_real_policies_chunk_into_unique_citable_sections():
    chunks = load_chunks()
    keys = [(c.doc_name, c.section) for c in chunks]
    assert len(keys) == len(set(keys)) == 71
    assert {c.doc_name for c in chunks} == {"Procurement Policy", "Travel and Expense Policy", "Leave Policy"}
    assert all(c.content.strip() and word_count(c.content) <= config.DOC_CHUNK_MAX_WORDS for c in chunks)
    approval = next(c for c in chunks if c.citation == "Procurement Policy, Section 3.1")
    assert "Above 5,00,000 | Director" in approval.content
    assert "3 Approval levels" in policy_outline() and "5 Sick leave" in policy_outline()


# ----------------------------------------------------------------------------- ingest plan

def test_ingest_plan_skips_unchanged_reembeds_changed_and_deletes_stale():
    a, b, c = (Chunk("P Policy", s, "T", "Parent", f"{s} text") for s in ("1.1", "1.2", "1.3"))
    existing = {("P Policy", "1.1"): content_hash(a),            # unchanged
                ("P Policy", "1.2"): "old-hash",                 # changed
                ("P Policy", "9.9"): "gone"}                     # removed from the document
    to_embed, unchanged, stale = plan_ingest([a, b, c], existing)
    assert [x.section for x in to_embed] == ["1.2", "1.3"]       # changed + new
    assert unchanged == [a] and stale == [("P Policy", "9.9")]
    assert plan_ingest([a, b, c], {k: content_hash(x) for k, x in
                                   zip([("P Policy", "1.1"), ("P Policy", "1.2"), ("P Policy", "1.3")],
                                       [a, b, c])})[0] == []     # second run: nothing to embed


def test_content_hash_changes_with_text_title_or_model(monkeypatch):
    chunk = Chunk("P Policy", "1.1", "T", "Parent", "text")
    base = content_hash(chunk)
    assert content_hash(dataclasses.replace(chunk, content="text!")) != base
    assert content_hash(dataclasses.replace(chunk, title="Other")) != base
    monkeypatch.setattr(config, "EMBEDDING_DIM", 1536)
    assert content_hash(chunk) != base


def test_duplicate_sections_are_an_error():
    a = Chunk("P Policy", "1.1", "T", "Parent", "x")
    with pytest.raises(ValueError, match="Duplicate"):
        plan_ingest([a, a], {})
