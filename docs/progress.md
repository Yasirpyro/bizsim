# Progress

## Phase 0

- Reviewed the product spec, project guide, design references, and Buildathon rules.
- Defined Pydantic models, HTTP route signatures, and SSE payloads.
- Added design tokens, the skills inventory, and five interactive flow diagrams.
- Started the credits proof record. Credit redemption, usage proof, and database provisioning are pending.

The source files use their existing workspace names. The event brief is `docs/Buildathon'26.pdf`, the product spec is `docs/PRD (5).md`, the project guide is `codex (1).md`, and the images are in `ref-designs/`.

## Phase 1

- Added a seeded product engine with scripted demand and courier events.
- Added in-memory run storage and a 30-day API loop.
- Built a responsive workspace with a live ledger, past snapshots, a paid ads decision, and a four-room cutaway. The Lite view uses the same run state.
- The product preview supports the clothing preset. Service simulation, Gemini calls, live SSE, persistent storage, and replay are pending.

## Phase 2 preview

- Added onboarding, idea clarification, the BizSim identity, and an architectural hero.
- Added continuous 3D motion, tour controls, timer-driven days, and a live ledger and agent stream.
- Added the freelance design studio and Gemini integration with scripted fallback.
- Live Gemini verification requires an API key. Persistent storage and replay are pending.

## Phase 3

- Added decision replay and side-by-side comparison. A replay keeps its original run and tags market inputs after the branch changes.
- Added the 200-seed stress test, a five-part viability score, cited report summaries, and PDF printing.
- Added Urdu controls and right-to-left layout, a high-spend demo option, clickable 3D rooms, and animation for recorded agent calls.
- Live Gemini and the hosted database still require configured services.

## Phase 4

- Selected Firebase Cloud Firestore for persistence. Added transactional storage for blueprints, runs, replay branches, and event cursors.
- Added resume on reload, server-side proxy credentials, health checks, and Cloud Run and Vercel configuration.
- Kept the local Gemini key in the ignored environment file. Keep the example file empty.
- Verified run recovery across two Firestore clients in the Firebase emulator. Verified a live Gemini checkpoint for both agents, including the world-state and ledger tools.
- The hosted release still needs a selected Firebase project, authorized cloud accounts, and credit proof.

## Local release candidate

- Added **Try your idea** with product and service templates, clarification, an editable blueprint, and a validated day-zero run.
- Added the product and service decision controls, including returns, client enquiries, overdue payments, revisions, and current market responses. Replay can edit the recorded action.
- Localized ledger entries and agent and report summaries in Urdu. Preserved anonymous run recovery and the Lite view.
- Verified both 30-day demos against the Firebase emulator, desktop and mobile replay, and the printed viability report. The browser accessibility audit reported no automated violations in the ten tested states. The workspace fits widths down to 320px.
- Verified live Gemini tool calls and the scripted fallback. The World Agent timed out on one service checkpoint, and the simulation continued with the fallback.
- Hosting, hosted smoke testing, credits proof, and submission are release tasks. Record the demo after the hosted build has been tested.

## P0 improvement brief

```text
TASK: C0
DONE: Define and freeze the P0 models and stream events. Regenerate OpenAPI and TypeScript.
FILES: backend/schemas/models.py, backend/schemas/stream.py, backend/app/main.py, backend/agents/controller.py, backend/tests/test_contract.py, frontend/app/workspace.tsx, shared/openapi.json, shared/api.d.ts, docs/api-contract.md
TESTS: 18 passed, 1 emulator test skipped. Backend and frontend static checks passed.
METRICS: All 7 requested models and all 3 new stream events appear in OpenAPI.
BLOCKERS: None.
NEXT: Start T1, T2, T6, and T8 in parallel.
```

```text
TASK: T1
DONE: Add the owner draw, itemized costs, staged service sales, project capacity, payment risks, and product delivery costs. Save editable assumptions. Preserve earlier runs.
FILES: backend/engine/economics.py, backend/engine/product.py, backend/engine/service.py, backend/scenarios/, backend/tests/test_economics.py, frontend/app/blueprint-editor.tsx, docs/calibration.md
TESTS: 6 economics tests passed. The 390px and 1440px blueprint checks passed.
METRICS: Baseline margin −0.13%. Profit chance 40%. Payback day 25. Owner draw PKR 40,000.
BLOCKERS: None.
NEXT: Verify T2 and the remaining Wave 1 tasks.
```

```text
TASK: T2
DONE: Add weighted scoring, sustained payback, a 200-run stress test, a 10-bin histogram, and a cache.
FILES: backend/app/assessment.py, backend/engine/risk.py, backend/tests/test_archetypes.py, docs/calibration.md
TESTS: 7 archetype and stress tests passed. Replay and finance invariants passed.
METRICS: Scores 10–58. Spread 48 points. Cold stress runs 0.73–1.34 s. No archetype repaid its costs on day 1.
BLOCKERS: None.
NEXT: Keep the first report API compatible until T7.
```

```text
TASK: T8
DONE: Export saved events in order. Use the same stream in the activity list, 3D scene, and Lite view. Add event animations and show late reviews.
FILES: backend/app/log_export.py, backend/app/main.py, backend/tests/test_log_export.py, frontend/app/workspace.tsx, frontend/app/simulation-urdu.ts, frontend/scene/, shared/, docs/api-contract.md, docs/assets-licenses.md
TESTS: 1 export test passed. Browser checks passed for the 3D overlay, Lite view, and 30-day download.
METRICS: The run exported 79 ordered events with 30 engine_applied and 30 day_advanced records. The fixture covers all 11 event types.
BLOCKERS: None.
NEXT: Use the new decision and report events in their respective waves.
```

