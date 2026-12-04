# Memoria frontend

## Regular development

Use Node.js 22 and start the backend with demo profiles. See the [local setup](../README.md#run-locally) for Docker or the [backend README](../backend/README.md#run-the-api-locally) to run Python directly.

From `frontend/`, start Vite and choose a profile at http://localhost:5173.

```sh
npm ci
MEMORIA_API_TARGET=http://127.0.0.1:8000 npm run dev
```

## School demo

Use the [local API setup](../backend/README.md#run-the-api-locally) to import the ABCD conversations. Start the API from `backend/` with the team's archived 25-call `scorecards.json`.

```sh
MEMORIA_APP_ENV=development MEMORIA_SIMULATION_FILE=/path/to/scorecards.json uv run uvicorn backend.main:app --host 127.0.0.1
```

From `frontend/`, start the demo and open [localhost:18906](http://localhost:18906).

```sh
MEMORIA_API_TARGET=http://127.0.0.1:8000 npm run demo -- --port 18906 --strictPort
```

You can also set `MEMORIA_API_TARGET` in `frontend/.env.simulation.local`. If you already have a local demo setup, move `MEMORIA_SIMULATION_FILE` and any `MEMORIA_SIMULATION_NARRATION_DIR` setting to `backend/.env` or the API startup environment. The local and hosted demos share the API for profiles, read-only archived scores, and Progress. Knowledge review still uses the configured database. The demo startup checks that the API has an active archive.

For optional narration, run the [clip generator](../ml/generate_narration.py) with an authorized transcript export, the pinned Kokoro model files, `kokoro-onnx==0.6.1`, `soundfile==0.13.1`, and `ffmpeg`. The API reads clips from `narration/` next to `scorecards.json`. For an existing clip cache, set `MEMORIA_SIMULATION_NARRATION_DIR` on the backend and restart the API.

## Assessment data

The frontend shows saved scores and evidence. The backend scores calls and validates citations. See the [API contracts](../backend/docs/api-contracts.md).

## Checks

```sh
npm run lint
npm test
npm run build
```

For hosting, see [Deployment](../docs/deployment.md#vercel-frontend).
