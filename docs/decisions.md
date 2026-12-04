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

On the second full-run measurement, after connection reuse, the per-run p95 results were 4,438 ms, 6,016 ms, and 6,000 ms. Nine of 51 attempts timed out. The World Agent passed 17 of 21 live calls. The Coach passed 16 of 21. The engine and event export tests passed. The Cloud Run API rejected the service settings update because project billing was disabled.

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
