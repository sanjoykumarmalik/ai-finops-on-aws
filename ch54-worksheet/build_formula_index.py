#!/usr/bin/env python3
"""Build formulas.csv, the index of every numbered formula in the book (Chapter 54).

Reads the manuscript's chapter files and records, for each formula, the line that defines it in its own chapter,
and the companion-repo files of that chapter that name it. Run from the repository root:
  python3 ch54-worksheet/build_formula_index.py ../manuscript
Status: [TESTED-OFFLINE] (the CSV it produced is checked by test_ch54.py).
"""
import csv
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATTERNS = [
    re.compile(r"^#+\s+(?:[\d.]+\s+)?Formula (\d+\.\d+):\s*(.*)$"),
    re.compile(r"^-?\s*\*\*Formula (\d+\.\d+)(?:\s*\(([^)]*)\))?[.:]?\*\*[.:]?\s*(.*)$"),
    re.compile(r"^\*\*Formula (\d+\.\d+)[,.]?\s*([^*]*)\*\*\s*(.*)$"),
    re.compile(r"^Formula (\d+\.\d+)\s+(.*)$"),
    re.compile(r"^\((\d+\.\d+)\)\s+(.*)$"),
    re.compile(r"^`[^`]+` prices each lever with \*\*Formula (\d+\.\d+)\*\*:?\s*(.*)$"),
    re.compile(r"^\*\*Formula (\d+\.\d+)\*\* (.*)$"),
]
MENTION = re.compile(r"Formula (\d+\.\d+)")


def clean(text):
    text = re.sub(r"[*`]", "", text)
    text = re.sub(r"^Formula \d+\.\d+:?\s*", "", text.strip()).strip(" :.")
    return text[:160]


def definitions(path):
    chapter = int(path.name[2:4])
    lines = path.read_text().splitlines()
    found = {}
    for i, line in enumerate(lines):
        for pat in PATTERNS:
            m = pat.match(line.strip())
            if not m or int(m.group(1).split(".")[0]) != chapter or m.group(1) in found:
                continue
            text = clean(" ".join(g for g in m.groups()[1:] if g))
            j = i + 1
            while len(text) < 12 and j < len(lines):          # name only: take the first line of what follows
                nxt = lines[j].strip()
                if nxt and not nxt.startswith("```"):
                    text = clean((text + ": " if text else "") + nxt)
                j += 1
            found[m.group(1)] = text
            break
    for i, line in enumerate(lines):                           # numbered formulas only mentioned in prose
        for num in MENTION.findall(line):
            if int(num.split(".")[0]) == chapter and num not in found:
                found[num] = clean(line.strip("- "))
    return chapter, found


def repo_files(chapter, number):
    dirs = [d for d in ROOT.glob(f"ch{chapter:02d}-*") if d.is_dir()]
    hits = []
    for d in dirs:
        for f in sorted(d.rglob("*")):
            if f.suffix in (".py", ".sql") and "test_" not in f.name and \
                    re.search(rf"(Formula {re.escape(number)}\b|\({re.escape(number)}\))", f.read_text()):
                hits.append(str(f.relative_to(ROOT)))
    return hits


def build(manuscript_dir, out):
    rows = []
    for path in sorted(pathlib.Path(manuscript_dir).glob("ch[0-9][0-9]-*.md")):
        chapter, found = definitions(path)
        for num, text in found.items():
            rows.append({"formula": num, "chapter": chapter, "definition": text,
                         "implemented_in": "; ".join(repo_files(chapter, num))})
    rows.sort(key=lambda r: tuple(int(x) for x in r["formula"].split(".")))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["formula", "chapter", "definition", "implemented_in"])
        w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    rows = build(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "manuscript",
                 pathlib.Path(__file__).resolve().parent / "formulas.csv")
    print(f"{len(rows)} formulas indexed")
