"""Tie fulfilment workflow checks to the request and the Agent's actual response."""

import re

from ml.wording import quotation_context

from backend.entities.assessments import reject_report
from backend.entities.checks import CheckOutcome
from backend.interface_adapters.abcd.call_checks import ACKNOWLEDGE, closure, event
from backend.interface_adapters.abcd.fulfilment import (
    OUTCOME,
    REQUESTS,
    VALUE,
    direct_text,
    matches_request,
    recorded_outcomes,
)
from backend.interface_adapters.abcd.refund_amount import (
    REFUND_AMOUNT_CHECK,
    subscription_refund_claims,
)

# What a real answer to each kind of request sounds like. A question back to
# the customer doesn't count as a response.
RESPONSES = {
    "shipping": (
        r"\b(?:shipping|delivery) (?:fee|cost|date)\b.{0,30}\b(?:waiv\w*|refund\w*|chang\w*)\b"
        r"|\b(?:waiv\w*|refund\w*|credit\w*)\b.{0,40}\b(?:fee|cost|shipping)\b"
        r"|\b(?:cannot|can't|unable to|too late to) (?:change|upgrade|delay|alter)\b"
        r"|\b(?:your|the) (?:order|item|package) (?:has (?:already )?shipped|is (?:currently )?(?:in transit|out for delivery|delivered))\b"
    ),
    "return": (
        r"\b(?:you (?:can|may) return|eligible (?:to|for) return|cannot process a return|"
        r"can't process (?:your|the|a) return|return (?:is processing|has been (?:started|initiated|set up))"
        r"|(?:would you like|how (?:do|would) you want).{0,30}\breturn\b.{0,35}\b(?:mail|store)|"
        r"(?:you|gold members) (?:get|have) unlimited returns)\b"
    ),
    "refund": (
        r"\b(?:refund|credit)\b.{0,50}\b(?:in progress|not started|complete\w*|"
        r"processed|issued|sent|up to|will take)\b"
        r"|\b(?:takes? (?:between |up to )?\d+.{0,35}\bdays?|"
        r"(?:issue|process) (?:your|the|a) refund|refunded you|"
        r"how would you like to (?:receive|get) your refund|wait until)\b"
    ),
}


def fulfilment_request(events, category):
    """The first turn asking for this kind of request, ignoring quoted text."""
    for index, turn in enumerate(events):
        if matches_request(turn, category) and not quotation_context(events, index):
            return turn
    return None


def fulfilment_workflow(events):
    """Basic checks for a shipping, return or refund call.

    Returns (category, checks, limitation), or None unless exactly one kind of
    request got a matching Agent response.
    """
    matches = []
    for category in REQUESTS:
        if (request := fulfilment_request(events, category)) is None:
            continue
        pattern = re.compile(RESPONSES[category], re.IGNORECASE)
        response = next(
            (
                turn
                for i, turn in enumerate(events)
                if turn["speaker"] == "agent"
                and turn["turn_id"] > request["turn_id"]
                and pattern.search(words := direct_text(turn))
                and "?" not in words
                and not quotation_context(events, i)
            ),
            None,
        )
        if response is not None:
            matches.append((category, request, response))
    if len(matches) != 1:
        return None
    category, request, response = matches[0]
    checks = {
        "completeness.direct_response": (
            "supported",
            f"The Agent directly addressed the {category} request.",
            [request, response],
        ),
        "communication-style.clarity": (
            "supported",
            "The Agent used concrete wording about the decision or next step.",
            [response],
        ),
    }
    if acknowledgement := event(
        events,
        "agent",
        ACKNOWLEDGE,
        after=request["turn_id"],
        before=response["turn_id"] + 1,
    ):
        checks["communication-style.acknowledgement"] = (
            "supported",
            "The Agent acknowledged the issue in the exchange.",
            [request, acknowledgement],
        )
    # "Nothing else" only closes the call if the customer didn't raise another
    # request or question before saying it.
    if (closing := closure(events, response)) and not any(
        e["speaker"] == "customer"
        and request["turn_id"] < e["turn_id"] < closing[0]["turn_id"]
        and (
            any(matches_request(e, family) for family in REQUESTS)
            or re.search(
                r"\?|\b(?:also|instead|what|where|how|why|when|want|need|can|could|would)\b",
                e["text"],
                re.IGNORECASE,
            )
        )
        for e in events
    ):
        checks["completeness.followups"] = (
            "not-applicable",
            "The customer confirmed that no further help was needed.",
            [request, response, *closing],
        )
    return (
        category,
        checks,
        "The operational record covers only the action and fields it explicitly records.",
    )


def validate_recorded_evidence(
    category: str,
    rule_id: str,
    outcome: str,
    profile_id: str | None,
    events: dict[int, dict],
    cited_turns: list[dict],
) -> bool:
    """Recognize ABCD action records that prove a scored claim without a reference."""
    if rule_id == REFUND_AMOUNT_CHECK:
        claims = (
            subscription_refund_claims(list(events.values()))
            if category == "answer-support"
            and profile_id is not None
            and outcome == CheckOutcome.SUPPORTED
            else None
        )
        if claims is not None:
            _, quote, record = claims
            cited_ids = {turn["turn_id"] for turn in cited_turns}
            if (
                record is not None
                and {quote["turn_id"], record["turn_id"]} <= cited_ids
            ):
                return True
        reject_report(
            "invalid-assessment",
            "The quoted refund amount needs its matching recorded action",
        )
    if (
        category != "answer-support"
        or profile_id is None
        or rule_id not in {OUTCOME, VALUE}
    ):
        return False
    cited_ids = {turn["turn_id"] for turn in cited_turns}
    available = list(events.values())
    for request in cited_turns:
        proof = recorded_outcomes(available, profile_id, request).get(rule_id)
        if (
            proof
            and proof.outcome == outcome
            and {turn["turn_id"] for turn in proof.turns} <= cited_ids
        ):
            return True
    return False
