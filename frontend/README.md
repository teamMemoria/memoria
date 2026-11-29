# Memoria frontend

## Regular development

Use Node.js 22 and start the backend with demo profiles. See the [local setup](../README.md#run-locally) for Docker or the [backend README](../backend/README.md#run-the-api-locally) to run Python directly.

From `frontend/`, start Vite and choose a profile at http://localhost:5173.

```sh
npm ci
MEMORIA_API_TARGET=http://127.0.0.1:8000 npm run dev
```

## School demo

Use the backend with the imported ABCD conversations. In `frontend/.env.simulation.local`, set `MEMORIA_API_TARGET` to that backend and `MEMORIA_SIMULATION_FILE` to the team's archived 25-call `scorecards.json`.

```sh
npm run demo -- --port 18906 --strictPort
```

Simulation serves read-only conversation scores. The backend still handles profile access and knowledge review.

For optional narration, run the [clip generator](../ml/generate_narration.py) with an authorized transcript export, the pinned Kokoro model files, `kokoro-onnx==0.6.1`, `soundfile==0.13.1`, and `ffmpeg`. Use `ml/output/narration/simulation/clips` or set `MEMORIA_SIMULATION_NARRATION_DIR` to your clip cache, then restart the preview.

## Assessment data

The frontend shows saved scores and evidence. The backend scores calls and validates citations. See the [API contracts](../backend/docs/api-contracts.md).

## Checks

```sh
npm run lint
npm test
npm run build
```

For hosting, see [Deployment](../docs/deployment.md#netlify-frontend).
