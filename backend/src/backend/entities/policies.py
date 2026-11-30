"""Verify the exact policy answer and independent source for a draft."""

import re

from backend.entities import knowledge_import
from backend.entities.guidelines import GUIDELINE_URL, GUIDELINES, PROMO_AGE

PROMO_PREFIX = knowledge_import.PROMO_PREFIX
SOURCE_PREFIX = knowledge_import.SOURCE_PREFIX
AUTHORED_POLICY_PREFIX = "layer1-memoria-"
# Duration from the independent typical-promo guideline.
VERIFIED_PROMO_KEY = PROMO_PREFIX + "7"
TYPICAL_PROMO_DURATION = re.compile(
    r"standard promo codes (?:typically|usually|normally) "
    r"(?:last|expire after|are valid for) ([1-9][0-9]{0,2}) days\.?",
    re.IGNORECASE,
)
FAQ_KEY = SOURCE_PREFIX + "product-faq-search"
FAQ_ANSWER = "Open Search FAQ for a product question covered by the FAQ."
FAQ_QUOTE = "When you realize that the customer is asking something that can be found in the FAQ, click the [Search FAQ] button"
FAQ_URL = GUIDELINE_URL + "#L509-L548"
EXTENSION_KEY = SOURCE_PREFIX + "subscription-extension-refusal"
GOLD_EXTENSION_KEY = SOURCE_PREFIX + "subscription-gold-extension"
EXTENSION_ANSWER = (
    "For a subscription extension request, pull up the account, start the identity lookup "
    "and establish the membership tier. Bronze and Guest members do not qualify for a "
    "standard extension. Explain the refusal and ask whether the customer needs anything else."
)
EXTENSION_QUOTES = (
    "Get Full Name or Account ID for [Pull up Account]",
    "Start by looking up the order using the [Verify Identity] fields.",
    "Bronze and Guest members cannot get an extension > For these, apologize that you cannot do anything for them.",
    "Wrap up as usual.",
)
GOLD_EXTENSION_ANSWER = (
    "Gold members are eligible for a subscription extension. Pull up the account, start the "
    "identity lookup and record the membership tier before updating the eligible account. "
    "This guideline does not specify the length of the extension."
)
GOLD_EXTENSION_QUOTES = (
    *EXTENSION_QUOTES[:2],
    "Gold members can always get an extension",
    "Enter 'extend subscription' into [Update Account]",
)
EXTENSION_URL = GUIDELINE_URL + "#L487-L495"

_VERIFICATION_SOURCES = {
    **{
        key: (guideline.answer, guideline.quote, GUIDELINE_URL)
        for key, guideline in GUIDELINES.items()
    },
    VERIFIED_PROMO_KEY: (
        GUIDELINES[PROMO_AGE].answer,
        GUIDELINES[PROMO_AGE].quote,
        GUIDELINE_URL,
    ),
    FAQ_KEY: (FAQ_ANSWER, FAQ_QUOTE, FAQ_URL),
    EXTENSION_KEY: (EXTENSION_ANSWER, EXTENSION_QUOTES, EXTENSION_URL),
    GOLD_EXTENSION_KEY: (GOLD_EXTENSION_ANSWER, GOLD_EXTENSION_QUOTES, EXTENSION_URL),
}


def verification_source(key: str | None, answer: str):
    """Return the authoritative source for this exact draft, if one is known."""
    source = _VERIFICATION_SOURCES.get(key or "")
    if source is None or source[0] == answer:
        return source
    if key == VERIFIED_PROMO_KEY:
        duration = TYPICAL_PROMO_DURATION.fullmatch(answer.strip())
        if duration and key == PROMO_PREFIX + duration[1]:
            return source
    return None


def matches_verification(key, answer, quote, url):
    source = verification_source(key, answer)
    if source is None:
        return False
    _, expected_quote, expected_url = source
    actual_quote = quote.strip()
    if isinstance(expected_quote, tuple):
        return (
            url == expected_url and tuple(actual_quote.splitlines()) == expected_quote
        )
    return url == expected_url and actual_quote == expected_quote


def usable_reference(key, answer, reference=None, *, allow_legacy=False):
    """Resolve the source matching this answer and citation."""
    if reference is not None:
        if matches_verification(
            key, answer, reference.get("quote") or "", reference.get("url")
        ):
            return reference
        # Older independently recorded references stored a title and URL only.
        if (
            allow_legacy
            and key not in _VERIFICATION_SOURCES
            and "quote" not in reference
        ):
            return reference
        return None
    source = verification_source(key, answer)
    if source is None:
        return None
    _, quote, url = source
    return {
        "title": "ABCD publisher guideline",
        "url": url,
        "quote": "\n".join(quote) if isinstance(quote, tuple) else quote,
    }


def pinned_draft_reference(
    key: str | None,
    answer: str,
    edited_question: str | None,
    reference: dict[str, str] | None = None,
    *,
    allow_legacy: bool = False,
) -> dict[str, str] | None:
    if edited_question is not None:
        return None
    return usable_reference(key, answer, reference, allow_legacy=allow_legacy)
