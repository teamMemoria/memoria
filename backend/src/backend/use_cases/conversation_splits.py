"""Allocate conversations to deterministic development and evaluation partitions."""

import itertools
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass

HVB_DATASET = "HarperValleyBank"


@dataclass(frozen=True, order=True)
class ConversationRecord:
    conversation_id: str
    dataset: str
    topic: str
    agent_id: str


@dataclass(frozen=True)
class SplitResult:
    development: tuple[ConversationRecord, ...]
    evaluation: tuple[ConversationRecord, ...]


def _validate_records(
    records: list[ConversationRecord], development_ratio: float
) -> None:
    if not 0 < development_ratio < 1:
        raise ValueError("development_ratio must be between 0 and 1")
    if not records:
        raise ValueError("At least one conversation is required")

    seen = set()
    for record in records:
        for field in ("conversation_id", "dataset", "topic"):
            value = getattr(record, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Conversation {record.conversation_id!r} has no {field}"
                )
        if record.conversation_id in seen:
            raise ValueError(f"Duplicate conversation ID: {record.conversation_id}")
        seen.add(record.conversation_id)
        if record.dataset == HVB_DATASET and not record.agent_id.strip():
            raise ValueError(
                f"HVB conversation {record.conversation_id!r} has no identified Agent"
            )


def _hvb_split(
    records: list[ConversationRecord], evaluation_ratio: float, seed: int
) -> tuple[list[ConversationRecord], list[ConversationRecord]]:
    """Split HarperValley calls by Agent, so no Agent is in both sets.

    Tries every group of evaluation Agents and keeps the one that best keeps
    every topic on both sides, then gets closest to the target size, then
    closest to each topic's share.
    """
    by_agent = defaultdict(list)
    for record in records:
        by_agent[record.agent_id].append(record)
    if len(by_agent) < 2:
        raise ValueError("HVB splitting requires at least two identified Agents")

    evaluation_agent_count = round(len(by_agent) * evaluation_ratio)
    evaluation_agent_count = max(1, min(len(by_agent) - 1, evaluation_agent_count))

    agents = sorted(by_agent)
    random.Random(f"{seed}:HVB:agents").shuffle(agents)
    topic_totals = Counter(record.topic for record in records)
    target_total = len(records) * evaluation_ratio

    def score(candidate: tuple[str, ...]) -> tuple[int, float, float]:
        candidate_records = [
            record for agent in candidate for record in by_agent[agent]
        ]
        topic_counts = Counter(record.topic for record in candidate_records)
        missing_coverage = sum(
            topic_counts[topic] == 0 or topic_counts[topic] == total
            for topic, total in topic_totals.items()
        )
        topic_difference = sum(
            abs(topic_counts[topic] - total * evaluation_ratio)
            for topic, total in topic_totals.items()
        )
        return (
            missing_coverage,
            abs(len(candidate_records) - target_total),
            topic_difference,
        )

    candidates = itertools.combinations(agents, evaluation_agent_count)
    evaluation_agents = set(min(candidates, key=score))
    development, evaluation = [], []
    for agent, agent_records in by_agent.items():
        destination = evaluation if agent in evaluation_agents else development
        destination.extend(agent_records)
    return development, evaluation


def _topic_allocations(
    topic_sizes: dict[str, int], evaluation_ratio: float, seed: int, dataset: str
) -> dict[str, int]:
    """How many calls of each topic go to evaluation.

    Starts from each topic's share rounded down, keeping at least one call on
    each side when a topic has two or more. Then adds one call at a time to the
    topic with the largest rounding remainder (or takes one from the smallest)
    until the total hits the target. Ties go by a seeded shuffle, so every run
    gives the same split.
    """
    target = round(sum(topic_sizes.values()) * evaluation_ratio)
    allocations = {}
    remainders = {}
    for topic, size in topic_sizes.items():
        raw = size * evaluation_ratio
        allocations[topic] = math.floor(raw)
        remainders[topic] = raw - math.floor(raw)
        if size > 1:
            allocations[topic] = max(1, min(size - 1, allocations[topic]))

    tie_order = sorted(topic_sizes)
    random.Random(f"{seed}:{dataset}:allocation").shuffle(tie_order)
    rank = {topic: index for index, topic in enumerate(tie_order)}

    while sum(allocations.values()) < target:
        choices = [
            topic
            for topic, size in topic_sizes.items()
            if allocations[topic] < size - (1 if size > 1 else 0)
        ]
        if not choices:
            raise ValueError(f"Cannot create requested {dataset} evaluation split")
        topic = min(choices, key=lambda item: (-remainders[item], rank[item]))
        allocations[topic] += 1

    while sum(allocations.values()) > target:
        choices = [
            topic
            for topic, size in topic_sizes.items()
            if allocations[topic] > (1 if size > 1 else 0)
        ]
        if not choices:
            raise ValueError(
                f"Cannot preserve {dataset} topic coverage at the requested ratio"
            )
        topic = min(choices, key=lambda item: (remainders[item], rank[item]))
        allocations[topic] -= 1
    return allocations


def _stratified_split(
    records: list[ConversationRecord], evaluation_ratio: float, seed: int
) -> tuple[list[ConversationRecord], list[ConversationRecord]]:
    by_dataset_topic = defaultdict(list)
    for record in records:
        by_dataset_topic[(record.dataset, record.topic)].append(record)

    development, evaluation = [], []
    datasets = sorted({record.dataset for record in records})
    for dataset in datasets:
        topics = {
            topic: sorted(by_dataset_topic[(dataset, topic)])
            for current_dataset, topic in by_dataset_topic
            if current_dataset == dataset
        }
        allocations = _topic_allocations(
            {topic: len(topic_records) for topic, topic_records in topics.items()},
            evaluation_ratio,
            seed,
            dataset,
        )
        for topic in sorted(topics):
            topic_records = topics[topic]
            random.Random(f"{seed}:{dataset}:{topic}").shuffle(topic_records)
            evaluation_count = allocations[topic]
            evaluation.extend(topic_records[:evaluation_count])
            development.extend(topic_records[evaluation_count:])
    return development, evaluation


def create_splits(
    records: list[ConversationRecord], *, development_ratio: float, seed: int
) -> SplitResult:
    _validate_records(records, development_ratio)
    evaluation_ratio = 1 - development_ratio

    hvb = [record for record in records if record.dataset == HVB_DATASET]
    other = [record for record in records if record.dataset != HVB_DATASET]
    development, evaluation = [], []

    if hvb:
        hvb_development, hvb_evaluation = _hvb_split(hvb, evaluation_ratio, seed)
        development.extend(hvb_development)
        evaluation.extend(hvb_evaluation)
    if other:
        other_development, other_evaluation = _stratified_split(
            other, evaluation_ratio, seed
        )
        development.extend(other_development)
        evaluation.extend(other_evaluation)

    return SplitResult(
        development=tuple(sorted(development)),
        evaluation=tuple(sorted(evaluation)),
    )
