"""Create deterministic development and evaluation conversation manifests."""

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.frameworks.database.models import Agent, Conversation, Topic
from backend.frameworks.database.session import script_session
from backend.use_cases.conversation_splits import (
    HVB_DATASET,  # noqa: F401 - retained for callers of the CLI module
    ConversationRecord,
    SplitResult,
    create_splits,
)

DEFAULT_DEVELOPMENT_RATIO = 0.7
DEFAULT_SEED = 43
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "splits"


def _coverage(records: tuple[ConversationRecord, ...]) -> dict:
    datasets = {}
    for dataset in sorted({record.dataset for record in records}):
        dataset_records = [record for record in records if record.dataset == dataset]
        topic_counts = Counter(record.topic for record in dataset_records)
        datasets[dataset] = {
            "count": len(dataset_records),
            "topics": dict(sorted(topic_counts.items())),
        }
    return {"total": len(records), "datasets": datasets}


def build_manifests(
    split: SplitResult, *, development_ratio: float, seed: int
) -> dict[str, dict]:
    manifests = {}
    for partition, records in (
        ("development", split.development),
        ("evaluation", split.evaluation),
    ):
        manifests[partition] = {
            "manifest_version": 1,
            "partition": partition,
            "seed": seed,
            "development_ratio": development_ratio,
            "conversation_ids": sorted(record.conversation_id for record in records),
            "coverage": _coverage(records),
        }
    return manifests


def write_manifests(manifests: dict[str, dict], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for partition in sorted(manifests):
        serialized = json.dumps(manifests[partition], indent=2, sort_keys=True) + "\n"
        (output_dir / f"{partition}.json").write_text(serialized, encoding="utf-8")


def format_coverage(manifests: dict[str, dict]) -> str:
    lines = []
    for partition in ("development", "evaluation"):
        coverage = manifests[partition]["coverage"]
        lines.append(f"{partition}: {coverage['total']} conversations")
        for dataset, dataset_coverage in coverage["datasets"].items():
            lines.append(f"  {dataset}: {dataset_coverage['count']}")
            for topic, count in dataset_coverage["topics"].items():
                lines.append(f"    {topic}: {count}")
    return "\n".join(lines)


async def load_records(session: AsyncSession) -> list[ConversationRecord]:
    rows = await session.execute(
        select(
            Conversation.curated_id,
            Conversation.source_dataset,
            Topic.name,
            Agent.external_id,
        )
        .join(Agent)
        .outerjoin(Topic)
        .where(Conversation.curated_id.is_not(None))
        .order_by(Conversation.curated_id)
    )
    return [
        ConversationRecord(
            conversation_id=conversation_id,
            dataset=dataset,
            topic=topic or "",
            agent_id=agent_id,
        )
        for conversation_id, dataset, topic, agent_id in rows
    ]


async def run(development_ratio: float, seed: int, output_dir: Path) -> None:
    async with script_session() as session:
        records = await load_records(session)
    split = create_splits(records, development_ratio=development_ratio, seed=seed)
    manifests = build_manifests(split, development_ratio=development_ratio, seed=seed)
    write_manifests(manifests, output_dir)
    print(format_coverage(manifests))
    print(f"Wrote manifests to {output_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--development-ratio", type=float, default=DEFAULT_DEVELOPMENT_RATIO
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    try:
        asyncio.run(run(args.development_ratio, args.seed, args.output_dir))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
