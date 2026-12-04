# Decisions

## Wave 1 Gemini benchmark

Run 20 paced probes for each configuration with the configured Flash-Lite model. Times include failed requests.

| Configuration | p50 | p95 | Timeouts | HTTP 200 | HTTP 429 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A. Current tool round trip | 1,615 ms | 2,269 ms | 0 | 18 | 2 |
| B. Minimal thinking and tool round trip | 1,521 ms | 2,088 ms | 0 | 18 | 2 |
| C. Minimal thinking with state in the request | 886 ms | 1,178 ms | 0 | 19 | 1 |

Use configuration C. It has the lowest measured p95. Keep one SDK request per attempt. The controller can make one retry with a different model. Keep the model names in environment variables. Reuse the client connection during each server lifespan.

### Full-run measurement

Run `python -m scripts.agent_run_probe --day-interval 2.4` to measure three complete runs. Use `--output` to select the JSON file. The probe returns a failure if a latency or reliability check fails.

Add `--hosted-origin <tag URL>` to test a Cloud Run revision over HTTP. The probe keeps a live event stream open as the workspace does. It times engine-only requests and reads agent metrics from the saved log. The probe reads the proxy secret from the ignored local settings file.

On the second full-run measurement, after connection reuse, the per-run p95 results were 4,438 ms, 6,016 ms, and 6,000 ms. Nine of 51 attempts timed out. The World Agent passed 17 of 21 live calls. The Coach passed 16 of 21. The engine and event export tests passed. The Cloud Run API rejected the service settings update because project billing was disabled.

After billing resumed, the tagged Cloud Run revision with the Gemini Developer API reached 5,825 ms p95. Two out of 50 attempts timed out. Live results reached 19 of 21 World calls and 20 of 23 Coach calls. The slowest engine-only request took 1,315 ms. The Developer API returned 429 and 503 responses.

The same fast and fallback models are available through Vertex AI with the billed project. Five direct trial calls per model all succeeded. The fast model reached 2,661 ms p95 and the fallback model reached 2,145 ms p95 in that trial. Use the tagged Cloud Run revision and its service identity to measure the full run. [Gemini 3.5 Flash-Lite](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash-lite)

The first three hosted Vertex runs reached 1,538 ms p95 with zero timeouts. They recorded only 20 Coach calls. Cloud Run logged Firestore read aborts from transaction contention. A bounded retry covered isolated aborts. Two Coach checkpoints on the third rerun still exhausted the retry. Use read-only transactions for snapshots and commit each agent's events in one write transaction. The emulator test injects an abort before any application write and verifies that the day and its two stream events commit once.

Cloud Run revision `bizsim-backend-00007-ceg`, in `asia-south1`, passed all aggregate thresholds. It used `gemini-3.5-flash-lite` and `gemini-3.5-flash` through Vertex AI's global endpoint with a 2.4-second pause before each HTTP advance. The tagged revision kept its own test URL and the public backend continued to serve the current release.

| Run | Model | Gemini p95 | Timeouts | World live | Coach live | Maximum advance time |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Service | 1,481 ms | 0/14 | 7/7 | 7/7 | 1,328 ms |
| 2 | Product | 1,516 ms | 0/14 | 7/7 | 7/7 | 1,315 ms |
| 3 | Service | 6,002 ms | 1/14 | 6/7 | 7/7 | 1,319 ms |
| Total | 90 days | 1,516 ms | 1/42 (2.38%) | 20/21 (95.24%) | 21/21 (100%) | 1,328 ms engine-only |

- Use FastAPI to define the HTTP routes and publish OpenAPI. Use Pydantic to validate the request, response, and stream models.
- Use openapi-typescript to generate the frontend types from OpenAPI. This gives the Python and TypeScript code one contract.
- Use Ruff for lint and format checks and mypy for static type checks. Use Python unittest for contract checks.
- Use setuptools to install the Python package and its dependencies into a development environment.
- Use integer PKR and basis points in the API. Store the run seed as an unsigned 32-bit integer so browsers can pass it without precision loss.
- Include the expected day in advance requests. This gives the server a way to reject stale requests without advancing the run twice.
- Use Uvicorn to serve FastAPI locally. Use Hypothesis to exercise the product finance invariants across many seeds.
- Keep the memory store for local development without Firebase. Use Firebase Firestore for the release. Store stream events separately and commit them with the run state in the same transaction.
- Use Next.js, React, Tailwind, Three.js, and React Three Fiber for the workspace. Use Lucide for control icons. Use ESLint to check the frontend and Playwright Core to verify the preview in an installed browser.
- Use GSAP and Lenis for the onboarding reveal and scroll motion. Disable the effects when reduced motion is enabled.
- Self-host Manrope and Instrument Serif through Fontsource. Manrope supplies the workspace and wordmark. Instrument Serif Italic gives the hero an editorial accent.
- Use the Google GenAI SDK for the World and Coach tools and structured proposals. Validate results before they affect demand or appear as cited advice.
- Self-host Noto Sans Arabic for Urdu controls. Use browser printing to export the report with the same content as its on-screen view.
- Use the Google Cloud Firestore server client with Application Default Credentials. Use Firestore transactions for run leases and ordered events.
- Load local secrets through Uvicorn's environment-file option. Use the Next.js server proxy to authenticate backend requests and preserve the event stream.
- Add `GET /runs/{id}/choices` to advertise next-day opportunities from the authoritative run state. Decisions and replays use stable scenario event identifiers so those choices can be validated against a saved run.
