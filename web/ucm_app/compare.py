"""What to read beside a comparison of two groups (#263).

No Streamlit import: plain functions, tested headless
(``tests/test_compare_notes.py``). The Compare view shows what these
return under its figures; ``docs/metrics.md`` §4.1 is the long form.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

# On `next` until 0.10 is released, as the other links to the docs.
READING_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/blob/"
               "next/docs/metrics.md#41-reading-a-comparison-between-groups")


def _cases(n: int) -> str:
    return f"{n:,} case" + ("" if n == 1 else "s")


def comparison_notes(members: Sequence[Tuple[str, str, int]],
                     smallest_group: int, working_clock: bool = False,
                     has_durations: bool = True) -> List[str]:
    """The lines to show under a comparison, possibly none.

    ``members`` is ``(tag, label, cases)`` for each side (``("A",
    "Health", 2)``). A side with fewer cases than ``smallest_group`` (the
    project's *Smallest group*, the same threshold the export check uses)
    is named with its number of cases and what that number means: said
    only when it applies, about these figures, not as a standing
    disclaimer. With durations on the working clock, one line says so:
    a duration means nothing without its clock.
    """
    k = max(1, int(smallest_group or 1))
    notes: List[str] = []
    small = [(tag, label, n) for tag, label, n in members if n < k]
    if small:
        who = " and ".join(f"**{tag}** ({label}) has {_cases(n)}"
                           for tag, label, n in small)
        notes.append(
            f"{who}: a mean over fewer than {k} cases moves a lot with one "
            "case, and the log says these cases differed, not why. "
            f"[Reading a comparison]({READING_URL}).")
    if working_clock and has_durations:
        notes.append("Durations are on the **working clock** (the business "
                     "calendar), not around the clock.")
    return notes
