# Phase 4 release

## Local Firebase and Gemini

Copy `.env.example` to the ignored `.env.local` only if a local file does not already exist. Keep Gemini settings in the local file. Set `FIREBASE_PROJECT_ID=demo-bizsim` and `FIRESTORE_EMULATOR_HOST=127.0.0.1:8185` to use the local emulator.

```sh
npx firebase-tools@13.35.1 emulators:start --only firestore --project demo-bizsim
python -m uvicorn backend.app.main:app --env-file .env.local --host 127.0.0.1 --port 8000
```

Run the emulator and API in separate terminals. The pinned emulator command was tested with Java 17. The API uses the Google Cloud Firestore server client. The emulator can run without Google credentials. A hosted Firestore database requires Application Default Credentials. [Firebase server setup](https://firebase.google.com/docs/firestore/quickstart-server) · [Emulator setup](https://firebase.google.com/docs/emulator-suite/connect_firestore)

`GET /healthz` checks the API process. `GET /readyz` verifies access to the configured store. It returns `storage: firebase` when Firestore is active.

## Deploy

1. Select an existing Firebase project with a Firestore database. Use the default database unless named database rules and credentials are configured separately.
2. Deploy the Firestore rules and index exemptions from this repository. The rules deny direct client access. The API reaches Firestore through its service identity. [Firebase Security Rules](https://firebase.google.com/docs/firestore/security/get-started)
3. Give the Cloud Run service account access to Firestore and to the proxy secret in Secret Manager. Set `FIREBASE_PROJECT_ID` and mount `BIZSIM_PROXY_TOKEN` from Secret Manager. Configure the startup probe at `/readyz`. Use the included Dockerfile. [Cloud Run identity](https://docs.cloud.google.com/run/docs/configuring/services/service-identity) · [Source deployment](https://docs.cloud.google.com/run/docs/deploying-source-code)
4. Build the frontend on Vercel from the repository root. Set `BIZSIM_API_ORIGIN` to the Cloud Run URL and `BIZSIM_PROXY_TOKEN` to the same secret used by the API. Set both as server environment variables. The Vercel configuration points to the frontend build. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build)
5. Verify that the API reports Firebase readiness. Open the frontend in a clean browser. Run both demos, reload a run, compare a replay, and print the day-30 report. Use the reachable frontend URL for the submission.

Cloud Run uses a service identity. The repository carries neither a service account JSON file nor a Gemini key. The proxy credential restricts direct backend access. The demo frontend still accepts anonymous visitors.

For the Wave 1 agent path, set `GEMINI_MODEL_FAST` and `GEMINI_MODEL_FALLBACK` to distinct models. Set `GEMINI_THINKING_BUDGET=0` and `GEMINI_MAX_OUTPUT_TOKENS=400`. Use `--min-instances=1 --cpu-boost --cpu-throttling`. Keep the service close to Firestore. An open event stream keeps request CPU available for background agent work. [Cloud Run CPU settings](https://docs.cloud.google.com/run/docs/configuring/services/cpu) · [Minimum instances](https://docs.cloud.google.com/run/docs/configuring/min-instances)

For Gemini on Vertex AI, enable the Vertex AI API and grant the Cloud Run service account `aiplatform.endpoints.predict` in the project billed for inference. Set `GEMINI_VERTEX_PROJECT` to that project ID and `GEMINI_VERTEX_LOCATION=global`. Cloud Run uses its service identity for these calls. For the Gemini Developer API, leave the Vertex project unset and supply `GEMINI_API_KEY` through Secret Manager on Cloud Run or through the ignored environment file for local development. [Model access control](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/access-control)

Set `FIREBASE_REPORT_ORIGIN` to the stable HTTPS backend origin where the unlisted report routes are available. The server publishes report data, the standalone HTML, and the PDF together in Firestore. Test a copied report link and its PDF from a new browser profile.

## Submission

- Verify Google Cloud credit redemption and add the proof to [credits-proof.md](credits-proof.md).
- Confirm the deployed URL and GitHub URL.
- Record the demo and submit the project before the Buildathon deadline.
