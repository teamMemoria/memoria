"""Validate stored ABCD evidence before scoring or draft generation."""


def validate_prepared(evidence):
    from ml.abcd import validate_evidence

    validate_evidence(evidence)
    if len(evidence["conversations"]) != 1:
        raise ValueError("Import one prepared conversation at a time")
    conversation = evidence["conversations"][0]
    if conversation["split"] != "train":
        raise ValueError("The prepared ABCD import accepts training evidence only")
    return conversation
