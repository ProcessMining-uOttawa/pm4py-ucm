"""The CI workflows name every action by commit (#270).

A tag such as ``v5`` can be moved by the action's owner; a commit cannot.
Each ``uses:`` is a 40-hex commit followed by a comment naming the tag it
was taken from, so a reader and an updater both know what it is.
"""
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", re.M)


def test_every_action_is_pinned_by_commit_with_its_tag_named():
    found = 0
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for ref, rest in USES.findall(path.read_text(encoding="utf-8")):
            found += 1
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), (
                f"{path.name}: `uses: {ref}` is not pinned by commit")
            assert re.fullmatch(r"\s+# \S+", rest), (
                f"{path.name}: `uses: {ref}` does not name its tag in a "
                "comment (`# v5`)")
    assert found >= 20, "no `uses:` found: did the workflows move?"

