"""Archived scorecards for local and hosted demos.

With demo profile access and MEMORIA_SIMULATION_FILE configured, the API serves
frozen scores for the archive's 25 conversations. Each card is matched by source
ID and Agent name against conversations the viewer can already read.
"""

from collections import Counter
from dataclasses import replace
from pathlib import Path

from pydantic import TypeAdapter

from backend.interface_adapters.ports import Providers
from backend.schemas import CallReview, Conversation, DemoProfile
from backend.schemas.reviews import FindingReviewDetail, TeamConversation


class DemoScorecards:
    """Overlay archived assessments only on conversations authorized by the API."""

    def __init__(self, source: Path, narration_directory: Path | None = None):
        cards = TypeAdapter(list[CallReview]).validate_json(source.read_bytes())
        self.by_source = {card.source_id: card for card in cards if card.source_id}
        if (
            len(cards) != 25
            or len(self.by_source) != 25
            or any(
                card.status != "ready"
                or not card.assessment_version
                or card.assessment_version.scoring_method
                != "calibrated-simulation-midpoint-v1"
                or not card.transcript
                or not card.overall_scoring
                or card.overall_scoring.score is None
                or card.findings
                or card.references
                or card.agent_context
                or card.review_request
                or card.decision
                for card in cards
            )
        ):
            raise ValueError("Expected 25 distinct archived simulation scorecards")
        self.counts = Counter(card.agent_name for card in cards)
        self.narration_directory = narration_directory or source.parent / "narration"

    def profiles(self, profiles: list[DemoProfile]) -> list[DemoProfile]:
        return [
            profile
            if profile.role == "manager"
            else profile.model_copy(
                update={"conversation_count": self.counts[profile.display_name]}
            )
            for profile in profiles
            if profile.role == "manager" or self.counts[profile.display_name]
        ]

    def match(self, record: Conversation | CallReview) -> CallReview | None:
        card = self.by_source.get(record.source_id or "")
        return card if card and card.agent_name == record.agent_name else None

    def cards_for_agent(self, agent_name: str) -> dict[str, CallReview]:
        return {
            source_id: card
            for source_id, card in self.by_source.items()
            if card.agent_name == agent_name
        }

    def conversations[Row: Conversation](self, rows: list[Row]) -> list[Row]:
        visible = []
        for row in rows:
            card = self.match(row)
            if card and card.overall_scoring:
                update = {
                    "topic": card.topic,
                    "date": row.date or card.date,
                    "simulation_score": card.overall_scoring.score,
                    "overall_scoring": card.overall_scoring,
                    "automated_result": "cannot-assess",
                    "review_status": None,
                }
                if isinstance(row, TeamConversation):
                    update["date"] = card.date
                    update["flag"] = None
                visible.append(row.model_copy(update=update))
        return visible

    def call(self, record: CallReview | None) -> CallReview | None:
        card = self.match(record) if record is not None else None
        if card is None:
            return None
        return card.model_copy(
            update={
                "id": record.id,
                "agent_id": record.agent_id,
                "assessment_source": "simulation",
            }
        )


class ArchivedReads:
    """Puts the archive in front of the conversation, call and review reads.

    bind() returns the app's providers with those reads swapped out. Archived
    calls can't be decided on, and everything else goes to the real providers.
    """

    def __init__(self, providers: Providers, archive: DemoScorecards):
        self.providers = providers
        self.archive = archive

    def bind(self) -> Providers:
        return replace(
            self.providers,
            calls=self,
            conversations=self,
            demo_profiles=self if self.providers.demo_profiles else None,
            reviews=self if self.providers.reviews else None,
        )

    async def list_for_agent(self, organization_id, agent_id):
        rows = await self.providers.conversations.list_for_agent(
            organization_id, agent_id
        )
        return self.archive.conversations(rows)

    async def get_for_agent(self, organization_id, agent_id, conversation_id):
        call = await self.providers.calls.get_for_agent(
            organization_id, agent_id, conversation_id
        )
        return self.archive.call(call)

    async def list_profiles(self):
        assert self.providers.demo_profiles is not None
        return self.archive.profiles(await self.providers.demo_profiles.list_profiles())

    async def list_for_manager(
        self, organization_id, manager_id, status="all", query=""
    ):
        assert self.providers.reviews is not None
        # Archived rows carry neither saved review status nor saved assessment scores.
        rows = await self.providers.reviews.list_for_manager(
            organization_id, manager_id
        )
        return self.archive.conversations(rows)

    async def get_for_manager(self, organization_id, manager_id, conversation_id):
        assert self.providers.reviews is not None
        detail = await self.providers.reviews.get_for_manager(
            organization_id, manager_id, conversation_id
        )
        call = self.archive.call(detail.call) if detail else None
        return FindingReviewDetail(call=call, can_decide=False) if call else None

    def decision_repository(
        self, organization_id, manager_id, conversation_id, finding_id
    ):
        assert self.providers.reviews is not None
        return self.providers.reviews.decision_repository(
            organization_id, manager_id, conversation_id, finding_id
        )
