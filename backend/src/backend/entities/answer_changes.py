"""Spot when the answer Agents give has changed, and since which call.

This uses ADWIN ("adaptive windowing") from Bifet and Gavaldà, "Learning from
Time-Changing Data with Adaptive Windowing", SIAM SDM 2007. Calls go in the
order they happened. ADWIN keeps the longest run of recent calls in which no
older part and newer part differ by more than chance would explain, and drops
everything before it. So there's no fixed time frame: a sudden switch cuts the
window after a handful of calls, and a steady answer keeps all of its history.

The cut rule is the paper's (section 3.2). For a split of the window into an
older part of n0 calls and a newer part of n1 calls, n = n0 + n1:

    m = 1 / (1/n0 + 1/n1)
    cut = sqrt(ln(4n / delta) / (2m))

and the older part is dropped when an answer's share differs by at least `cut`
between the two parts. Theorem 3.1 bounds the chance of a cut when nothing
changed at `delta`, and guarantees one when the shares differ by over 2 * cut.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import log, sqrt


@dataclass(frozen=True)
class ChangeSettings:
    # ADWIN's confidence. 0.002 is the default in river, scikit-multiflow and
    # CapyMOA, the usual Python implementations of ADWIN.
    delta: float = 0.002


DEFAULT_CHANGES = ChangeSettings()


def _cut(older: int, newer: int, delta: float) -> float:
    m = 1 / (1 / older + 1 / newer)
    return sqrt(log(4 * (older + newer) / delta) / (2 * m))


def _changed(window: Sequence[str], answers: list[str], delta: float) -> bool:
    """Whether some split of the window shows an answer's share changing."""
    totals = {answer: window.count(answer) for answer in answers}
    older = dict.fromkeys(answers, 0)
    for split in range(1, len(window)):
        older[window[split - 1]] += 1
        newer_calls = len(window) - split
        cut = _cut(split, newer_calls, delta)
        for answer in answers:
            newer = totals[answer] - older[answer]
            if abs(older[answer] / split - newer / newer_calls) >= cut:
                return True
    return False


def window_start(
    answers: Sequence[str], settings: ChangeSettings = DEFAULT_CHANGES
) -> int:
    """Index of the first call that still counts. 0 when nothing has changed.

    `answers` is one answer per call, oldest first.
    """
    distinct = sorted(set(answers))
    # One test per answer, so each gets an equal share of delta (Bonferroni).
    delta = settings.delta / max(len(distinct), 1)
    start = 0
    for end in range(2, len(answers) + 1):
        while _changed(answers[start:end], distinct, delta):
            start += 1
    return start
