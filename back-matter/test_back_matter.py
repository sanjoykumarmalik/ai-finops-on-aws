"""Offline checks for the back matter. Status: [TESTED-OFFLINE]."""
import pathlib

import pytest
import yaml

import build_back_matter as bm

HERE = pathlib.Path(__file__).resolve().parent
MANUSCRIPT = HERE.parent.parent / "manuscript"
needs_manuscript = pytest.mark.skipif(not (MANUSCRIPT / "ch01-the-one-decision.md").exists(),
                                      reason="manuscript not next to the repository")
ACRONYMS = yaml.safe_load((HERE / "acronyms.yaml").read_text())


def test_compress_ranges():
    assert bm.compress(["3.2", "3.1", "3.3", "7.4", "12.10", "12.9"]) == "3.1–3.3, 7.4, 12.9–12.10"


def test_acronym_entries_are_expanded():
    for k, v in ACRONYMS.items():
        assert v and v[0].isalpha() and k not in bm.IGNORE, k


@needs_manuscript
def test_every_frequent_acronym_is_listed_and_every_entry_is_used():
    counts = bm.acronym_counts(MANUSCRIPT)
    unlisted = [k for k, n in counts.items()
                if n >= 3 and k not in ACRONYMS and k not in bm.IGNORE and k.rstrip("s") not in ACRONYMS]
    assert unlisted == []
    assert [k for k in ACRONYMS if not any(c.startswith(k) for c in counts)] == []


@needs_manuscript
def test_every_index_entry_has_locators():
    assert [t for t, hits in bm.locate(MANUSCRIPT).items() if not hits] == []


@needs_manuscript
def test_back_matter_in_manuscript_is_current(tmp_path):
    for p in bm.build(MANUSCRIPT, tmp_path):
        assert p.read_text() == (MANUSCRIPT / p.name).read_text(), p.name
