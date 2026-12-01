"""Answers that change over time in the Layer 2 pilot."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from backend.core.config import Settings
from backend.entities.policies import PROMO_PREFIX, VERIFIED_PROMO_KEY
from backend.frameworks.database.models import (
    Conversation,
    DraftStatus,
    EntryStatus,
    KnowledgeDraft,
    KnowledgeEntry,
    KnowledgeUpdate,
    UpdateStatus,
)
from tests.test_knowledge_import import (  # noqa: F401 (data is a fixture)
    APPROVER,
    add_promo_calls,
    data,
    pilot_client,
)

START = datetime(2026, 1, 5, tzinfo=UTC)
SETTINGS = Settings(app_env="test", knowledge_draft_threshold=10)
IMPORTS = "/api/manager/knowledge/imports"


async def add_dated_calls(session, data, values, first, hour=0):  # noqa: F811
    """Promo calls an hour apart, starting `hour` hours after START."""
    conversations = await add_promo_calls(session, data, values, first=first)
    for offset, conversation in enumerate(conversations):
        await session.execute(
            update(Conversation)
            .where(Conversation.original_id == str(conversation["id"]))
            .values(synthetic_started_at=START + timedelta(hours=hour + offset))
        )
    await session.commit()


async def run_import(session):
    async with pilot_client(session, SETTINGS) as client:
        response = await client.post(IMPORTS, headers=APPROVER)
        assert response.status_code == 200, response.text
    session.expunge_all()


async def stored_drafts(session):
    return {d.source_key: d for d in await session.scalars(select(KnowledgeDraft))}


async def test_the_pilot_puts_calls_in_the_order_they_happened(session, data):  # noqa: F811
    await add_dated_calls(session, data, [7] * 100 + [30] * 20, first=90000)
    await run_import(session)
    drafts = await stored_drafts(session)
    # Over all 120 calls, 7 days still wins. Since the change, 30 days does.
    assert PROMO_PREFIX + "30" in drafts
    assert VERIFIED_PROMO_KEY not in drafts


async def test_an_approved_answer_isnt_doubled_up_without_a_change(session, data):  # noqa: F811
    await add_promo_calls(session, data, [7] * 10)
    await run_import(session)
    # Undated calls can't show a change, so 30 days has to wait for a Manager
    # even though it now has over 70% of the calls.
    await add_promo_calls(session, data, [30] * 24, first=91000)
    await run_import(session)
    drafts = await stored_drafts(session)
    assert drafts[VERIFIED_PROMO_KEY].status is DraftStatus.APPROVED
    assert drafts[PROMO_PREFIX + "30"].status is DraftStatus.PENDING


async def test_a_changed_answer_replaces_the_old_one_and_is_flagged(session, data):  # noqa: F811
    await add_dated_calls(session, data, [7] * 30, first=90000)
    await run_import(session)
    assert (await stored_drafts(session))[VERIFIED_PROMO_KEY].status is (
        DraftStatus.APPROVED
    )

    await add_dated_calls(session, data, [30] * 20, first=91000, hour=30)
    await run_import(session)
    drafts = await stored_drafts(session)
    old, new = drafts[VERIFIED_PROMO_KEY], drafts[PROMO_PREFIX + "30"]
    assert new.status is DraftStatus.APPROVED
    assert old.status is DraftStatus.REJECTED

    # Agents only see the new answer now.
    entries = await session.scalars(
        select(KnowledgeEntry).where(KnowledgeEntry.answer_text.contains("promo"))
    )
    in_use = [e.answer_text for e in entries if e.status is EntryStatus.APPROVED]
    assert in_use == [new.answer_text]

    [flag] = await session.scalars(select(KnowledgeUpdate))
    assert (flag.draft_id, flag.replaced_draft_id) == (new.id, old.id)
    assert flag.status is UpdateStatus.OPEN
    assert flag.support == 20 and flag.calls_changed_at <= START + timedelta(hours=30)


async def test_importing_again_doesnt_flag_the_same_change_twice(session, data):  # noqa: F811
    await add_dated_calls(session, data, [7] * 30, first=90000)
    await run_import(session)
    await add_dated_calls(session, data, [30] * 20, first=91000, hour=30)
    await run_import(session)
    await run_import(session)
    assert len((await session.scalars(select(KnowledgeUpdate))).all()) == 1


async def test_an_answer_can_come_back_after_being_replaced(session, data):  # noqa: F811
    await add_dated_calls(session, data, [7] * 30, first=90000)
    await run_import(session)
    await add_dated_calls(session, data, [30] * 20, first=91000, hour=30)
    await run_import(session)
    await add_dated_calls(session, data, [7] * 30, first=92000, hour=50)
    await run_import(session)

    drafts = await stored_drafts(session)
    assert drafts[VERIFIED_PROMO_KEY].status is DraftStatus.APPROVED
    assert drafts[PROMO_PREFIX + "30"].status is DraftStatus.REJECTED
    replaced = [
        (flag.draft_id, flag.replaced_draft_id)
        for flag in await session.scalars(
            select(KnowledgeUpdate).order_by(KnowledgeUpdate.id)
        )
    ]
    old, new = drafts[VERIFIED_PROMO_KEY].id, drafts[PROMO_PREFIX + "30"].id
    assert replaced == [(new, old), (old, new)]


async def replace_7_with_30(session, data):  # noqa: F811
    await add_dated_calls(session, data, [7] * 30, first=90000)
    await run_import(session)
    await add_dated_calls(session, data, [30] * 20, first=91000, hour=30)
    await run_import(session)
    return await stored_drafts(session)


async def test_managers_see_what_an_answer_replaced(session, data):  # noqa: F811
    drafts = await replace_7_with_30(session, data)
    old, new = drafts[VERIFIED_PROMO_KEY], drafts[PROMO_PREFIX + "30"]
    async with pilot_client(session, SETTINGS) as client:
        detail = await client.get(
            f"/api/manager/knowledge/drafts/{new.id}", headers=APPROVER
        )
        listed = await client.get("/api/manager/knowledge/drafts", headers=APPROVER)
        replaced = await client.get(
            f"/api/manager/knowledge/drafts/{old.id}", headers=APPROVER
        )
    notice = detail.json()["entry"]["update"]
    assert notice["replacedDraftId"] == str(old.id)
    assert notice["replacedAnswer"] == old.answer_text
    assert notice["support"] == 20
    assert notice["callsChangedAt"].startswith("2026-01-")
    [row] = [row for row in listed.json() if row["id"] == str(new.id)]
    assert row["update"] == notice

    # The old answer shows why it was rejected.
    decision = replaced.json()["entry"]["decision"]
    assert decision["managerName"] == "System"
    assert decision["reason"].startswith("Replaced automatically: since Jan")
    assert replaced.json()["entry"]["update"] is None


async def review(client, draft, choice, version=None):
    path = f"/api/manager/knowledge/drafts/{draft.id}"
    if version is None:
        version = (await client.get(path, headers=APPROVER)).json()["entry"]["version"]
    return await client.post(
        f"{path}/update/{choice}", headers=APPROVER, json={"version": version}
    )


async def test_keeping_an_update_clears_the_flag(session, data):  # noqa: F811
    drafts = await replace_7_with_30(session, data)
    new = drafts[PROMO_PREFIX + "30"]
    async with pilot_client(session, SETTINGS) as client:
        kept = await review(client, new, "keep")
        again = await review(client, new, "keep")
    assert kept.status_code == 200, kept.text
    assert kept.json()["status"] == "approved"
    assert kept.json()["update"] is None
    assert again.status_code == 409

    [flag] = await session.scalars(select(KnowledgeUpdate))
    await session.refresh(flag)
    assert flag.status is UpdateStatus.KEPT
    assert flag.reviewer_membership_id is not None


async def test_reverting_brings_the_old_answer_back_for_good(session, data):  # noqa: F811
    drafts = await replace_7_with_30(session, data)
    old, new = drafts[VERIFIED_PROMO_KEY], drafts[PROMO_PREFIX + "30"]
    async with pilot_client(session, SETTINGS) as client:
        reverted = await review(client, new, "revert")
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["status"] == "rejected"
    assert reverted.json()["decision"]["reason"] == "Reverted the automatic update."

    # Another import doesn't undo the Manager's choice.
    await run_import(session)
    drafts = await stored_drafts(session)
    assert drafts[VERIFIED_PROMO_KEY].status is DraftStatus.APPROVED
    assert drafts[PROMO_PREFIX + "30"].status is DraftStatus.REJECTED
    entries = await session.scalars(
        select(KnowledgeEntry).where(KnowledgeEntry.status == EntryStatus.APPROVED)
    )
    promo = [e.answer_text for e in entries if "promo" in e.answer_text]
    assert promo == [old.answer_text]
    [flag] = await session.scalars(select(KnowledgeUpdate))
    assert flag.status is UpdateStatus.REVERTED


async def test_an_update_cant_be_reviewed_from_a_stale_page(session, data):  # noqa: F811
    drafts = await replace_7_with_30(session, data)
    async with pilot_client(session, SETTINGS) as client:
        stale = await review(client, drafts[PROMO_PREFIX + "30"], "revert", "sha256:x")
        none = await review(client, drafts[VERIFIED_PROMO_KEY], "keep")
    assert stale.status_code == 409
    # The old answer has no update of its own to review.
    assert none.status_code == 409
