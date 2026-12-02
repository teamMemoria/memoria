"""Group corroborating claims into candidates.

Publication is a separate decision after inference.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime
from math import sqrt

from backend.entities.answer_changes import (
    DEFAULT_CHANGES,
    ChangeSettings,
    window_start,
)


@dataclass(frozen=True)
class AgreementSettings:
    """How much the calls must agree. Not the app's Settings in core/config.py."""

    agreement: float = 0.7  # share of a topic's calls that must agree for a candidate
    min_calls: int = 10  # calls a topic needs before anything is decided
    conflict_calls: int = 5  # calls each of two answers needs to be a conflict
    similarity: float = 0.3  # how alike two subjects must be to be one topic


DEFAULT = AgreementSettings()


def agrees(support: int, total: int, s: AgreementSettings = DEFAULT) -> bool:
    """Enough calls cover the topic, and enough of them give the same value."""
    return total >= s.min_calls and support / total >= s.agreement


@dataclass(frozen=True)
class Claim:
    """One value an agent gave in one call.

    ``scope`` is (category, membership levels, unit): only claims with the same
    scope can be about the same thing. ``subject`` is the words saying what the
    value is about. ``at`` is when the call happened, if known.
    """

    call_id: str
    scope: tuple[str, tuple[str, ...], str]
    value: str
    subject: frozenset[str]
    quote: str = ""
    at: datetime | None = None


@dataclass
class Topic:
    scope: tuple[str, tuple[str, ...], str]
    words: Counter
    values_by_call: dict[str, set[str]]
    example: dict[str, str]
    members: set[tuple[str, frozenset[str]]] = field(default_factory=set)
    times: dict[str, datetime | None] = field(default_factory=dict)

    def votes(self) -> list[tuple[str, int]]:
        """Calls per value, most first. A call that gave several values doesn't vote."""
        counts = Counter(
            next(iter(v)) for v in self.values_by_call.values() if len(v) == 1
        )
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))

    def voting_calls(self) -> int:
        """Calls that gave one answer. A call that gave several can't count for or
        against any of them, so it's left out of the total too."""
        return sum(len(values) == 1 for values in self.values_by_call.values())

    def decide(self, s: AgreementSettings) -> str:
        """``candidate``, ``conflict`` (for a manager) or ``undecided``."""
        votes, calls = self.votes(), self.voting_calls()
        if not votes:
            return "undecided"
        if agrees(votes[0][1], calls, s):
            return "candidate"
        if calls < s.min_calls:
            return "undecided"
        return (
            "conflict"
            if sum(n >= s.conflict_calls for _, n in votes) >= 2
            else "undecided"
        )

    def since_change(
        self, settings: ChangeSettings = DEFAULT_CHANGES
    ) -> tuple["Topic", datetime | None]:
        """This topic with only the calls since its answer last changed.

        Returns the topic as it is, and None, when nothing changed or when a
        call has no date, since then the calls can't be put in order.
        """
        calls = self.values_by_call
        if not calls or any(self.times.get(call) is None for call in calls):
            return self, None
        voting = sorted(
            (call for call, values in calls.items() if len(values) == 1),
            key=lambda call: (self.times[call], call),
        )
        start = window_start([next(iter(calls[call])) for call in voting], settings)
        if start == 0:
            return self, None
        since = self.times[voting[start]]
        recent = {call: v for call, v in calls.items() if self.times[call] >= since}
        return replace(self, values_by_call=recent), since


def similarity(a: Counter, b: Counter) -> float:
    dot = sum(n * b[w] for w, n in a.items())
    norm = sqrt(sum(n * n for n in a.values()) * sum(n * n for n in b.values()))
    return dot / norm if norm else 0.0


def learn(claims: list[Claim], s: AgreementSettings = DEFAULT) -> list[Topic]:
    """Group claims into topics.

    Claims with the same scope, value and subject are grouped first. Biggest
    group first, each joins the most similar topic in its scope, then similar
    topics merge. The order comes from the data, never from the input order.
    """
    groups: dict[tuple, set[str]] = defaultdict(set)
    examples: dict[tuple, str] = {}
    times = {c.call_id: c.at for c in claims}
    for c in claims:
        groups[c.scope, c.value, c.subject].add(c.call_id)
        key = (c.scope, c.value, c.subject)
        examples[key] = min(examples.get(key, c.quote), c.quote)

    topics: list[Topic] = []
    for (scope, value, subject), calls in sorted(
        groups.items(), key=lambda g: (-len(g[1]), g[0][0], g[0][1], sorted(g[0][2]))
    ):
        words = Counter(dict.fromkeys(subject, len(calls)))
        same_scope = [t for t in topics if t.scope == scope]
        best = max(same_scope, key=lambda t: similarity(t.words, words), default=None)
        if best is None or similarity(best.words, words) < s.similarity:
            best = Topic(scope, Counter(), defaultdict(set), {})
            topics.append(best)
        best.words.update(words)
        best.members.add((value, subject))
        best.example.setdefault(value, examples[scope, value, subject])
        for call in calls:
            best.values_by_call[call].add(value)
            best.times[call] = times[call]

    merged = True
    while merged:
        merged = False
        for a in topics:
            for b in topics:
                if (
                    a is not b
                    and a.scope == b.scope
                    and similarity(a.words, b.words) >= s.similarity
                ):
                    a.words.update(b.words)
                    a.members.update(b.members)
                    a.example = {**b.example, **a.example}
                    a.times.update(b.times)
                    for call, values in b.values_by_call.items():
                        a.values_by_call[call] |= values
                    topics.remove(b)
                    merged = True
                    break
            if merged:
                break
    return topics
