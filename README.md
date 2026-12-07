# Memoria

**Call scoring and knowledge drafts for customer-service teams.**

Memoria helps support agents understand how they handled a completed customer conversation and where they can improve. It connects quality assessments to transcript evidence and company knowledge, giving agents and managers a concrete starting point for coaching.

**[Open the hosted demo](https://memoria-two-eta.vercel.app/)**

## The problem

Customer-service teams handle large numbers of conversations, but reviewing each one manually takes time. Agents need specific, actionable feedback, and managers need to understand the evidence behind an assessment. Company guidance can also become fragmented or outdated as recurring questions and policies change.

Memoria brings conversation review and knowledge management into one workspace. It assesses completed conversations across four categories:

| Category | Focus |
| --- | --- |
| Procedure | Whether the agent followed applicable steps and actions |
| Answer support | Whether the agent’s answers are supported by available guidance |
| Completeness | Whether the customer’s request was adequately addressed |
| Communication style | How clearly and appropriately the agent communicated |

Assessments show supporting evidence and evidence coverage. Missing evidence can produce **Cannot assess**, rather than treating uncertainty as proof of poor performance.

## What you can do

- Browse assigned conversations as an Agent or team conversations as a Manager.
- Open a conversation’s assessment and inspect category results, checks, and cited transcript turns.
- Consult the Agent knowledge base.
- Review knowledge drafts, inspect their sources, and approve, reject, edit, or unapprove entries where permitted.
- Explore an optional pilot that extracts recurring company facts from past conversations.

## User guide

### Agent: review a conversation before your next shift

You are a support agent who wants to identify one practical improvement from a recent interaction.

1. Open the demo and choose an **Agent** profile.
2. Select a conversation from your conversation list.
3. Open one of the four assessment categories.
4. Inspect the checks and linked transcript evidence to understand the result.
5. Check evidence coverage alongside the score. An unavailable assessment means the system lacks a usable result.
6. Open the **Knowledge Base** to review published guidance relevant to your work.

### Manager: review team conversations and guidance

1. Choose the **Manager** profile.
2. Open a team conversation and inspect its assessment and evidence.
3. Open **Knowledge drafts** to browse pending, approved, flagged, or rejected entries.
4. Select an entry and inspect its content, source conversations, and any verification reference.
5. Use the available controls to edit, approve, reject, or unapprove it. Rejection requires a reason.

When the Layer 2 pilot is enabled, the knowledge import (`POST /api/manager/knowledge/imports`) extracts recurring facts. Eligible consensus candidates can be approved automatically; conflicts and other drafts remain available for review. If calls are split between two answers, reject the wrong one and the other can be approved. If the calls change to a new answer over time, it replaces the old one and is flagged so a Manager can keep or revert it (see [docs/knowledge-updates.md](docs/knowledge-updates.md)).

**The hosted profile picker is public demo access. Anyone with the link can choose a listed profile, including Manager. It is not an authentication system.**

## System architecture

| Part | Technology | Hosting |
| --- | --- | --- |
| Web interface | React, TypeScript, Vite | Vercel |
| HTTP API | Python, FastAPI, Uvicorn | Railway |
| Persistence | PostgreSQL 17 with pgvector | Railway |
| Database access and migrations | SQLAlchemy, psycopg, Alembic | Backend service |
| Assessment and knowledge processing | Python modules in `ml/` and backend adapters | Configured backend or local processing |

```text
Browser
   │ HTTPS
   ▼
React frontend — Vercel
   │ HTTPS / JSON
   ▼
FastAPI backend — Railway
   ├── Conversation, assessment, and knowledge use cases
   ├── Configured scoring and knowledge-processing adapters
   └── PostgreSQL + pgvector
```

The frontend reads assessments and submits supported actions through the API. The backend enforces organization, role, and conversation-access rules. Assessment processing validates evidence and stores results for later viewing.

The demo can also serve archived scorecards. Those are prepared assessment inputs, rather than a fresh model evaluation each time someone opens a conversation.

## Code architecture

The repository separates frontend, backend, and assessment processing. Within the backend, business rules and use cases are separated from HTTP and database details.

```text
frontend/
  src/
    app/                   Routing and dependency composition
    features/              Conversation, assessment, and knowledge screens
    components/            Shared interface components
    lib/                   HTTP adapters and shared browser utilities
    types/                 TypeScript contracts

backend/
  src/backend/
    entities/              Business rules and domain values
    use_cases/             Application workflows and their boundaries
    interface_adapters/    Controllers, presenters, and adapter contracts
    frameworks/
      http/                FastAPI routes and HTTP integration
      data_access/         Persistence adapters and transactions
      database/            SQLAlchemy models and session management
    data/                  Import, seed, and evaluation commands
    schemas/               API request and response schemas
    main.py                Application composition root
  alembic/                 Database migrations
  tests/                   Unit, integration, and architecture checks

ml/                        Assessment rules, templates, evidence, and evaluation
docs/                      Architecture and deployment documentation
docker-compose.yml         Local database, demo setup, and API
frontend/vercel.json       Vercel routes
netlify.toml               Legacy Netlify build configuration
```

Core dependencies point toward business rules and use cases. External adapters implement the required boundaries, and `main.py` supplies concrete implementations. Frontend features separate interaction controllers and presentation calculations from React views where applicable.

Python modules and functions use `snake_case`; classes use `PascalCase`. React components use `PascalCase`, hooks use the `use` prefix, and feature directories use descriptive names such as `assessment-procedure`.

See the [architecture guide](docs/architecture.md) for the other workflows and the [frontend testing guide](docs/frontend-tests.md) for contract and test locations.

### Clean Architecture in Agent Progress

An Agent selects a date range to see daily results and how each assessment category changed over that range. The [FastAPI route](backend/src/backend/frameworks/http/progress.py#L117-L129) converts the query into `ProgressInput` and calls `AgentProgressInputBoundary`. The [interactor](backend/src/backend/use_cases/progress.py#L276-L306) checks permission, validates the selection, reads a scoped snapshot through `AgentProgressDataAccess`, and computes daily results and first-to-last comparisons. The route hands the returned `ProgressOutput` to the [presenter](backend/src/backend/interface_adapters/presenters/progress.py#L168), which maps it to the HTTP response.

The arrows below show source dependencies. The thicker outlines mark the application core. At runtime the interactor calls the SQL adapter through the data-access port. [`create_app`](backend/src/backend/main.py#L97-L115) wires them together.

```mermaid
flowchart LR
    Route["FastAPI route"] --> Input["AgentProgressInputBoundary"]
    UseCase["AgentProgressInteractor"] --> Input
    SQL["PostgreSQL adapter"] --> Port["AgentProgressDataAccess"]
    UseCase --> Port
    Presenter["HTTP presenter"] --> Output["ProgressOutput"]
    UseCase --> Output
    UseCase --> Domain["Date range and result types"]
    classDef core stroke-width:3px
    class UseCase,Input,Port,Output,Domain core
```

The [SQL adapter](backend/src/backend/frameworks/data_access/agent_progress.py#L110) owns database queries and the read transaction. The [aggregation test](backend/tests/test_progress_aggregation.py) exercises the same interactor with a fake port, and the [database adapter tests](backend/tests/test_agent_progress_adapter.py) check membership, topic scope, and consistent snapshots against PostgreSQL. The [architecture tests](backend/tests/test_architecture.py) enforce the backend core's import rules.

Some outer boundaries still need work. The [Layer 2 draft adapter](backend/src/backend/interface_adapters/drafts.py#L8-L9) reuses pure masking and claim-extraction helpers from the import and seed package. The [adapter tests](backend/tests/test_adapter_boundaries.py#L39-L45) allow that specific dependency. The [Agent review SQL adapter](backend/src/backend/frameworks/data_access/feedback.py#L94-L145) handles finding eligibility and duplicate requests in the same method as the database write. Assessment-run decisions still share the SQL service with persistence, and the knowledge import route still depends on its concrete SQL service. See [assessment-run follow-up #243](https://github.com/teamMemoria/memoria/pull/243) and [knowledge import follow-up #244](https://github.com/teamMemoria/memoria/pull/244).

### Design principles and extension points

- **Dependency inversion (DIP).** The use case owns [`AgentProgressDataAccess`](backend/src/backend/use_cases/progress.py#L90-L101), which describes the records it needs in application terms. The PostgreSQL adapter implements that port using SQLAlchemy. An aggregation test can supply the same records through a fake adapter, so a query change and a change to Progress calculations can be tested independently.
- **Single responsibility (SRP).** The Progress interactor owns how daily results and comparisons are calculated. The [frontend presenter](frontend/src/features/progress/presenter.ts) turns those results into chart series, labels and display values. [`ProgressChart`](frontend/src/features/progress/ProgressChart.tsx) renders that view data. A change to the chart labels belongs in the presenter, while a change to the first-to-last comparison belongs in the use case.
- **Open/closed principle (OCP).** To add a scorer for a different conversation corpus, implement [`AnalysisAdapter.analyse`](backend/src/backend/entities/assessments.py#L34-L38) and supply it to `AnalysisService` with the corresponding report parser and validation policy. The [pilot setup](backend/src/backend/frameworks/data_access/scoring_setup.py#L45-L70) already supplies `TemplatePilot` this way. The assessment workflow still uses the same [generation, parsing, and validation sequence](backend/src/backend/use_cases/assessments.py) and the same HTTP entry point.

### Decorator for archived scorecards

[`ArchivedReads`](backend/src/backend/frameworks/demo_scorecards.py#L102-L154) implements the provider methods used by the existing routes and wraps the configured providers. It asks the wrapped provider for the conversations the requester can see, then selects matching archived scorecards and adds their prepared scores. [`create_app`](backend/src/backend/main.py#L110-L118) installs the wrapper when an archive is configured, so the routes and underlying providers can serve either mode. [Archive tests](backend/tests/test_narration.py#L134) exercise scoped reads and the write guard. The archive is read-only for call actions, and the archived Manager listing currently ignores its status and search filters.

## Run locally

### Prerequisites

- Git
- Docker Desktop with Docker Compose
- Node.js 22 and npm
- Access to the course conversation-data repository

Python 3.13+ and [uv](https://docs.astral.sh/uv/) are needed if you run the backend or its tests outside Docker.

### 1. Clone the application and data

```sh
git clone https://github.com/teamMemoria/memoria.git
git clone https://github.com/marcomarchesanogenesys/uoft-ftli-2026-genesys-docs.git
cd memoria
```

Keep the repositories beside each other. The application reads conversations from:

```text
../uoft-ftli-2026-genesys-docs/curated/conversations
```

### 2. Start the database and backend

With Docker Desktop running:

```sh
docker compose up --build
```

Compose starts PostgreSQL, applies migrations, imports the demo conversations, assigns topics and synthetic dates, seeds profiles and policy drafts, and starts the API.

- [API readiness](http://localhost:8000/ready): returns `{"status":"ready"}`
- [Interactive API documentation](http://localhost:8000/docs)

Initial setup loads data and pending policies; it does not generate all conversation assessments.

### 3. Start the frontend

In another terminal:

```sh
cd memoria/frontend
npm ci
```

On macOS or Linux:

```sh
MEMORIA_API_TARGET=http://127.0.0.1:8000 npm run dev
```

On Windows PowerShell:

```powershell
$env:MEMORIA_API_TARGET = "http://127.0.0.1:8000"
npm run dev
```

Open [localhost:5173](http://localhost:5173) and choose a demo profile.

To use a different conversation-data location, set `MEMORIA_CONVERSATIONS_DIR` before starting Compose. Stop the services with `docker compose down`; the database volume is retained.

For native backend setup, data commands, and migrations, see the [backend guide](backend/README.md). For archived assessment simulation and narration setup, see the [frontend guide](frontend/README.md).

### Demonstrate data persistence

Use the regular database-backed workspace. For sample data, run `docker compose exec backend uv run seed-progress-demo` from the repository root and use the **Progress Agent (synthetic)** profile. The scorecard archive is read-only for call actions.

1. Choose the Agent profile, open a conversation marked **Needs review**, and select **View feedback**.
2. Enter a distinct sample note in **Context for this call**, click **Save context**, and wait for the saved timestamp.
3. Restart the API with `docker compose restart backend` from the repository root and wait for [API readiness](http://localhost:8000/ready). Keep the PostgreSQL volume in place.
4. Open a fresh browser session. Choose the same profile and reopen the same finding. Confirm the saved note and timestamp load.

The [PostgreSQL integration test](backend/tests/test_architecture_flows.py#L48) also checks that Agent context, a Manager review decision, and knowledge draft states reload through a fresh app instance.

### Troubleshooting

| Symptom | Check |
| --- | --- |
| Setup cannot find conversations | Confirm the data repository exists and `curated/conversations` contains JSON files. |
| Frontend cannot load profiles | Check API readiness and explicitly set `MEMORIA_API_TARGET` to port 8000. |
| Conversation has no assessment | Importing demo data does not run scoring. Use the configured pilot or documented archived-demo setup. |
| Database connection fails | Confirm Docker is running and port 5432 is available. |

## Hosting

See the [deployment guide](docs/deployment.md) to set up Railway and Vercel, configure the hosted demo, and verify a release.

## Development checks

With the local PostgreSQL service running:

```sh
cd backend
uv sync --frozen
uv run ruff check
uv run ruff check ../ml
uv run pytest
cd ..
uv run --project backend --frozen python -m pytest ml -q
```

Backend database tests recreate a separate disposable test database. Use local development credentials and a dedicated test database.

From `frontend/`:

```sh
npm ci
npm run lint
npm test
npm run build
```

The [GitHub Actions workflow](.github/workflows/ci.yml) runs on pull requests and pushes to `main`. Ruff checks Python lint and formatting, and Oxlint checks the frontend. CI also checks Alembic upgrade, downgrade and schema consistency, Python and frontend tests, Playwright browser tests, and the production frontend build.

[Pull request #253](https://github.com/teamMemoria/memoria/pull/253) shows how the team checks a behavior-preserving change before merging. It replaced repeated scans with daily indexes and added a [regression test](backend/tests/test_progress_aggregation.py) for a full-year range with duplicate daily records, empty days, and a genuine zero score. The PR reports that 116 focused tests passed and that the old and new calculations agreed across 200 deterministic cases. The [reviewer verified the daily totals and first-to-last comparisons](https://github.com/teamMemoria/memoria/pull/253#pullrequestreview-6207476937), and [backend and frontend CI passed](https://github.com/teamMemoria/memoria/actions/runs/47594295333).

## Data and prototype limitations

Layer 1 supplies authored generic policies. The optional Layer 2 pilot identifies recurring company facts, currently emphasizing values such as prices and durations. In the pilot, facts supported by at least 10 calls and 70% agreement can be published automatically, subject to conflict and review-state checks. Agreement does not independently establish correctness; repeated mistakes can produce incorrect guidance.

## Team

Memoria is built by five teammates who contribute across features.

| Teammate | Brief bio |
| --- | --- |
| [Daniel Wang](https://github.com/DanisLol) | Built the Agent Progress use case and daily comparison charts, implemented organization-scoped permissions, and set up the FastAPI deployment on Railway. |
| [Derek Sun](https://github.com/dereksun00) | Designed PostgreSQL models and migrations, built the conversation import tools, and added topic-scoped Progress queries and team charts for Managers. |
| [Nicolas Cantanhede](https://github.com/nickcantanhede) | Built assessment scoring and evidence checks, connected saved scores to the call review interface, and integrated archived scorecards into the demo. |
| [Rayaan Wasay Iftikhar](https://github.com/rayaanw) | Built the demo profile picker, added Progress API endpoints for Agents and Managers, tested adapter boundaries, and configured Vercel routing. |
| [Ritvik Aggarwal](https://github.com/ritvikagg) | Developed the Layer 2 knowledge extraction pilot, built logic to detect when recurring answers change, and added a Manager workflow to keep or revert automatic updates. |
