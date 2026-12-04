# Deploy Memoria

Railway runs the API and PostgreSQL. Vercel builds and serves the frontend. The public school demo lets visitors choose a seeded Agent or Manager profile. Use approved demo data and leave demo access off for deployments that require authenticated users.

## Railway backend

1. Connect the Railway service to the Memoria repository and deploy `main`.
2. Use the repository root `/` as the build context and select `/backend/Dockerfile` as the Dockerfile path. You can also set `RAILWAY_DOCKERFILE_PATH=/backend/Dockerfile`. The image needs both `backend/` and `ml/`.
3. Enable the `vector` extension on the hosted PostgreSQL database. Set `DATABASE_URL` as a Railway secret using the `postgresql+psycopg://` driver.
4. Generate a public HTTPS domain. Set the Railway health check to `/health` and check `/ready` separately for database connectivity.
5. Set the Railway **Pre-deploy Command** (Settings → Deploy) to `uv run alembic upgrade head`.

The image installs locked dependencies and starts Uvicorn on Railway's `PORT`. It never runs migrations: the pre-deploy command runs them once per deploy, in the same image, before the new release starts, and a failed migration stops the deploy. Alembic connects with `MIGRATION_DATABASE_URL` when it is set and falls back to `DATABASE_URL`, so migrations can run as an admin user while the API connects as a user that can only read and write data. Locally, the Compose `setup` service runs the migrations.

| Variable | Value for the hosted demo |
| --- | --- |
| `MEMORIA_APP_ENV` | `production` |
| `MEMORIA_PUBLIC_DEMO` | `true` |
| `MEMORIA_CORS_ORIGINS` | The exact frontend origin, such as `https://memoria-two-eta.vercel.app` |
| `MIGRATION_DATABASE_URL` | Optional. An admin `postgresql+psycopg://` URL used only by the pre-deploy migrations |

Use comma-separated origins if more than one frontend has access. Include the scheme and optional port, without a path.

## Vercel frontend

Import the repository into Vercel and set `main` as the production branch. Use the Vite preset, `frontend` as the root directory, and Node.js 22. The build command is `npm run build` and the output directory is `dist`. [Vercel’s rewrite config](../frontend/vercel.json) serves `index.html` on direct visits to app routes.

| Build variable | Value for the hosted demo |
| --- | --- |
| `VITE_API_BASE_URL` | The Railway HTTPS origin without a trailing `/api` |
| `VITE_DEMO_LOGIN` | `true` |

Set these variables for the intended Vercel deployment environment, then redeploy after any changes. The frontend loads profiles from `/api/demo/profiles` and sends the selected ID as `X-Dev-User`. The API checks that profile's organization membership and permissions.

The [older Netlify deployment](https://memoria-ftl.netlify.app/) uses [its original build configuration](../netlify.toml). Include its origin in Railway’s CORS list if it still needs API access.

## Optional demo features

- **Layer 2 pilot.** Set `LAYER2_TEMPLATE_PILOT=true` on Railway and `VITE_LAYER2_TEMPLATE_PILOT=true` on Vercel. Redeploy both services. The frontend variable shows **Run pilot assessment** on a Manager's call overview. To generate drafts, send `POST /api/manager/knowledge/imports` with the Manager's `X-Dev-User` header. Eligible consensus drafts can be approved automatically, and other drafts stay in the review queue.
- **Archived scorecards.** If the hosted demo uses the prepared 25-call archive, set `MEMORIA_SIMULATION_FILE` on Railway to the path of the archive available to the service and set `VITE_HOSTED_DEMO_SCORECARDS=true` on Vercel. The backend limits conversation lists and Progress to authorized calls in the archive and serves their scores read-only. To use an alternate narration cache, set `MEMORIA_SIMULATION_NARRATION_DIR` on Railway.

## Verify and recover

1. Check the deployed commit, the pre-deploy log for successful migrations, and the deploy log for API startup. Confirm that `/health` and `/ready` both return HTTP 200.
2. Open the Vercel site as an Agent and a Manager. Check conversation access, assessment evidence, and the Knowledge Base. Use disposable demo records for write checks.
3. Check CORS preflights from the exact frontend origin for GET requests with `X-Dev-User` and JSON writes with `Content-Type` and `X-Dev-User`. Verify that an unlisted origin gets no allow-origin header.
4. If a release needs to be rolled back, redeploy the last working application release after confirming it supports the deployed database schema. Coordinate any database recovery separately.
