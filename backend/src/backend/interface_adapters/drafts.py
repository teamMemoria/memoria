"""Turn observed ABCD answers into consensus drafts with transcript citations."""

from collections import defaultdict
from itertools import combinations

from ml.versions import digest

from backend.data.masking import mask_text
from backend.data.value_claims import statement_claims, subject
from backend.entities.answer_changes import DEFAULT_CHANGES, ChangeSettings
from backend.entities.inferred_knowledge import AgreementSettings, Claim, learn
from backend.entities.knowledge_import import CONSENSUS_PREFIX, PROMO_PREFIX
from backend.interface_adapters.abcd.draft_matches import promo_exchange

PROMO_TOPIC = "Standard promo code expiry"
UNCLASSIFIED = "Support"


def _passage(conversation, turn):
    return {
        "source_key": f"ABCD:{conversation['id']}",
        "source_version": conversation["transcript_version"],
        "turn_id": f"ABCD:{conversation['id']}#t{turn['turn_id']}",
        "speaker": turn["speaker"],
        "span": [0, len(turn["text"])],
        "quote": turn["text"],
    }


def _exchanges(conversations, questions):
    assigned = {}
    by_id = {str(c["id"]): c for c in conversations}
    for spec in questions:
        for occurrence in spec["occurrences"]:
            cid = str(occurrence["abcd_id"])
            call = by_id.get(cid)
            if not call or occurrence["source_version"] != call["transcript_version"]:
                continue
            events = {t["turn_id"]: t for t in call["events"]}
            cited = [
                events[n]
                for n, speaker, quote in occurrence["observations"]
                if n in events
                and (speaker, quote) == (events[n]["speaker"], events[n]["text"])
            ]
            question = next((t for t in cited if t["speaker"] == "customer"), None)
            if question:
                for answer in cited:
                    if (
                        answer["speaker"] == "agent"
                        and answer["turn_id"] > question["turn_id"]
                    ):
                        assigned[cid, answer["turn_id"]] = (spec["category"], question)
    for cid, call in sorted(by_id.items()):
        if promo := promo_exchange(call["events"]):
            question, answer, days = promo
            yield (
                Claim(
                    cid,
                    (PROMO_TOPIC, (), "days"),
                    str(days),
                    subject(PROMO_TOPIC),
                    f"Standard promo codes typically last {days} days.",
                    call.get("started_at"),
                ),
                call,
                question,
                answer,
            )
            continue
        question = None
        for answer in call["events"]:
            if answer["speaker"] == "customer":
                question = answer
            if answer["speaker"] != "agent" or question is None:
                continue
            category, prompt = assigned.get(
                (cid, answer["turn_id"]), (UNCLASSIFIED, question)
            )
            for claim in statement_claims(cid, category, answer["text"]):
                # Keep the question context with statements such as "seven days."
                yield (
                    Claim(
                        cid,
                        claim.scope,
                        claim.value,
                        claim.subject | subject(prompt["text"]),
                        claim.quote,
                        call.get("started_at"),
                    ),
                    call,
                    prompt,
                    answer,
                )


def draft_candidates(
    organization,
    conversations,
    settings: AgreementSettings,
    questions=(),
    changes: ChangeSettings = DEFAULT_CHANGES,
):
    """Draft the answers calls agree on, from the calls since each answer changed.

    A conversation's optional ``started_at`` puts the calls in order. A draft
    gets ``changed_at`` when its answer only won after an earlier one dropped
    out.
    """
    evidence = defaultdict(list)
    for claim, call, question, answer in _exchanges(conversations, questions):
        evidence[claim.scope, claim.value, claim.subject].append(
            (claim, call, question, answer)
        )
    drafts, conflicts = [], []
    claims = [row[0] for rows in evidence.values() for row in rows]
    for topic in learn(claims, settings):
        # Calls from before the answer last changed don't count any more.
        topic, changed_at = topic.since_change(changes)
        state = topic.decide(settings)
        if state == "undecided":
            continue
        category, levels, unit = topic.scope
        promo = category == PROMO_TOPIC
        candidates = []
        votes = topic.votes()
        # Once most calls agree, only their answer becomes a draft. On a real
        # split the other answers do too, so a Manager can pick between them.
        if state == "candidate":
            votes = votes[:1]
        variants = defaultdict(list)
        for value, words in topic.members:
            for claim, call, question, answer in evidence[topic.scope, value, words]:
                # Calls with contradictory values do not support either draft.
                if topic.values_by_call.get(claim.call_id) == {value}:
                    variants[value].append((call, question, answer, claim.quote))
        topic_name = category
        if category == UNCLASSIFIED:
            topic_name = min(
                mask_text(prompt["text"], {})
                for rows in variants.values()
                for _, prompt, _, _ in rows
            )
        for value, support in votes:
            if not promo and state == "conflict" and support < settings.conflict_calls:
                continue
            snippets = variants[value]
            question = min(
                mask_text(prompt["text"], {}) for _, prompt, _, _ in snippets
            )
            group_key = digest([category, levels, unit, sorted(topic.words), value])
            key = PROMO_PREFIX + value if promo else CONSENSUS_PREFIX + group_key[7:]
            draft = {
                "draft_id": key,
                "kind": "knowledge_draft",
                "status": "draft",
                "trusted": False,
                "audit_eligible": False,
                "company_id": organization,
                "topic": topic_name,
                "question": "How long are standard promo codes valid?"
                if promo
                else question,
                "answer": min(row[3] for row in snippets),
            }
            for role, index in [("question", 1), ("answer", 2)]:
                passages = {
                    (row[0]["id"], row[index]["turn_id"]): _passage(row[0], row[index])
                    for row in snippets
                }
                draft[role + "_passages"] = [passages[k] for k in sorted(passages)]
            # Preserve the demo's existing automatic publication scope.
            if promo and state == "candidate":
                draft["agreement"] = (support, len(topic.values_by_call))
            if state == "candidate" and changed_at is not None:
                draft["changed_at"] = changed_at.isoformat()
            candidates.append(draft)
        drafts.extend(candidates)
        for left, right in combinations(candidates, 2):
            a, b = sorted((left["draft_id"], right["draft_id"]))
            conflicts.append(
                {
                    "conflict_id": CONSENSUS_PREFIX + digest([a, b])[7:],
                    "kind": "value",
                    "status": "possible_conflict",
                    "explanation": "Calls give different answers to this question.",
                    "a": {"type": "draft", "draft_id": a},
                    "b": {"type": "draft", "draft_id": b},
                }
            )
    return {
        "schema": "knowledge-pipeline/1",
        "status": "ok",
        "company_id": organization,
        "release_checks": {"release_allowed": True},
        "drafts": drafts,
        "conflicts": {"possible_conflicts": conflicts},
    }
