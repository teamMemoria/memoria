# Memoria architecture

Memoria connects completed customer-service conversations to scored assessments,
cited evidence, Manager reviews, and published guidance. See the
[deployment guide](deployment.md) for the hosted services and the
[API contracts](../backend/docs/api-contracts.md) for routes and response formats.

## Backend dependencies

`main.py` assembles the FastAPI app and its providers. Each app owns its
SQLAlchemy engine and session factory. HTTP routes use request-scoped sessions from that factory,
and shutdown disposes the engine. CLI commands use `script_session`.

`entities/profiles.py` holds the demo profile naming rules. `create_app()` builds
one `SeededDemoProfiles` adapter to share the list of eligible profiles between
the demo picker and sign-in, including when archived scorecards are enabled.

Business rules use ordinary Python values. Use cases depend on those rules and
define the interfaces they need. Database adapters implement those interfaces
and own queries, locks, and transactions. Presenters shape loaded records and
typed results into API responses.

```mermaid
flowchart LR
    App["main.py"] --> HTTP["FastAPI routes"]
    App --> SQL["SQLAlchemy adapters"]
    HTTP --> UseCases["Use cases"]
    HTTP --> ReadPorts["Read provider interfaces"]
    UseCases --> Entities["Domain rules"]
    UseCases --> WritePorts["Repository interfaces"]
    SQL -. implements .-> ReadPorts
    SQL -. implements .-> WritePorts
    SQL --> Presenters["Response presenters"]
    Presenters --> Schemas["API schemas"]
```

| Path in `backend/src/backend/` | Responsibility |
| --- | --- |
| `entities/` | Ownership, permissions, assessment rules, knowledge eligibility, and knowledge health |
| `use_cases/` | Assessment execution and run coordination, review decisions, knowledge decisions and imports, and Agent and Manager progress |
| `interface_adapters/` | Read provider interfaces, record protocols, scoring adapters, and presenters |
| `frameworks/http/` | Routing, request validation, permission checks, and HTTP errors |
| `frameworks/data_access/` | Scoped queries, transactions, assessment storage, progress, clock, and pipeline integration |
| `frameworks/database/` | Session creation and ORM models |
| `schemas/` | Public request and response shapes |
| `data/` | Commands for importing, seeding, and evaluating data |
| `frameworks/narration.py` | Narration cache |
| `core/` | Settings and shared database utilities |

Backend tests keep their in-memory providers and sample records in `backend/tests/fixtures/`.

## Assessments and reviews

The analysis route uses `AssessmentRunsInteractor` to start runs and read
their status. `AnalysisRunsAdapter` connects that use case to the run service.
The use-case layer decides when to reuse or retry a run and whether a report
should complete the run, fail it, or retain partial findings. The SQL adapter
loads evidence and writes the run and audit within its transactions. The
[run boundary tests](../backend/tests/test_run_boundary.py) exercise the retry
and completion decisions with fake data access.

Assessment generation and parsing are configured at the application boundary.
`scoring_setup.pilot_services` wires in the scorer and draft generator when
`LAYER2_TEMPLATE_PILOT` is enabled in development, test, or public-demo mode.
Without a configured analysis adapter, new runs report `analysis-unavailable`.
The backend validates cited evidence and scoring before publishing a result,
and records failed attempts with error codes.

The ABCD adapter in `interface_adapters/abcd/` finds evidence in conversation
turns, recorded actions, and eligible references. General check outcomes and
combination rules live in `entities/checks.py`. The scoring validator checks
citations, points, and totals. Reference checks include source version and
exclude guidance derived from the call under review. Scored reports keep per-category results,
check outcomes, citations, and coverage. The backend loads the packaged
catalogue from `ml/src/ml/metric_categories/` when it builds the pilot. The
catalogue defines versioned check conditions and source requirements. With
any resolved points, the metric uses `100 × (earned + unresolved / 2) / applicable`.
The overall score weights the four unrounded category scores and is unavailable
when a category score is missing.

Agents can read their assigned calls and request review of a finding. A Manager
decision is stored against the request and remains separate from the automated
assessment. Both flows use the requester's stored organization membership.

## Knowledge publication

The knowledge pipeline validates and stores candidate drafts and their source
passages. It preserves source versions so a Manager can trace the guidance to
the supporting conversation. The optional demo pilot can publish eligible
consensus drafts under the configured agreement and conflict checks.

Manual publication checks the draft version, Manager permission, and eligibility.
A Manager can approve an eligible authored Layer 1 policy by its catalogue
version or approve independently verified guidance by its stored reference.
Edits retain a record of the previous content. Unapproval withdraws the
published entry from Agent knowledge and returns the draft to pending review.

## Agent and Manager progress

The timeline routes translate HTTP query parameters into dates and selections,
call an input boundary, and pass the result to a presenter. The Agent route
supplies the signed-in identity. The Manager route can request the whole
organization or one agent. [Timeline routes](../backend/src/backend/frameworks/http/progress.py)

The interactors check permissions and calculate daily results and comparisons
between the first and last assessed days. Their data-access protocols return
dates, finding counts, and recorded scores as ordinary Python values. The SQL
adapter resolves stored membership and reads the matching records in one
read-only snapshot. `create_app` supplies that adapter to both interactors.
[Progress use cases](../backend/src/backend/use_cases/progress.py) ·
[SQL adapter](../backend/src/backend/frameworks/data_access/agent_progress.py) ·
[Application wiring](../backend/src/backend/main.py)

```mermaid
flowchart LR
    HTTP["Timeline routes"] --> Boundary["Agent and Manager input boundaries"]
    UC["Progress interactors"] -. implements .-> Boundary
    UC --> Port["Progress data-access protocols"]
    SQL["SQL snapshot adapter"] -. implements .-> Port
    UC --> Output["Neutral progress output"]
    HTTP --> Presenter["Progress presenter"]
    Presenter --> Output
```

Use-case tests supply fake data access to verify the calculations and permission
rules. Timeline API tests cover the HTTP contract and scoped PostgreSQL reads.
[Use-case tests](../backend/tests/test_agent_progress_use_case.py) ·
[Timeline API tests](../backend/tests/test_progress_timeline_api.py)

## Frontend

`frontend/src/app/` owns routing, profile context, and dependency composition.
`features/` groups screens by workflow. Assessment controllers manage interaction
state, presenters shape display data, and components render scores and
evidence. Shared UI lives in `components/`, the HTTP adapter is in
`lib/httpApi.ts`, and API types are in `types/`.

The normal workspace loads saved results through the API. The optional archived
demo supplies prepared scorecards for authorized conversation reads. See the
[frontend README](../frontend/README.md#school-demo) for local simulation.

## Verification

The [architecture tests](../backend/tests/test_architecture.py) check inward
dependencies, keep persistence out of presenters, and prevent reintroducing
retired packages such as `db/`, `services/`, and `providers/`. The
[adapter tests](../backend/tests/test_adapter_boundaries.py) check that adapters
keep framework imports out, only designated modules import ML, and the
scorer's ML helpers avoid I/O. The adapter tests limit imports of `data/` from
elsewhere in the application to `main.py` and `interface_adapters/drafts.py`.
The [workflow tests](../backend/tests/test_architecture_flows.py) cover the
database-backed assessment and knowledge flows. The frontend tests cover
rendering, evidence navigation, and Agent and Manager interactions.
