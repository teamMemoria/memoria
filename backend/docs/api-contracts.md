# API contracts

The Agent and Manager workspaces use these JSON contracts. Run the [local API](../README.md#run-the-api-locally)
and open [/docs](http://localhost:8000/docs) for the generated OpenAPI reference.

| Backend schema (`backend.schemas`) | Frontend type |
|---|---|
| `Viewer` | `Viewer` in `frontend/src/types/viewer.ts` |
| `Conversation` | `Conversation` in `frontend/src/features/conversations/conversations.ts` |
| `CallReview` | `CallReview` in `frontend/src/types/callReview.ts` |
| `KnowledgeEntry` | `KnowledgeEntry` in `frontend/src/types/knowledge.ts` |

JSON uses camelCase (`agentId`, `evidenceTurnNumbers`); Python uses snake_case. Unknown fields are rejected.

## Result values

Automated audit results are `meets-criteria`, `needs-review` and `cannot-assess`.
The conversation list also accepts `processing` and `unavailable`. Human review
status (`feedback-ready`, `review-requested`, `review-complete`) is a separate field.
It is `null` for calls marked `processing` or `unavailable`.

## Validation rules

`CallReview` rejects a record when:

- a criterion, finding or procedure step cites a turn number that is not in the transcript
  (including any citation when the transcript is missing)
- a criterion cites a finding or reference that is not included in the response
- a `needs-review` criterion cites no evidence. Missing evidence must be `cannot-assess`, never an agent failure
- a ready call does not have exactly one result for each of the four criteria
- a processing call already has criteria, findings or a decision
- transcript turn numbers are duplicated or out of order. Gaps are allowed and kept as-is

## Identity and permissions

Workspace routes resolve the user through `get_current_user`. In development
and test mode, `X-Dev-User` identifies the user to the configured identity
provider. Runtime resolves that ID against database membership. Tests can
inject providers with synthetic identities.

`MEMORIA_APP_ENV` defaults to `production`. Workspace requests receive `401`
unless `MEMORIA_PUBLIC_DEMO=true` enables profile selection. The public demo
accepts only seeded IDs in `demo_profiles.toml`. Visitors can choose any listed
profile. See [deployment](../../docs/deployment.md) for the hosted settings.

The server gets permissions and organization membership from the identity
provider. `X-Organization` selects a slug from the user's existing memberships.
A user with multiple memberships must select one to use the workspace.

| Membership | Permissions |
|---|---|
| Agent | `conversations:read-own`, `knowledge:read` |
| Manager | `feedback:review`, `knowledge:approve`, `knowledge:read` |

Feedback review and knowledge approval are separate permissions. An Agent's
`OrganizationMembership.agent_id` controls which calls they can read in the
selected organization. A Manager's review queue is scoped to that organization.

| Public route | Response |
|---|---|
| `GET /health` | `200` `{"status":"ok"}` |
| `GET /ready` | `200` `{"status":"ready"}` when the database responds, otherwise `503` |
| `GET /api/demo/profiles` | [Demo profiles](#demo-entry-screen) when profile selection is enabled, otherwise `404` |

## Viewer and Agent routes

| Method and path | Response | Frontend interface |
|---|---|---|
| `GET /api/viewer` | `Viewer` | `ViewerApi.getViewer` |
| `GET /api/agent/conversations` | `Conversation[]` (newest first) | `ConversationsApi.listForAgent` |
| `GET /api/agent/conversations/{conversationId}` | `CallReview` | `CallApi.getCallForAgent` |
| `GET /api/agent/knowledge` | `KnowledgeEntry[]` | `ApprovedKnowledgeApi.listForAgent` |
| `GET /api/agent/knowledge/{entryId}` | `KnowledgeEntry` | `ApprovedKnowledgeApi.getForAgent` |

### Errors

HTTP errors use `{"detail": "..."}`. FastAPI request validation errors use a list
of field errors in `detail`.

| Status | When |
|---|---|
| `401` | Missing or unknown identity, or profile selection is disabled |
| `403` | Identity lacks the permission for this route |
| `404` | Record does not exist **or** is not visible to the requester (same response, so existence is not leaked) |
| `503` | The provider raised `ProviderUnavailableError` |

An empty list is a `200` with `[]`, not an error.

### `GET /api/agent/conversations`

Requires `conversations:read-own`. Returns only the requester's conversations in their own
organization, newest first. `automatedResult` and `reviewStatus` are independent fields:
calls marked `processing` or `unavailable` have `reviewStatus: null`.
`date` holds the recorded call date when available. `syntheticDate` is an optional UTC
calendar date from the generated timeline. My Conversations shows `date` when present and
otherwise displays `syntheticDate`.

| Status | Body | When |
|---|---|---|
| `200` | `Conversation[]` | Success, including `[]` when the agent has no conversations |
| `401` | `{"detail": "Missing identity"}` | No identity |
| `403` | `{"detail": "Not permitted"}` | A Manager or Knowledge Approver without `conversations:read-own` |
| `503` | `{"detail": "Data source unavailable"}` | The conversation provider is down |

### `GET /api/agent/conversations/{conversationId}`

Requires `conversations:read-own`. Returns the `CallReview` for one of the requester's own calls.

- **Ready.** Four criteria, findings with suggestions, transcript turns and references.
- **Partial.** A saved partial assessment can expose the category results that completed.
- **Unavailable.** A conversation without a saved assessment can still return its transcript.
- **Processing.** The contract accepts `status: "processing"` with empty criteria and findings.
- **Missing transcript:** `transcript: null`; criteria are `cannot-assess` with no evidence.
- **Partial transcript.** `transcript.complete: false` indicates incomplete coverage.
  `unavailableReason` can explain a limitation when a reason is available.
- **Turn numbers** are the originals, gaps included, and every evidence number points at a turn in
  this call's transcript.
- **References** are the versions the call was assessed against. A reference that has since become
  stale is still returned, with its `status` and `version` unchanged, so the agent sees what they were
  measured against (fixture `C1047`). As with the knowledge routes, `availableToAgentIds` is
  trimmed to `[requesterId]`.
- **`decision`** is the Manager's decision, kept beside the automated `criteria`, never merged into them.

| Status | Body | When |
|---|---|---|
| `200` | `CallReview` | Success, in any of the states above |
| `401` | `{"detail": "Missing identity"}` | No identity |
| `403` | `{"detail": "Not permitted"}` | A Manager or Knowledge Approver without `conversations:read-own` |
| `404` | `{"detail": "Conversation not found"}` | Unknown call, call record unavailable, or another agent's or organization's call |
| `503` | `{"detail": "Data source unavailable"}` | The call provider is down |

### `GET /api/agent/knowledge` and `GET /api/agent/knowledge/{entryId}`

Requires `knowledge:read`. Returns approved entries assigned to the requester in their own
organization, with content, source, version, approval information and dates. Draft, rejected,
disputed and stale entries are never returned. The detail route applies exactly the same rule
as the list, so a direct request cannot open an entry the list hides.

Unknown dates (`approvedAt`, `effectiveAt`, `lastConfirmedAt`) and an unknown `approvedBy`,
`owner` or `source` stay `null`.

`availableToAgentIds` is trimmed to `[requesterId]`, so an agent never learns who else an entry is
assigned to. The frontend's `canReadKnowledge` check still passes.

| Status | Body | When |
|---|---|---|
| `200` | `KnowledgeEntry[]` / `KnowledgeEntry` | Success, including `[]` when nothing is assigned (for example a Manager) |
| `401` | `{"detail": "Missing identity"}` | No identity |
| `404` | `{"detail": "Knowledge entry not found"}` | Missing, not approved, assigned to someone else, or in another organization |
| `503` | `{"detail": "Data source unavailable"}` | The knowledge provider is down |

### Examples

`GET /api/agent/conversations`

```json
[
  {
    "id": "C1045",
    "topic": "Order status",
    "agentId": "agent-alex-morgan",
    "agentName": "Alex Morgan",
    "date": "2026-10-14",
    "automatedResult": "processing",
    "reviewStatus": null
  },
  {
    "id": "C1042",
    "topic": "Refund request",
    "agentId": "agent-alex-morgan",
    "agentName": "Alex Morgan",
    "date": "2026-10-08",
    "automatedResult": "needs-review",
    "reviewStatus": "feedback-ready"
  }
]
```

`GET /api/agent/conversations/C1042` (trimmed)

```json
{
  "id": "C1042",
  "agentId": "agent-alex-morgan",
  "status": "ready",
  "criteria": [
    {
      "id": "procedure",
      "title": "Procedure",
      "result": "needs-review",
      "explanation": "The refund was offered at turn 8. Purchase verification followed at turn 13. ...",
      "evidenceTurnNumbers": [8, 13],
      "findingId": "procedure-order",
      "referenceId": "RP-01"
    }
  ],
  "transcript": {
    "complete": true,
    "turns": [{ "number": 8, "speaker": "Agent", "text": "I can offer you a refund.", "time": "2:02" }],
    "unavailableReason": null
  },
  "references": [{ "id": "RP-01", "version": "v1", "status": "approved" }],
  "decision": null
}
```

`GET /api/agent/conversations/C1044`: transcript unavailable

```json
{
  "id": "C1044",
  "status": "ready",
  "criteria": [
    { "id": "procedure", "result": "cannot-assess", "evidenceTurnNumbers": [], "findingId": null, "referenceId": null }
  ],
  "transcript": null
}
```

See the [backend test fixtures](../tests/fixtures/data.py) for the full example records.

## Agent context and review requests

Both routes need `conversations:read-own` and apply the same ownership rule as the reads. A call
that is not the requester's gets `404`. They need the database: with fixtures they answer `503`.

| Method and path | Body | Response |
|---|---|---|
| `PUT /api/agent/conversations/{conversationId}/context` | `{"text": "..."}` | `200` `AgentContext` `{text, savedAt}` |
| `POST /api/agent/conversations/{conversationId}/review-requests` | `{"findingId": "...", "reason": "..."}` | `201` `ReviewRequest` `{findingId, reason, requestedAt, status}`, or `200` with the existing one |

- **Saving context never requests a review.** The note is stored in `agent_contexts`, one per call,
  and saving again replaces it. It can be saved while a call is still processing. Text is trimmed and
  must be 1–4000 characters; anything else is `422`.
- **One open review request per finding.** While a request is open, another submission
  returns the existing request with `200` and preserves its reason and context. A new request
  can be made after the previous one is resolved. Each request stores the Agent's context at
  submission time, and the automated finding is preserved.
- **Only findings shown in the call view can be flagged**, that is the `findings[].id` values of a
  ready call. Anything else is `404` `Finding not found`.
- A failed save is a `503`, never a success.

`CallReview` gains `agentContext` and `reviewRequest`, matching `frontend/src/types/callReview.ts`.
`reviewRequest` is the call's open request if there is one, otherwise its most recent completed one;
`status` is `complete` once a Manager has decided.

## Manager feedback review

Every route needs `feedback:review`. Managers see every conversation in their own organization:
there is no team model yet, so the organization is the review scope. Another organization's call is
`404`. The routes need the database; with fixtures they answer `503`. Shapes match `TeamReviewApi` in
`frontend/src/features/review-queue/teamQueue.ts`.

| Method and path | Response |
|---|---|
| `GET /api/manager/conversations?status=&q=` | `TeamConversation[]`: a `Conversation` plus `flag` (the review request and `findingTitle`) |
| `GET /api/manager/conversations/{conversationId}` | `FindingReviewDetail` `{call, canDecide}`: findings, evidence turns, `agentContext`, `reviewRequest`, `decision` |
| `POST /api/manager/conversations/{conversationId}/findings/{findingId}/decision` | `201` `ManagerDecision`, `200` if the identical decision is already stored, `409` if a different one is |

- **Filters.** `status` is `all` (the default), `feedback-ready`, `review-requested`, `review-complete`,
  `processing` or `unavailable`. `q` searches the call ID, topic, agent name, request reason
  and finding title, case-insensitively. Results are newest request first, then newest call.
- **Decision body.** `{"outcome": "confirmed" | "corrected" | "dismissed" | "cannot-assess", "reason", "feedback", "reviewedResult"?}`.
  `reason` and `feedback` are required and must not be blank (`422` otherwise).
  `reviewedResult` is what the finding's result should have been (`"meets-criteria"`, `"needs-review"` or
  `"cannot-assess"`). It is required when `outcome` is `corrected` and not allowed otherwise (`422`).
  Resubmitting with a different `reviewedResult` is a different decision (`409`).
- **Separate storage.** A decision is a `ManagerReview` on the agent's `FeedbackFlag`. It records the
  reviewer's membership (`reviewer_membership_id`, which gives their name), the corrected result
  (`reviewed_result`, for corrected decisions only) and the time. The automated finding is
  never changed. The agent sees the decision in `CallReview.decision`, and the request's `status` becomes
  `complete`.
- **The agent's context is the one they asked with.** When the call has a review request, the detail's
  `agentContext` is the note as it was when the review was requested, with `savedAt` set to the
  request time. Later edits by the agent don't change what the Manager reviews.
- **Only requested reviews can be decided.** A finding with no review request is `404`
  `Review request not found`.
- **Duplicates and conflicts are explicit.** A request is decided once. If two Managers submit at the
  same moment, the first decision stands and the second gets `200` or `409` by the rule above.
- A failed save is a `503`, never a success.

The queue is filtered in the API process after loading the organization's conversations. That is fine
at the current data size; paging and filtering in SQL is the next step when it is not.

## Agent progress over time

| Method and path | Who | Response |
|---|---|---|
| `GET /api/agent/progress?from=&to=&period=` | An agent (`conversations:read-own`), for themself | `AgentProgress` |
| `GET /api/manager/agents/{agentId}/progress?from=&to=&period=` | A Manager (`feedback:review`), for any agent in their organization | `AgentProgress` |

- **Query.** `from` and `to` are inclusive dates (`2026-10-05`). `period` is `day`, `week` (the default) or
  `month`. A missing or malformed date, `to` before `from`, an unknown period or a range covering more
  than 366 periods is a `422`.
- **Periods.** Calls are grouped by `synthetic_started_at` into UTC calendar periods: days, weeks starting on
  Monday, or months. Calls without that time are left out. The first and last periods can be partial: their
  `start` and `end` (both inclusive) are clipped to the range and they only count calls inside it.
- **Response.** `{agentId, agentName, period, from, to, points}`. There is one point for every period in the
  range, in order: `{start, end, callCount, hasResults, overall, criteria}`. `overall` and each of the four
  `criteria` (`{id, title, counts}`, in the usual criterion order) count findings by result:
  `{meetsCriteria, needsReview, cannotAssess}`. Topics are added together.
- **Empty periods are not poor results.** A period with no calls still appears, with `callCount: 0` and
  `hasResults: false`. `hasResults` is also false when the calls were not assessed yet or every finding
  was cannot-assess. Only `meetsCriteria` and `needsReview` are scored.
- **Scope.** The agent route takes no agent ID, so an agent can only see their own progress. Agents get
  `403` on the Manager route, and Managers on the agent route. `agentId` is the `agentId` the review queue
  shows; an unknown agent or another organization's agent is the same `404`. An agent membership with no
  linked agent record gets empty periods.
- Both routes need the database; with fixtures they answer `503`, as does a database failure.

Counts come from `get_agent_category_trends` in `backend/src/backend/frameworks/data_access/performance_trends.py`.

### My Progress

Both routes use the Agent's stored organization and membership.

| Method and path | Response |
|---|---|
| `GET /api/agent/progress/timeline?from=2026-11-04&to=2026-12-01` | Daily counts and per-category comparisons for all of the Agent's conversations |
| `GET /api/agent/progress/topics` | Topic options for clients using the legacy `topicId` timeline parameter |

The timeline requires both inclusive calendar dates and accepts up to 366 days. The daily
buckets use the calendar dates shown in My Conversations. The optional legacy `topicId`
filter uses the generated timeline and retains its topic-scoped finding counts.

The response includes `agentId`, `agentName`, `topic` (null for all conversations), `period: "day"`,
`dateBasis: "conversation"` for date-only requests, `metricBasis`, `window`, and `comparisons`.
The window contains `from`, `to`, `callCount`, and one point per
calendar day. Each point includes `start`, `end`, `callCount`, `hasResults`, `overall`, and
the four `criteria`. Each criterion returns `id`, `title`, `counts`, `assessed`, and `passRate`.
`passRate` is a fraction in [0, 1] and is null when there are no assessed findings. Dated calls
awaiting findings count toward call totals. The findings retain separate cannot-assess counts.

In archive mode, the date-only timeline uses the same authorized archived calls
as My Conversations. `metricBasis` is `"score"`. Each scored criterion includes `averageScore`
(mean of the available stored scores, as a fraction in [0, 1]) and `scoredCalls`. Comparisons
use `scoreChangePp` for score changes. Other workspaces use `metricBasis: "pass-rate"`.

Each comparison includes `id`, `title`, `first`, `last`, and `passRateChangePp`. Each endpoint
contains the actual assessed `date` and its criterion `result`. Endpoints are null when a
category has no assessed days. A single assessed day fills both endpoints and leaves the change
null. With two assessed days, change is the difference in percentage points between those endpoints.

Missing identity returns `401`, wrong role returns `403`, an inaccessible topic or missing
membership returns `404`, invalid or missing timeline parameters return `422`, and unavailable
storage returns `503`. A valid selection with zero calls returns `200` with empty daily totals.

### Team Progress

Both routes require `feedback:review` and use the Manager’s stored organization membership.

| Method and path | Response |
|---|---|
| `GET /api/manager/progress/agents` | Array of `{id, name}` options for Agents in the organization. In archive mode, the list is limited to Agents with archived scorecards. |
| `GET /api/manager/progress/timeline?from=2026-11-04&to=2026-12-01` | Daily results for the whole organization. Pass `agentId` from the Agent list to filter to one Agent. |

The timeline takes inclusive `from` and `to` calendar dates and accepts up to 366 days.
It returns `agentId` (null for the team), `dateBasis` (`"conversation"`), `period` (`"day"`),
`metricBasis`, `window`, and `comparisons`. The window and comparison fields use the
same shapes as My Progress. Team pass rates aggregate findings across the selected
calls. In archive mode, the timeline uses authorized archived calls and
returns `metricBasis: "score"`.

A missing identity returns `401`, insufficient permission returns `403`, an unknown
or out-of-scope Agent returns `404`, invalid timeline parameters return `422`, and
unavailable storage returns `503`. A valid range with no calls returns empty daily totals.

## Generated narration

| Method and path | Required permission |
|---|---|
| `GET /api/agent/conversations/{conversationId}/turns/{number}/narration` | `conversations:read-own` and ownership of the call |
| `GET /api/manager/conversations/{conversationId}/turns/{number}/narration` | `feedback:review` in the call's organization |

Send `voice` and `text_sha256` as query parameters. The digest is the lowercase
SHA-256 of the exact displayed turn text. The API checks the turn and speaker and
serves a prepared `audio/mpeg` clip with `Cache-Control: private, no-store` and
`X-Narration-Type: synthetic`. Unknown calls and missing or system-action turns
return `404`. A stale digest returns `409`, an invalid voice or digest returns
`422`, and a missing or invalid clip returns `503`.

## Knowledge drafts from the pipeline

`backend/src/backend/frameworks/data_access/knowledge_import.py` stores the knowledge pipeline's output
(`knowledge-pipeline/1`) for an authorized reviewer, and the routes below read it back. Every route
needs `knowledge:approve` and is scoped to the requester's organization. Reads need the database;
with fixtures they answer `503`.

| Method and path | Response |
|---|---|
| `POST /api/manager/knowledge/imports` | Runs the configured pipeline and returns `{created, updated, unchanged, skipped, conflictsStored, generation}` |
| `GET /api/manager/knowledge/drafts?status=&q=&possibleConflicts=` | `KnowledgeDraft[]`, newest first |
| `GET /api/manager/knowledge/drafts/counts` | `{total, draft, approved, rejected, withPossibleConflicts}` |
| `GET /api/manager/knowledge/drafts/{draftId}` | `KnowledgeReviewDetail` `{entry, canDecide, canEdit}` |

`KnowledgeDraft` matches `frontend/src/types/knowledge.ts`. It adds the pipeline evidence:
`question`, `distinctConversationCount`, `duplicateOfId`, `possibleConflicts`, `existingMatches`,
`mlVerification`, and the role, source key and source version of each passage.
An approved draft that replaced an older answer also has an `update` notice
until a Manager keeps or reverts it. The notice includes `replacedDraftId`,
`replacedTitle`, `replacedAnswer`, `callsChangedAt`, `support`, and `total`.

What an import guarantees, each covered by `tests/test_knowledge_import.py`:

- **Pipeline output cannot approve drafts.**
  - The output is refused whole (`422`) unless:
    - the status is `ok` or `completed_with_failures`;
    - `company_id` is the requester's organization;
    - `release_checks.release_allowed` is `true`;
    - every draft is an untrusted `draft`.
  - New drafts are stored `pending`.
  - The built-in ABCD demo pilot can automatically publish a pending promo-code
    fact at its consensus threshold, which defaults to at least 10 calls and
    70% agreement. It skips candidates with an open conflict, duplicate,
    disputed topic, or prior Manager edit or unapproval. The review records the
    agreement count and the Manager who started the import. It also records
    the source if the wording matches a configured guideline. External pipeline
    adapters create pending drafts.
  - At 70% agreement, the pilot drafts only the leading answer. When calls
    are split and meet the conflict threshold, it can draft competing answers
    and record conflicts between them.
  - The pilot counts calls since the last detected answer change. Agreement only
    counts calls that gave one answer. If a new answer reaches consensus after
    a detected change, the importer withdraws the older answer, rejects its
    draft as System, and records a `knowledge_updates` row for Manager review.
    Without a detected change, a different approved answer blocks automatic
    publication. See [automatic knowledge updates](../../docs/knowledge-updates.md).
  - The System rejects pending pilot drafts the calls stop suggesting and records
    a reason. Drafts edited by a Manager stay pending. Drafts rejected only by the
    System can return when the calls suggest them again.
- **Reviewed drafts are left alone.** A draft a reviewer has approved or rejected keeps its content
  when the pipeline sends it again.
- **Evidence is checked and kept.**
  - Each passage must quote a stored turn (same turn number and speaker) of a stored conversation.
    The conversation is found by `source_key`, which is `<source_dataset>:<original_id>`.
  - Each passage is stored with its role, span, source key and source version.
  - Drafts that fail these checks are skipped and listed in `skipped` with the reason.
- **Reprocessing is idempotent.**
  - Drafts are keyed by the pipeline's `draft_id` and conflicts by `conflict_id`.
  - Importing the same output again reports every draft as `unchanged` and adds no rows.
  - `distinctConversationCount` is counted from the stored conversations behind the draft's group,
    so it cannot be inflated by repeats. It also leaves out conversations that are not stored.
- **Possible conflicts are not disputes.**
  - They are stored in `knowledge_conflicts` with the pipeline's status (`possible_conflict` or
    `unresolved`).
  - They never change an approved entry's status. Only a reviewer marks an entry `disputed`.
- **Each import is the pipeline's complete current view.**
  - Group membership, duplicate links and matches to approved entries are reset for every pending
    pipeline draft, including drafts the new output no longer mentions, then set from the output.
  - The importer skips conflicts involving rejected drafts. It removes open
    conflicts the pipeline no longer reports, preserving resolved history and
    conflicts on disputed topics.
  - Drafts themselves are never deleted, so earlier evidence stays available to
    reviewers. Closing a draft the calls stopped suggesting only changes its status.
- **Validation and failures.**
  - A malformed draft (wrong types, over-long source keys or versions) is skipped and reported.
  - A wrongly typed section of the output refuses the whole import with `422`.
  - A pipeline that crashes is a `503` naming the error type.
- **One import at a time per organization.**
  - Imports take a transaction-level advisory lock, so concurrent runs cannot insert the same draft
    twice.
  - Each pending draft row is locked while it is updated, so a reviewer's decision cannot slip in
    between the "still pending" check and the write.

No pipeline is configured by default, so the import route answers `503` until one is passed to
`create_app(knowledge_import=KnowledgeImportService(sessions, adapter))` or enabled in the ABCD pilot.

## Persistent knowledge decisions

All writes need `knowledge:approve` and the current draft `version`. They
return the updated `KnowledgeDraft`.

| Method and path | Other request fields | What changes |
|---|---|---|
| `PUT /api/manager/knowledge/drafts/{draftId}/content` | `title`, `question`, `guidance` | Updates a pending draft and records the previous content. A content change clears the attached verification reference. |
| `PUT /api/manager/knowledge/drafts/{draftId}/verification` | `title`, `url`, `quote` | Attaches the exact quote from an eligible independent guideline to a pending draft. Check `canAttachVerification` first. |
| `POST /api/manager/knowledge/drafts/{draftId}/approve` | `verifiedReferenceUrl` or `authoredPolicyVersion` | Publishes a pending draft that passes the approval checks. |
| `POST /api/manager/knowledge/drafts/{draftId}/reject` | Nonblank `reason` | Rejects a pending draft and records the reason. |
| `POST /api/manager/knowledge/drafts/{draftId}/unapprove` | None | Withdraws an approved publication, retains its review history and returns the draft to pending. |
| `POST /api/manager/knowledge/drafts/{draftId}/update/keep` | None | Accepts the automatic update and clears its review notice. |
| `POST /api/manager/knowledge/drafts/{draftId}/update/revert` | None | Withdraws the new answer, rejects its draft as the Manager, and restores the older guidance. |

For an independently verified draft, send the URL of the applicable stored or
pinned reference as `verifiedReferenceUrl`. When an unmodified Layer 1
catalogue policy supplies `authoredPolicyVersion`, send that version to approve
it as Memoria guidance for future calls. Approval also checks for open conflicts
and duplicate drafts. Rejecting a draft resolves its open conflicts, so the
other draft can be approved if it meets the remaining checks. Conversation
excerpts explain the origin of a draft. Independent references verify guidance.

Keep and revert require an open automatic update on an approved draft. Review
decisions record the reviewer and timestamp, with a verification URL or reason
where applicable. Agents can see approved guidance within their assigned scope.
Automated assessments remain separate from knowledge decisions.

Missing permission returns `403`. A missing draft or a draft in another
organization returns `404`. A stale version, incompatible status, or failed
decision or verification check returns `409`. Invalid request fields return
`422`.

## Post-call analysis

`backend/src/backend/frameworks/data_access/analysis.py` runs the post-call feedback report and saves its result
as the conversation's audit. Each attempt is an `analysis_runs` row, so processing status and
technical failures are recorded apart from any audit.

| Method and path | Permission | Response |
|---|---|---|
| `GET /api/manager/conversations/{conversationId}/analysis` | `feedback:review` | `AnalysisStatus`: the latest status (`not-started`, `queued`, `running`, `succeeded`, `failed`) and every run, newest first |
| `POST /api/manager/conversations/{conversationId}/analysis` | `feedback:review` | `202` with a new queued run, or `200` with the run already queued or running |

Body for `POST`: optional `{"retry": true}`.

| Status | When |
|---|---|
| `404` | The conversation does not exist or is in another organization |
| `409` `Conversation already analysed` | It has an audit. Audits are never replaced, so earlier results cannot be lost |
| `409` `The last run failed; retry explicitly` | The latest run failed and `retry` was not `true` |

Concurrent starts for one conversation queue a single run: every request gets that run back.

### The adapter

The run calls an `AnalysisAdapter` with an `AnalysisRequest` containing:

- `conversation`: `{id, transcript_version, events}`. Each event has the original turn number as
  `turn_id`, `kind` (`message` or `action`), `speaker` and `text`. `transcript_version` is a SHA-256
  of the events, so a report can be matched to exactly this evidence.
- `references`: the organization's approved entries for the conversation's topic (all approved
  entries if it has none), each with `id`, `section_id`, `version`, `title` and `text`.
- `criteria`: the active evaluation form version's criteria, with `evaluation_form_version` stored
  on the audit.

A legacy report must pass `parse_report`, which checks `processing_status: "complete"`, the same
`conversation_id` and `transcript_version`, all four categories completed, and every citation
pointing at a supplied turn (with a matching quote) or a supplied reference version. A
`needs-review` finding must cite at least one turn. Anything else fails the run with an error code
(`report-<code>`, `invalid-citation`, `missing-evidence`, `evidence-mismatch`, `invalid-report`,
`analysis-error`, `analysis-unavailable`, `no-evaluation-form`, `no-transcript`) and saves nothing.
The analysis status route records the failure. With no saved report, the call
detail reports `unavailable`. A saved partial report can appear as `partial`.

The audit model has one finding per category. When a report has several findings in one category,
their explanations, suggestions and evidence turns are combined, and the first cited reference is
linked.

Analysis uses an adapter supplied through `create_app(analysis=AnalysisService(sessions, adapter))`
or the scoring pilot when `layer2_template_pilot` is set locally or in the public demo. Without a
configured adapter, a run fails with `analysis-unavailable`.

Runs execute as background tasks in the API process. Any error during a run, including a report
with values of the wrong type or a failed save, ends it as `failed` with an error code
(`invalid-report`, `save-failed`, `internal-error`). If the process itself stops mid-run, the run
stays `queued` or `running`. Once it is older than 15 minutes, a `POST` with `{"retry": true}`
marks it failed with `timed-out` and starts a new attempt. A run is never replaced without that
retry flag.

## Demo entry screen

`GET /api/demo/profiles` returns the `DemoProfile[]` the entry screen offers
(`DemoProfilesApi.listProfiles`): `id`, `displayName`, `role` and
`conversationCount` (imported conversations for an Agent, `null` for a Manager).
It accepts requests without an identity in development or test mode and when
`MEMORIA_PUBLIC_DEMO=true`. It returns `404` when profile selection is disabled
or a demo profile provider is unavailable.

The frontend then sends the chosen `id` as `X-Dev-User`. Access still comes from
the stored membership: an Agent profile sees only the conversations linked to its
agent record, whatever its display name.

`seed-demo-profiles` creates the profiles. When `MEMORIA_SIMULATION_FILE` enables
archived scorecards, the profile counts and conversation reads reflect that
archive. Conversation writes and analysis requests return `405` in archive mode. The Knowledge Base still uses the regular backend routes.

## Providers

Routes read data through the interfaces in `backend/src/backend/interface_adapters/ports.py`
(`ViewerProvider`, `ConversationProvider`, `CallReviewProvider`, `KnowledgeProvider`).
Every method takes an `organization_id` and returns `None` for records that are missing
or not visible to that agent. Runtime uses PostgreSQL providers in
`backend/src/backend/frameworks/data_access/database.py`; tests can pass their own
`Providers` to `create_app()`. `tests/test_database_providers.py` runs the same
checks against database and fixture providers, so they cannot drift apart.

### Database mapping

| Stored | API |
|---|---|
| `Conversation.id` | `id` (as a string) |
| `FindingResult` `pass` / `needs_work` / `cannot_assess` | `meets-criteria` / `needs-review` / `cannot-assess` |
| `FindingCategory` `procedure` / `answer_support` / `completeness` / `communication` | `procedure` / `answer-support` / `completeness` / `communication-style` |
| `ManagerReviewOutcome` `cannot_assess` | `cannot-assess` (others unchanged) |
| `Turn.line_number` | `TranscriptTurn.number` and every evidence number, gaps kept |
| `Finding.knowledge_entry` | a `references` entry; each approval creates a new entry row, so `version` is `review-<approving review id>` |
| No audit yet | `automatedResult: "unavailable"` and call detail `status: "unavailable"` or `"partial"` when a partial report is saved |
| Flags with no Manager review / all reviewed / none | `review-requested` / `review-complete` / `feedback-ready` |

Rules the mapping applies, each covered by a test:

- Recorded actions are included as `System action` turns and can be cited as evidence.
- A category with no stored finding is `cannot-assess` with the explanation
  "No result was stored for this criterion."
- A stored `needs_work` finding whose evidence is not in the transcript is shown as `cannot-assess`,
  never as a failure without evidence.
- A conversation without a topic shows `Unassigned`.
- Approved guidance is assigned to every agent in the organization; Managers are assigned none.
- Fields the database does not store stay empty: `duration`, `TranscriptTurn.time`,
  `KnowledgeEntry.effectiveAt`, `owner`, `source` and `steps`. A conversation with no source date has
  `date: null` and is listed after the dated ones.

## Frontend projections

- `Viewer` contains the display role. The server resolves organization membership
  and permissions on each workspace request.
- `Conversation.date` and `CallReview.date` are date-only strings or `null`.
  `CallReview.duration` and `TranscriptTurn.time` are nullable display strings.
  `decision.decidedAt` is an ISO 8601 timestamp.
- `CallReview.decision` shows the latest Manager decision. The database keeps
  individual review requests and decisions.
- The Manager analysis endpoint reports run failures and their error codes.

## Scorer-independent assessment composition

Scored call responses add `assessmentVersion`, `overallScoring`, `requestLinks`
and each criterion's `scoring` ledger (points, coverage, limitations, exact
citations). An unavailable/failed assessment is not poor Agent performance.

The optional scoring fields above are a presentation/storage contract, not a
rule-engine dependency. `AnalysisService.adapter` supplies generation and
`AnalysisService.report_parser` supplies approved-policy validation. Without an
explicit scored-policy parser, scored output is rejected. The legacy report
contract and default unconfigured service remain intact.

A scored parser returns `ParsedReport.assessment_report` using `assessment-v1`,
with the request's conversation/transcript/evaluation-form versions and date.
The assessment controller checks exact supplied citations, positive and negative
evidence, finite points, coverage, completed denominators, active
form weights and null human approvals before anything is saved. It does not
choose obligations or replace the policy parser's eligibility/interpretation
checks. Partial category failures retain independently valid results in the run;
Manager decisions remain separate. No frontend component imports an engine.
See [frontend assessment data](../../frontend/README.md#assessment-data) for the data flow.
