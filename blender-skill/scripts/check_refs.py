"""Check the skill's own cross-references: SKILL.md + references/*.md.

    python scripts/check_refs.py

Anchors are written `- **C.3 · ...**` and cited as `§C.3`. Numbering is global
across the whole skill, so moving a chapter between reference files is safe while
renumbering one silently breaks every citation that pointed at it. This walks
both directions and fails loudly:

Chapter letters run A-R (R = the maintenance booklet, which is checked like any
other chapter -- it used to be skipped, see LETTERS below). `§X.N` in prose is
the *generic* placeholder for "some entry", not a reference, and is deliberately
out of range.

  * an anchor defined twice           -> error (ambiguous citation target)
  * a citation with no anchor         -> error (dangling §ref)
  * an anchor VANISHED while something still cites it -> error. This is the
    reorganisation guard: when a chapter moves to another file its anchor must
    move with it. It deliberately does NOT fire for an anchor whose citations
    were all rewritten (the second bullet would have caught a straggler), so
    content that was moved out can simply be deleted instead of being left
    behind as a tombstone -- a dead "already moved, see the main file" bullet
    pays full context cost on every load and tells the reader nothing.
    Headings (not `§` references) are the way to point at a section that has no
    number of its own.

Run it after editing any prose in this skill. It needs no Blender and no network.
"""
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# A-R, not A-P: the R chapter (maintenance) was silently outside the check until
# the 08 -> 07 rename made the gap visible. Stop at R so the generic `§X.N`
# placeholder used in prose is not mistaken for a reference.
LETTERS = "A-R"
ANCHOR = re.compile(r"\*\*([%s])\.(\d+[a-z]?)\s*·" % LETTERS)
REF = re.compile(r"§([%s])\.(\d+[a-z]?)" % LETTERS)


def sources():
    return [os.path.join(ROOT, "SKILL.md")] + sorted(
        glob.glob(os.path.join(ROOT, "references", "*.md")))


def head_sources():
    """Relative paths of the skill's markdown files as committed at git HEAD.

    Taken from the committed tree rather than from today's filenames, so a
    booklet that has been renamed or deleted still contributes its anchors as a
    baseline. Without this, moving a whole file (as opposed to one chapter
    between files) silently disarms the lost-anchor check for everything in it.
    """
    try:
        listed = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD"],
                                cwd=ROOT, capture_output=True, text=True,
                                encoding="utf-8")
        if listed.returncode == 0:
            keep = [r for r in (l.strip() for l in listed.stdout.splitlines())
                    if r == "SKILL.md"
                    or (r.startswith("references/") and r.endswith(".md"))]
            if keep:
                return keep
    except OSError:
        pass                                   # git missing: that check is optional
    return [os.path.relpath(p, ROOT).replace(os.sep, "/") for p in sources()]


def head_anchors():
    """Anchors as committed at git HEAD, over every file that was there.

    Earlier this only looked at ``HEAD:SKILL.md``; once the chapters moved out of
    SKILL.md that check passed unconditionally, which is exactly the moment it is
    needed (a reorganisation). Returns {anchor: relative path}, and an empty dict
    when this is not a git checkout. A file that is new in the working tree just
    contributes nothing.
    """
    found = {}
    try:
        for rel in head_sources():
            blob = subprocess.run(["git", "show", "HEAD:" + rel], cwd=ROOT,
                                  capture_output=True, text=True, encoding="utf-8")
            if blob.returncode != 0 or not blob.stdout:
                continue                       # new file, or no git checkout here
            for letter, num in ANCHOR.findall(blob.stdout):
                found.setdefault("%s.%s" % (letter, num), rel)
    except OSError:
        pass                                   # git missing: that check is optional
    return found


def main():
    anchors, duplicates = {}, []
    citations = []
    for path in sources():
        rel = os.path.relpath(path, ROOT)
        text = open(path, encoding="utf-8").read()
        for letter, num in ANCHOR.findall(text):
            key = "%s.%s" % (letter, num)
            if key in anchors:
                duplicates.append((key, anchors[key], rel))
            anchors[key] = rel
        citations += [("%s.%s" % (m.group(1), m.group(2)), rel)
                      for m in REF.finditer(text)]

    dangling = sorted({(k, f) for k, f in citations if k not in anchors})

    cited = {k for k, _ in citations}
    was = head_anchors()                       # {anchor: file it lived in at HEAD}
    gone = set(was) - set(anchors)
    # Only a *cited* anchor can be lost -- do not "simplify" this back to
    # `lost = sorted(gone)`: an unresolvable citation is already reported as
    # dangling above, so a vanished anchor nobody points at is a completed move,
    # not a mistake. Keeping the rule this narrow is what lets a chapter be
    # absorbed elsewhere and then deleted outright instead of left as a
    # tombstone. Rationale + the four cases it was tested against: 07 §R.4.
    lost = sorted(k for k in gone if k in cited)

    print("%d anchors, %d citations across %d files"
          % (len(anchors), len(citations), len(sources())))
    for key, first, second in duplicates:
        print("ERROR duplicate anchor  %s  (%s, %s)" % (key, first, second))
    for key, where in dangling:
        print("ERROR dangling citation %s  <- %s" % (key, where))
    for key in lost:
        print("ERROR anchor lost vs git HEAD: %s  (was in %s, still cited elsewhere)"
              % (key, was[key]))
    if not (duplicates or dangling or lost):
        print("OK: every citation resolves, no duplicate or lost anchors")
    return 1 if (duplicates or dangling or lost) else 0


if __name__ == "__main__":
    sys.exit(main())
