import pytest

from backend.entities.knowledge import KnowledgeDecisionRejected
from backend.entities.knowledge_updates import may_replace, require_reviewable


def test_an_import_only_replaces_an_approved_answer_when_calls_changed():
    assert may_replace(approved_elsewhere=False, calls_changed=False)
    assert may_replace(approved_elsewhere=True, calls_changed=True)
    assert not may_replace(approved_elsewhere=True, calls_changed=False)


@pytest.mark.parametrize(
    ("open_update", "approved", "version"),
    [(False, True, "v1"), (True, False, "v1"), (True, True, "v2")],
)
def test_only_an_open_update_on_the_current_answer_can_be_reviewed(
    open_update, approved, version
):
    with pytest.raises(KnowledgeDecisionRejected):
        require_reviewable(open_update, approved, version, "v1")
    require_reviewable(True, True, "v1", "v1")
