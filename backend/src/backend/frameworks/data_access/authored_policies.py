"""Read the versioned first-party policy catalogue used for Manager publication."""

import json
from hashlib import sha256
from importlib.resources import files

from backend.entities.policies import AUTHORED_POLICY_PREFIX


def load_authored_catalogue() -> dict | None:
    resource = files("ml").joinpath("layer1", "policies.json")
    catalogue = json.loads(resource.read_text(encoding="utf-8"))
    if (
        catalogue["origin"] != "Memoria-authored"
        or catalogue["historical_abcd_scoring"] is not False
    ):
        return None
    return catalogue


def authored_answer(policy: dict) -> str:
    return f"Memoria-authored policy proposal for future calls. {policy['answer']}"


class AuthoredPolicies:
    def __init__(self, catalogue: dict | None):
        self._catalogue = catalogue

    @classmethod
    def from_package(cls) -> "AuthoredPolicies":
        return cls(load_authored_catalogue())

    def version_for(self, draft) -> str | None:
        key = draft.source_key or ""
        catalogue = self._catalogue
        if (
            catalogue is None
            or not key.startswith(AUTHORED_POLICY_PREFIX)
            or draft.edited_question is not None
        ):
            return None
        for policy in catalogue["policies"]:
            if (
                policy["id"] == key
                and policy["question"] == draft.question
                and draft.answer_text == authored_answer(policy)
            ):
                source = [catalogue["version"], catalogue["applies_to"], policy]
                digest = sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
                return f"sha256:{digest}"
        return None
