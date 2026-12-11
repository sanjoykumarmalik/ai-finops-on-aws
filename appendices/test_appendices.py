"""Offline checks for the appendices. Status: [TESTED-OFFLINE]."""
import glob
import pathlib
import re

import pytest
import yaml

import build_appendices as ba
import iam_reference as iam

HERE = pathlib.Path(__file__).resolve().parent
MANUSCRIPT = HERE.parent.parent / "manuscript"
needs_manuscript = pytest.mark.skipif(not (MANUSCRIPT / "ch01-the-one-decision.md").exists(),
                                      reason="manuscript not next to the repository")


def test_every_lab_action_exists_and_wildcards_are_justified():
    assert iam.check() == []


def test_kept_wildcards_are_still_used():
    used = set(iam.all_actions())
    assert set(iam.KEPT_WILDCARD) <= used


def test_every_lab_policy_is_in_appendix_a():
    text = ba.appendix_a()
    for p in glob.glob(str(HERE.parent / "ch*" / "iam-policy*.json")):
        assert pathlib.Path(p).relative_to(HERE.parent).as_posix() in text


def test_every_cur_column_used_is_documented_and_vice_versa():
    cols, _ = ba.sql_usage()
    dictionary = yaml.safe_load((HERE / "cur_columns.yaml").read_text())
    assert set(cols) == set(dictionary)
    for c, d in dictionary.items():
        assert d["meaning"] and d["ai_note"] and d["type"], c


@needs_manuscript
def test_glossary_terms_appear_in_their_chapter():
    g = yaml.safe_load((HERE / "glossary.yaml").read_text())
    chapters = {int(p.name[2:4]): p.read_text().lower() for p in MANUSCRIPT.glob("ch[0-9][0-9]-*.md")}
    for term, (ch, text) in g.items():
        name = re.sub(r"\s*\(.*\)", "", term).lower()
        abbr = re.search(r"\((.*)\)", term)
        assert name in chapters[ch] or (abbr and abbr.group(1).lower() in chapters[ch]), term
        assert text.endswith(".")


@needs_manuscript
def test_appendices_in_manuscript_are_current(tmp_path):
    for p in ba.build(MANUSCRIPT, tmp_path):
        assert p.read_text() == (MANUSCRIPT / p.name).read_text(), p.name


@needs_manuscript
def test_chapters_carry_no_source_lists():
    for p in sorted(MANUSCRIPT.glob("ch[0-9][0-9]-*.md")):
        assert "\n## Sources" not in p.read_text(), p.name

