# Memoria backend

Use Python 3.13, uv, and PostgreSQL 17 with pgvector. For the full app in Docker, start with the [root README](../README.md#run-locally). For Railway, see [Deployment](../docs/deployment.md#railway-backend).

## Run the API locally

Start just PostgreSQL with `docker compose up -d db` from the repo root. Compose enables pgvector and creates the local `callassist` database.

Run the following from `backend/` after cloning the [curated conversation data](https://github.com/marcomarchesanogenesys/uoft-ftli-2026-genesys-docs) next to Memoria.

```sh
uv sync --frozen
uv run alembic upgrade head
uv run setup-demo
MEMORIA_APP_ENV=development uv run uvicorn backend.main:app --reload
```

Set `DATABASE_URL` in `backend/.env` if you use a different local database. The API serves [readiness](http://localhost:8000/ready) and [OpenAPI docs](http://localhost:8000/docs) on port 8000.

`uv sync` installs the sibling `ml/` package as an editable path dependency. Keep both directories in the checkout and use the repository root as the Docker build context.

## Work with demo data

`setup-demo` imports conversations, assigns topics and synthetic dates, seeds profiles, and loads the five Layer 1 policies as pending drafts. Re-running setup updates existing records. It preserves policy reviews and approvals.

The curated dataset is pinned at commit `c39d2e0610417256bf05811b774d400deea7456f`. Keep conversation files in the separate data repo. Pass a different directory to `setup-demo` or set `MEMORIA_CONVERSATIONS_DIR` to use another copy.

Run individual steps from `backend/` when you need to update only part of the data.

| Task | Command |
| --- | --- |
| Validate and profile the dataset | `uv run profile-conversations <directory>` |
| Import or refresh conversations and metrics | `uv run import-conversations <directory>` |
| Apply the [topic mapping](src/backend/data/topic_mapping.toml) | `uv run assign-topics` |
| Assign dates for demo timelines | `uv run assign-synthetic-dates` |
| Seed Agent and Manager profiles | `uv run seed-demo-profiles` |
| Seed pending Layer 1 policies | `uv run seed-demo-policies` |

The import and seed commands use the `default` organization unless you pass `--organization <slug>`. Imports refresh metrics from the source data. Demo dates are stored separately from source dates.

## Checks and evaluation

Run these from `backend/` with local PostgreSQL running.

```sh
uv run ruff check
uv run pytest
```

Database tests recreate `callassist_test` by default. Set `TEST_DATABASE_URL` to use another disposable local database.

- **Index benchmark.** Point `DATABASE_URL` at a disposable migrated database ending in `_index_benchmark` and run `uv run python -m tests.query_plan_fixture`. The benchmark rolls back its synthetic rows.
- **Human scoring.** Generate a blank worksheet with `uv run select-eval-set`. See the [evaluation guide](evaluation/README.md).
- **Layer 2 experiment.** Run `uv run python -m backend.data.layer2_evaluation` to compare inferred candidates against the ABCD guidelines. The first run downloads the pinned dataset into `.abcd/`, and the report goes to `results/layer2-candidates.md`.
- **Artifact provenance.** Use [the manifest helper](src/backend/data/provenance.py) to write a `.provenance.json` sidecar for generated data.

See the [API contracts](docs/api-contracts.md) for endpoints, access rules, and response formats.
