# Daily Agent progress (#168)

## User behavior

Choose one inclusive Start date and End date and one required Topic, then **Show progress**.
The initial range is the previous 28 complete UTC days. Select a topic explicitly; there is
no All topics option, grouping control or separate trend-data table. Reporting is daily.

Four compact, vertically aligned charts show Procedure, Answer support, Completeness and
Communication style separately so equal rates cannot hide one another. All charts use the same
dates and fixed 0–100% scale. A category without assessed findings says **No assessable results**. Each point
combines findings from all this Agent's conversations for that topic on that UTC conversation
date. Rates are `passes / (passes + needs_work)`: add counts before dividing, never average
conversation percentages. Cannot-assess findings stay separate. Missing rates appear as gaps;
a true zero remains zero. Focus/select/tap a point to inspect all categories for its day. The native Inspect day
selector also reaches every date in long ranges without hundreds of tab stops. Mobile charts
scroll together within one viewport to preserve alignment and readable axis labels. Selecting a
day marks that date across all four charts; day details show all category rates, counts and sample
sizes. Each chart has a category caption and its existing category color.

Each category's table row compares its first and last days **with assessed findings** inside
the selection. Both actual dates, rates and counts are shown. Change is
`100 * (last_rate - first_rate)` percentage points. Endpoint dates can differ by category.
This is endpoint change, not a comparison of two totals or a summary of all intervening days.
The chart shows the full pattern; there is no overall-rate summary.

Fewer than two assessed days yields null change and **Not enough data to show change**.
One assessed conversation/day still shows rates as points, without lines suggesting movement.
Several conversations on one day also cannot establish change. Cannot-assess-only categories
have no endpoint rate. Empty selections, pending assessments and failed reads are explicit.

Dates remain labelled synthetic: the 200 conversation JSON files pinned by Memoria have no
call calendar timestamps. Standard setup generates January/February dates; the dedicated
Progress fixtures use November/December. Undated calls are excluded. These timelines demonstrate
the feature, not real longitudinal improvement.

## Ownership and architecture

- Daniel #168: neutral contracts/interactor, persistence port and membership/snapshot adapter,
  frontend controller/presenter/view, synthetic fixtures, focused tests and workflow verification.
- Derek #222: permanent shared scoped SQL reads and database tests.
- Rayaan #223: permanent HTTP routes/schemas/presenter/composition, API tests and documentation.

The permanent #222/#223 implementations remain their owners' work. A temporary integration
for local review lives outside this checkout in sibling `local-live-progress/`. It reads real
PostgreSQL without request interception. Keep it until Daniel confirms removal, and preserve
all #168 changes (including responsive date fields) when removing it.

Following the course's SOLID/Clean Architecture direction, core policy imports no React,
FastAPI, Pydantic, SQLAlchemy or ORM types. Reuse DateRange, ResultCounts and criterion mapping.
No Manager UI, scoring, schema migration or deployment work is included. Existing Agent/Manager
progress API contracts remain intact.

## Core and query handoff

`ProgressInput(dates: DateRange, topic_id: int)` requires a positive topic and at most 366
inclusive days, including single-day ranges. UI dates convert to half-open UTC windows.
9999-12-31 is unsupported because its exclusive next-day boundary overflows.
`AgentProgressInputBoundary.progress(CurrentUser, ProgressInput)` returns `ProgressOutput`;
`topics(CurrentUser)` returns organization-scoped TopicOptions. Agent permission precedes reads.
`AgentProgressDataAccess.read_progress` returns ProgressRecords (resolved Agent identity,
required topic, WindowRecords of trends and conversation counts).

`frameworks/data_access/agent_progress.py` resolves stored membership and selected topic in one
read-only REPEATABLE READ snapshot. The injected ProgressQueryReader needs these #222 methods:

| Method | Inputs | Neutral output |
| --- | --- | --- |
| get_agent_performance_trends | session, organization_id, agent_id, window, period=DAY, topic_id | FindingTrend(period_start: date, category, counts) sequence |
| get_agent_conversation_counts | same | PeriodCallCount(period_start: date, count) sequence |
| list_organization_topics | session, organization_id | TopicOption(id, name, source_dataset) sequence |

Bucket values are UTC dates, not datetimes. Every read uses matching org/Agent/topic/window
scope. Dated conversations awaiting findings contribute to call counts. No two-window SQL
comparison query is needed: core derives endpoints from the same daily data as the chart.
Unlinked membership returns empty records; missing membership/topic fails closed. No fallback
to older unscoped queries is permitted.

### PostgreSQL query implementation (#222)

Inject `backend.frameworks.data_access.agent_progress_queries` as the `ProgressQueryReader`.
Its finding and call queries use the same organization, Agent, topic, and half-open
`synthetic_started_at` predicates. PostgreSQL converts the timestamp to UTC before truncating
to the requested period and casting the bucket to a date. The timeline requests daily buckets.

- The finding query joins calls to their audits and findings through the organization-aware
  foreign keys. It groups by bucket and category and counts pass, needs-work, and cannot-assess
  findings separately. Several calls on the same day contribute to the same category counts.
