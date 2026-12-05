"""Fixed identities for tests of the API’s role and ownership checks."""

from backend.entities.identity import CurrentUser, Permission

AGENT_PERMISSIONS = frozenset(
    {Permission.CONVERSATIONS_READ_OWN, Permission.KNOWLEDGE_READ}
)
MANAGER_PERMISSIONS = frozenset({Permission.FEEDBACK_REVIEW, Permission.KNOWLEDGE_READ})
KNOWLEDGE_APPROVER_PERMISSIONS = frozenset(
    {Permission.KNOWLEDGE_APPROVE, Permission.KNOWLEDGE_READ}
)


DEV_IDENTITIES = {
    identity.user_id: identity
    for identity in [
        CurrentUser("agent-alex-morgan", "org-northwind", AGENT_PERMISSIONS),
        CurrentUser("agent-sam-rivera", "org-northwind", AGENT_PERMISSIONS),
        CurrentUser("manager-maya-chen", "org-northwind", MANAGER_PERMISSIONS),
        CurrentUser(
            "approver-devon-park", "org-northwind", KNOWLEDGE_APPROVER_PERMISSIONS
        ),
        CurrentUser("agent-riley-chen", "org-harbor", AGENT_PERMISSIONS),
    ]
}