```text
TASK: T6
DONE: Measure three Gemini configurations and select the fastest. Add nonblocking forecasts, late SSE results, two-model retry, connection reuse, and invocation metrics.
FILES: backend/agents/, backend/app/main.py, backend/tests/test_agent_latency.py, scripts/, .env.example, docs/decisions.md, docs/release.md
TESTS: 5 agent tests passed. The three-run live reliability check failed.
METRICS: Full-run p95 values 4.44 s, 6.02 s, and 6.00 s. Timeouts 9/51. World live 17/21. Coach live 16/21. Maximum engine-only local HTTP time 154 ms.
BLOCKERS: Cloud Run rejected the minimum-instance and CPU update because billing is disabled. The live Gemini results miss the latency, timeout, and live-rate targets.
NEXT: Restore billing, apply the Cloud Run settings, and rerun the three-run acceptance check before Wave 2.
```

```text
TASK: T6 hosted acceptance
DONE: Deploy the tagged Cloud Run candidate with Vertex AI, one warm instance, CPU boost, and request-based CPU. Use read-only Firestore snapshots and publish each agent result in one transaction. Complete three 30-day hosted runs.
FILES: .env.example, backend/agents/, backend/app/firestore_runs.py, backend/app/product_runs.py, backend/tests/test_agent_latency.py, backend/tests/test_firestore.py, scripts/agent_run_probe.py, scripts/hosted_agent_probe.py, docs/decisions.md, docs/release.md
TESTS: Pass. 40 backend tests with the Firestore emulator. Ruff, mypy, frontend lint, and contract and TypeScript checks passed. All three hosted runs completed every scheduled checkpoint and met the aggregate thresholds.
METRICS: 1,516 ms Gemini p95 across 42 attempts. 1 timeout (2.38%). World 20/21 live (95.24%). Coach 21/21 live (100%). Maximum engine-only HTTP time 1,328 ms. Run 3 p95 was 6,002 ms due to the single timeout.
BLOCKERS: None for the Wave 1 acceptance check.
NEXT: Add the World event deck, decision cards, verified Coach reviews, and idea-specific assumptions in Wave 2.
```

```text
TASK: T3
DONE: Persist a validated event deck per seed and model. Generate eight decision cards with engine previews. Pause for manual answers, support automatic defaults, and replay any applied card.
FILES: backend/agents/world_deck.py, backend/engine/decision_events.py, backend/app/product_runs.py, backend/app/firestore_runs.py, backend/app/replay.py, frontend/app/market-decision.tsx, frontend/app/workspace.tsx, frontend/app/run-review.tsx
TESTS: Pass. Both local models passed the same-seed default and replay test. The hosted probe completed three 30-day runs and replayed eight of eight cards.
METRICS: Eight cards per hosted run, with a minimum of three adverse events enforced by deck validation. Manual and automatic defaults matched the final position exactly.
BLOCKERS: None for card simulation and replay. Browser smoke verification is separate.
NEXT: Use the saved cards in Report v2.
```

```text
TASK: T4
DONE: Schedule weekly debriefs and decision reviews. Verify every cited metric against tool output and compute alternatives by deterministic replay.
FILES: backend/agents/coach_claims.py, backend/agents/coach_review.py, backend/agents/coach_tools.py, backend/app/alternatives.py, backend/tests/agent_eval.py, scripts/wave2_probe.py
TESTS: Pass. 15 evaluation cases and three hosted runs.
METRICS: The first sample passed 35/36 reviews without fallback and recorded 4 timeouts in 29 model attempts at 6,004 ms p95. The fresh-seed rerun passed 36/36 reviews without fallback with 22 live and 14 cached results. All 36 claims matched exact tool values. It recorded zero timeouts in 24 model attempts at 1,958 ms p95. The slowest advance took 1,430 ms.
BLOCKERS: None for the T4 acceptance checks. The candidate remains on a test URL.
NEXT: Reuse the claim validator for the Report v2 narrative.
```

```text
TASK: T5
DONE: Add profile-specific inputs, editable ranges, confirmation checks, and an assumptions section that labels default estimates.
FILES: backend/app/ideas.py, backend/engine/idea_assumptions.py, backend/scenarios/idea_profiles.py, backend/app/assessment.py, frontend/app/assumption-fields.tsx, frontend/app/blueprint-editor.tsx
TESTS: Pass. The same-seed comparison rejected unconfirmed drafts and ran both confirmed custom ideas for 30 days.
METRICS: At PKR 100,000 capital, healthcare automation earned PKR 60,000 with PKR 114,340 operating costs. Branding design earned PKR 16,000 with PKR 67,284 operating costs.
BLOCKERS: None for the backend checks.
NEXT: Carry the applied assumptions and default labels into Report v2.
```

```text
TASK: T7
DONE: Add a deterministic verdict, ranked replays, sensitivity, verified narrative, background generation, and Firebase share and PDF links.
FILES: backend/app/report_*.py, backend/agents/report_narrative.py, frontend/app/report-v2.tsx, frontend/app/run-review.tsx, scripts/report_probe.py
TESTS: Pass. Hosted product and service reports opened in clean English desktop and Urdu mobile browser sessions. PDF, clipboard sharing, histogram, and replay passed.
METRICS: Cached reports 783 ms and 753 ms. Shared HTML 702 ms and 789 ms. The local clothing mistake replay improved the score by 19 points from 51 to 70.
BLOCKERS: None for the Report v2 acceptance checks.
NEXT: Finalize and verify the release demo paths and recorded fallback.
```