- The call query groups the scoped conversation rows directly. A dated call awaiting findings
  still counts once. Calls missing `synthetic_started_at` fall outside the time predicates.
- The topic query lists topics linked to at least one conversation in the resolved organization,
  ordered by name, dataset, and ID. Topics with the same name in different datasets keep their own
  IDs. A selection without matching calls in the date range returns empty finding and call lists.

The reader uses the caller's session so membership, topics, and counts can share Daniel's
read-only snapshot. The core calculates rates and endpoint changes from the returned records.
The queries reuse the existing conversation, audit, and finding schema and indexes.
The existing Agent and Manager progress queries retain their grouping and response contracts.

Run `uv run pytest tests/test_agent_progress_queries.py tests/test_performance_trends.py
tests/test_progress_database.py` from `backend/` with disposable PostgreSQL. The tests exercise
same-day totals, window edges, non-UTC database sessions, pending and undated calls, topics
with and without results, tenant and Agent isolation, and injection into the real snapshot adapter.

## HTTP handoff (#223)

- `GET /api/agent/progress/topics` returns `{id, name, sourceDataset}[]`.
- `GET /api/agent/progress/timeline?from=2026-11-01&to=2026-11-28&topicId=7`.

All three timeline query parameters are required. There is no Agent selector. Keep existing
Agent/Manager endpoints and their schemas unchanged. The new contract is defined in
`frontend/src/types/progress.ts`:

- agentId, agentName, required topic, period="day", dateBasis="synthetic".
- window: from, to, total callCount, chronological points including empty days.
- Point: start/end (same date), callCount, hasResults, overall counts, four criteria.
- Criterion: existing id/title, counts `{meetsCriteria, needsReview, cannotAssess}`, assessed,
  nullable passRate fraction in [0,1].
- Four comparisons: id/title, nullable first/last, nullable passRateChangePp.
- Endpoint: `{date, result: Criterion}`. One assessed day has equal first/last and null change;
  no assessed days has null endpoints. Zero is a valid assessed rate.

HTTP translates input/output/errors; core owns aggregation and endpoint policies. Errors:
401 missing identity, 403 wrong role, 404 inaccessible topic/membership, 422 invalid/missing
input, 503 unavailable persistence. Empty selections return 200. Frontend verifies Agent,
dates, topic and fixed daily period, applies filters together and discards stale responses.

## Demo and verification

Run `uv run seed-progress-demo` from backend in development/test mode. The seed is idempotent
and preserves existing calls/reviews. Select **Progress Agent (synthetic)**, **Billing**,
November 4–20, 2026: Procedure goes from 0% to 100% (+100 pp). November 3 alone shows one
conversation with no change. December 1 alone is cannot-assess-only. Select **Account** on
November 10 for an empty date range. **Other Progress Agent (synthetic)** owns a separate single call.

Backend, with disposable PostgreSQL in TEST_DATABASE_URL:

```sh
uv run pytest tests/test_agent_progress_use_case.py tests/test_agent_progress_adapter.py tests/test_progress_demo.py tests/test_architecture.py tests/test_progress_periods.py tests/test_progress_database.py tests/test_progress_api.py
uv run ruff check
```

Frontend:

```sh
npm test
npm run lint
npm run build
npm run test:e2e
```

Playwright's strict server uses 5178; use a separate config/port while the review preview is
running there. Tests cover weighted daily aggregation, category-specific endpoints, gaps,
zero rates/decline/unchanged, one-day/cannot-assess/empty states, date limits, required topics,
permissions, stored membership, snapshot semantics, failed/stale responses, accessible point
details and date-field containment at 19 widths with the sidebar open/closed. External local
API/SQL tests additionally verify real PostgreSQL, same-topic same-day conversations, date
boundaries and non-UTC database-session timezone behavior; see its README for the command.

PR verification (December 2, 2026), rebased onto main `0ac95b5`: 194 frontend tests,
87 focused backend tests and 14 Chromium browser checks passed. Frontend lint/build,
backend Ruff lint/format and `git diff --check` passed. ML: 57 passed, 1 skipped,
199 subtests passed. Vite retains its existing >500 kB bundle warning.

The full backend run had 966 passing tests and two pre-existing failures, both reproduced
in an isolated, unmodified copy of main `0ac95b5`:

- `test_knowledge_decisions.py::test_edit_persists_without_publishing_or_losing_source_evidence`
- `test_knowledge_decisions.py::test_edit_cannot_reuse_the_catalogue_version_for_different_layer_1_guidance`

The external real API/PostgreSQL preview previously passed six checks; those temporary
implementations/tests are excluded from this PR. Core/adapter line coverage previously
measured 99% (adapter 100%).

The separate-chart display was checked with equal 100% categories, shared daily markers,
fixed axes, explicit empty-category labels and narrow-screen alignment. Captions and empty
labels remain visible while panning all plots together. Per-day hit areas never overlap,
including 366 consecutive assessed days. Independent review findings were fixed with
failing-then-passing browser regressions. Display changes require no backend/API changes.

Frontend review images are saved under `docs/images/agent-progress-*.jpg`. They were captured
from the synthetic Billing preview with the excluded temporary #222/#223 integration.
