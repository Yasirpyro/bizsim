# codex.md — BizSim (DevFest Pakistan 2026 Buildathon)

Read this file first. Read it again at the start of each phase.

## 0. Sources of truth

| Item | Path | Use |
|---|---|---|
| Product spec (final) | `docs/PRD.md` (BizSim PRD v3.0) | What to build. Do not change scope without orchestrator approval |
| Event rules | `docs/Buildathon_26.pdf` | Judging, deadline, submission |
| UI references | `re-designs/` | Visual and layout reference |
| This file | `codex.md` | Rules, roles, workflow |

If this file and the PRD disagree, stop and ask the orchestrator. The PRD wins on product scope. This file wins on process.

## 1. Global rules

- Write all explanations, docs, comments, and commit messages in ASD-STE100 Simplified Technical English. Use short sentences. Use active voice. Use one idea per sentence.
- Use zero fluff. No praise. No filler. No restating the task.
- For each complex flow, make an interactive HTML diagram in `docs/diagrams/*.html`. One self-contained file per diagram. Required: system architecture, simulation day loop, agent call sequence, replay branching, 3D event-to-animation map.
- Never write secrets to the repo. Use `.env.local` and `.env.example`.
- Never invent financial numbers in prompts or UI. Every number comes from the finance engine.
- Make small commits. One commit per task. Format: `type(scope): summary`.
- Run lint, typecheck, and tests before each commit. Fix failures before you continue.
- Do not add a library without a reason. Write the reason in `docs/decisions.md`.
- Do not hardcode Gemini model IDs from memory. Read current names from the official docs at build time. Store the ID in an environment variable.

## 2. Models and config

| Role | Model | Reasoning effort |
|---|---|---|
| Orchestrator | `gpt-6.2-sol` | medium |
| Subagents (4 maximum) | `gpt-6.1-sol` | medium |

`.codex/config.toml`:

```toml
model = "gpt-6.2-sol"
model_reasoning_effort = "medium"

[agents]
max_threads = 4
max_depth = 1
```

Example subagent file `.codex/agents/core-sim-dev.toml`:

```toml
name = "core-sim-dev"
description = "Builds and tests the deterministic Python finance engine, scenario configs, seeded RNG, snapshots, and stress test."
model = "gpt-6.1-sol"
model_reasoning_effort = "medium"
developer_instructions = """
Own only /backend/engine, /backend/scenarios, and their tests.
Follow codex.md and docs/PRD.md. Use STE. Report in the format of codex.md section 8.
"""
```

Make one file per subagent in section 7. Use the same `model` and `model_reasoning_effort`. Check the key names against the installed Codex version. If a key is wrong, fix it and note it in `docs/decisions.md`. Never run more than 4 subagents.

## 3. Event constraints

- Theme: "Agents of Change". Agents do the core work. An app without agents is rejected.
- Submit by Friday 4 December 2026, 11:59 PM PKT. Live judging is Sunday 6 December 2026.
- Judging: Idea and Uniqueness, End-to-End Functionality, UI/UX, Shippability (deployed, working DB and backend), Use of Agents.
- More agent types give no extra points. Keep exactly two AI agents.
- Extra awards: Best Local Solution, Best Accessibility and Inclusion.
- Google Cloud credits are compulsory. Use them for the Gemini API and Cloud Run. Keep `docs/credits-proof.md` with the redemption screenshot and a use description.
- Submission needs: name, description, GitHub link, deployed link, credits proof, demo video.

## 4. Product focus (from PRD v3.0)

- Supported models: **product-based** and **service-based**. Both are fully supported. Food-based is out of scope.
- Tune the product-based demo first (Karachi Instagram clothing brand). Tune the service-based demo second (freelance design studio).
- Share one engine core. Models differ only in configs and a few event types:
  - Product: inventory, ads → traffic → conversion, cash on delivery, returns, courier remittance delay, supplier udhaar.
  - Service: capacity hours, leads → win rate, payment terms, late client payments, scope creep and revisions.
- Both models use a seeded RNG, daily snapshots, and an append-only decision and event log.

## 5. Architecture and contracts

```
/frontend            Next.js (App Router) + TS + Tailwind + shadcn/ui + Recharts
  /scene             React Three Fiber environment (owned by scene-dev)
/backend
  /app               FastAPI routes, SSE stream, DB access
  /controller        Agent Controller
  /agents            world_agent.py, coach_agent.py, tools.py, prompts/
  /engine            deterministic finance engine, rng, snapshots, stress_test.py
  /scenarios         product.json, service.json (+ JSON schema)
  /schemas           Pydantic models (single source of truth)
  /tests
/shared              TS types generated from the OpenAPI schema
/docs                PRD.md, decisions.md, credits-proof.md, skills-map.md, design-tokens.md, assets-licenses.md, diagrams/
/re-designs          reference screenshots (read-only)
```

Contract rules:
- Pydantic models are the source of truth. Generate TypeScript types from OpenAPI. Do not write duplicate types by hand.
- The orchestrator freezes contracts at the end of Phase 0: `/backend/schemas`, the endpoint list, and the SSE event schema (PRD section 11). Subagents must not change them without an approval note from the orchestrator.
- After Phase 1, never mock the engine in agent code or UI code. Use the real engine.

Finance engine rules (PRD section 6):
- Pure Python. No AI imports in `/engine`.
- Integer PKR only.
- Profit and cash flow are separate. A credit sale or an unpaid invoice adds a receivable, not cash.
- Test these invariants every day of every run (use Hypothesis property tests):
  1. `cash = start_cash + inflows − outflows`.
  2. Inventory and capacity never go below 0.
  3. `net_profit = revenue − COGS − opex`.
  4. Receivables and payables never go below 0.
  5. Same seed and same decisions give the same final state.
- A replay with no change must reproduce the original result exactly. Test this.

Agent rules (PRD sections 5.E and 8):
- Use the Google GenAI SDK for Python directly. No agent framework.
- Use structured output and function calling.
- World Agent proposes event types and parameters. The engine converts them to money.
- Coach Agent reads data with tools. Each claim needs a day or ledger entry id. Reject uncited claims.
- Each call has an 8 s timeout, one repair retry, then a scripted fallback from the scenario config. Emit `fallback_used`.
- Keep prompts in `/backend/agents/prompts/*.md`. Version them.
- Add `backend/tests/agent_eval.py` with 10 fixed cases: schema validity, citation presence, no invented numbers.

## 6. UI and 3D rules

### 6.1 UI theme (use `re-designs/`)

1. View every image in `re-designs/` before any UI work.
2. Extract: grid, navigation, top bar, cards, radius, shadows, borders, palette, typography, spacing scale, chart style, table style, empty and loading states, icons.
3. Write the result to `docs/design-tokens.md`. Build the Tailwind theme and CSS variables from it. Theme shadcn/ui components to match.
4. Mimic the layout system and feel. Do not copy logos, brand names, exact text, or images.
5. Target a premium SaaS look: calm palette, clear hierarchy, generous spacing, subtle motion, consistent components. Support dark and light mode if the references show both.
6. Screens: landing and idea input (with demo button), clarification chat, blueprint editor, simulation workspace, replay compare, final report.
7. Simulation workspace layout: top bar (day, cash, score), center 3D environment, right panel (Ledger and Agent Log tabs), bottom timeline with decision markers, decision cards.
8. After each major screen, take Playwright screenshots at 1440 px and 390 px. Compare with the references. Fix gaps in spacing, color, and hierarchy.
9. Support English and Urdu (RTL). Meet WCAG 2.2 AA on the main flow. Support `prefers-reduced-motion`.

### 6.2 3D business environment

Build a looping, inspectable cutaway of the business. It is not a walking-people scene. It is an inside view with one workspace per agent.

Stack: `three`, `@react-three/fiber`, `@react-three/drei`. Lazy-load the scene. Show a loading state.

**Areas (one building)**

| Area | Owner | Contents (driven by real data) |
|---|---|---|
| Ledger Room | Munshi (engine) | Ledger desk with bahi-khata, cash box, wall display with live cash, receivables and payables trays, receipt shelf |
| Market Room | World Agent | Market map board, event calendar, phone, pinned supplier or client cards, door to the business floor. Character changes outfit by role (supplier, customer, client, landlord) |
| Mentor Office | Coach Agent | Whiteboard with live charts, risk board, bookshelf, chai, pinned citation notes |
| Business Floor | The business | Product model: stock shelves, packing table, parcel stack, rider pickup. Service model: studio desks, client pipeline kanban board, invoice tray. Props swap per model. Shelf stock level and parcel count match engine data |

**Loops**
- Ambient loops always run: typing, writing, pointing, sorting, chai steam, a clock tied to the simulation day.
- Auto-tour camera loop: a smooth keyframed path, about 40 s per loop: overview → Ledger Room → Market Room → Mentor Office → Business Floor → overview.
- Pause the tour on hover, drag, or click. Resume after 10 s without input. Add a "Tour" toggle.
- With `prefers-reduced-motion`: no auto tour. Show a static overview with a button for each area.

**Inspect mode**
- Click an area or its button to move the camera inside it.
- Hover an object to show a tooltip with its real value.
- Show a side panel with the area data as text (ledger lines, agent messages, citations).

**Event-to-animation map (real events only)**

| Stream event | Animation |
|---|---|
| `agent_call_started` | Agent looks up, thinking icon, packet leaves the central Controller hub through a pipe |
| `tool_called` | Packet labelled with the tool name moves between rooms |
| `agent_message` | Speech bubble with a short summary. Full text in the side panel |
| `engine_applied` | Munshi writes in the ledger. Wall display updates |
| `day_advanced` | Clock and lighting step forward. Business floor props update |
| `validation_result` (fail) | Red tag. Munshi shakes his head |
| `fallback_used` | Small "fallback" tag above the agent |

Do not play fake agent activity. Ambient loops must stay subtle.

**Style and performance**
- Stylized-realistic: warm PBR lighting, soft shadows, day and night tied to the simulation day, event lighting (for example, dim lights in load-shedding).
- Prefer CC0 glTF assets (for example Kenney, Quaternius). If the network blocks downloads, build low-poly props and people in code. Log each asset source in `docs/assets-licenses.md`. Do not use assets with unclear licenses.
- Compress models (Draco or Meshopt). Keep total scene size under 8 MB.
- Target 60 fps on desktop and 30 fps on mid phones. Use instancing, baked-style shadows, and a capped pixel ratio.
- Lite 2D view: static illustrated avatars and the same event stream. Load it if WebGL fails. Add a user toggle.
- Everything shown in 3D must also exist as text.
- Build in this order: static four-area scene → ambient loops → tour camera → inspect mode → event animations → polish. Stop at the first level that is stable if time runs short.

## 7. Skills usage

At the start of Phase 0, list the skill folders in the repo and in the user directory. Write a map to `docs/skills-map.md`. Before each task, read the `SKILL.md` of each matching skill. If a skill is missing, continue without it and note it.

| Use case | Skill (if present) |
|---|---|
| All UI work, components, layout, polish | `frontend-design` |
| Failing tests, stack traces, debugging | `error-diagnosis` |
| Final report PDF export | `pdf` |
| README | `crafting-effective-readmes` |
| Landing page copy, demo button text, report wording | `copywriting` |
| Logo and favicon | `svg-logo-designer` or `logo-creator` |
| OG image, thumbnails, submission graphics | `graphic-designer` |
| Pitch deck for live judging | `presentation-architect` (script), `pptx` or a slides skill (file) |
| Demo video edit and encode | `video-editor` |
| Missing skill needs | `skill-creator` |

## 8. Orchestrator and subagents

### Orchestrator (`gpt-6.2-sol`, medium)
1. Plan phases. Freeze contracts. Assign tasks. Resolve conflicts.
2. Give each subagent a task brief: goal, owned paths, inputs, acceptance tests, deadline.
3. Merge work. Run the full test suite. Update `docs/progress.md` after each task.
4. Own QA, release, and docs: end-to-end Playwright test of the demo path, accessibility pass, README, diagrams, credits proof, deploy checks, pitch script, submission checklist. Use the matching skills.
5. Enforce the cut order from PRD section 14.

### Subagents (`gpt-6.1-sol`, medium) — 4 maximum

| Subagent | Role | Owns | Skills |
|---|---|---|---|
| `core-sim-dev` | Deterministic finance engine, product and service scenario configs, seeded RNG, snapshots, replay logic, stress test, Viability Score, property tests | `/backend/engine`, `/backend/scenarios`, engine tests | `error-diagnosis` |
| `agent-api-dev` | World and Coach agents, tools, prompts, Agent Controller, validators, fallbacks, agent eval, FastAPI routes, SSE stream, Firebase Firestore, Dockerfile, Cloud Run deploy, generated TS types | `/backend/agents`, `/backend/controller`, `/backend/app`, `/backend/schemas` (after freeze: by approval only), `/shared` | `error-diagnosis` |
| `frontend-dev` | Next.js app, all screens except the 3D scene, design tokens from `re-designs/`, ledger, timeline, decision cards, Agent Log, replay compare, report and PDF export, i18n and RTL, accessibility, Vercel deploy, Playwright screenshot checks against references | `/frontend` (except `/frontend/scene`), `/docs/design-tokens.md` | `frontend-design`, `copywriting`, `pdf` |
| `scene-dev` | 3D environment: four areas, ambient loops, auto-tour camera, inspect mode, event-to-animation map, Lite 2D view, asset pipeline | `/frontend/scene`, `/docs/assets-licenses.md` | `frontend-design` |

Rules for subagents:
- Edit only owned paths. Ask the orchestrator for any other change.
- Do not change frozen contracts.
- Write tests for your own code. Do not hand off untested code.
- Finish each task with this report (max 15 lines):

```
TASK: <id>
DONE: <list>
FILES: <paths>
TESTS: <pass/fail + count>
BLOCKERS: <list or none>
NEXT: <one line>
```

## 9. Schedule and cut line

Today is Wednesday 2 December 2026. Submit by Friday 4 December, 11:59 PM PKT. Aim to submit by Friday 6 PM.

| Phase | When | Goal | Exit check |
|---|---|---|---|
| 0 Foundation | Wed, first 3 h | Repo, contracts frozen, design tokens, diagrams, credits redeemed, database project, skills map | Contracts committed. `docs/credits-proof.md` started |
| 1 Core | Wed | Engine + product config + seeded runs + snapshots + API skeleton + UI shell in new theme + static 3D scene | Invariants pass. A run completes 30 days via API with scripted events |
| 2 Agents and UI | Thu | World and Coach agents with tools, SSE, simulation workspace, ledger, timeline, 3D ambient loops and tour, service config | End-to-end run with real Gemini and with fallback, for both models |
| 3 Differentiators | Thu night | Replay compare, stress test, Viability Score, report, Urdu toggle, demo mode, 3D inspect mode and event animations | Replay no-change test is exact |
| 4 Ship | Fri | Deploy (Vercel + Cloud Run), polish, accessibility pass, README, demo video, submission form | Deployed link works from a clean browser. Submit before 6 PM |

Cut order (PRD section 14): share links, then Urdu RTL polish, then day-night and event lighting, then service-based event variety.
Never cut: invariants, replay, fallback, deployment, credits proof, demo mode, Lite 2D view.
Feature freeze: Friday 12:00 PM PKT. After that, fix bugs only.

## 10. Definition of done

- [ ] Both demo businesses (clothing brand, design studio) run 30 days from the deployed link with no manual steps.
- [ ] Custom product and service ideas produce a valid blueprint. Unsupported ideas are rejected with a reason.
- [ ] Invariant tests pass. A replay with no change gives identical results.
- [ ] Both agents use tools. Coach claims have citations. Fallback works when Gemini fails.
- [ ] 3D environment loops, can be inspected, and shows real agent activity. Lite 2D view works.
- [ ] Replay compare shows cash, revenue, expenses, profit, inventory or capacity, receivables, debt side by side.
- [ ] Final report shows score, stress test, risks, lessons. PDF export works.
- [ ] UI matches the reference style. Screenshots checked at desktop and mobile widths.
- [ ] Accessibility checks pass on the main flow.
- [ ] Deployed: Vercel (frontend), Cloud Run (backend), Firebase Firestore (database).
- [ ] `docs/credits-proof.md` has the screenshot and the use description.
- [ ] README has setup, architecture, diagrams, and limits.
- [ ] Demo video (max 3 min) recorded. GitHub repo link ready.
- [ ] Submission form sent before the deadline.

## 11. Demo script target (3 minutes)

1. 0:00 Problem: people risk savings on untested ideas.
2. 0:20 Type a clothing-brand idea in Roman Urdu. Show clarification and blueprint.
3. 0:50 Start the run. Show the 3D environment tour and the Agent Log with real calls.
4. 1:30 Show a mistake (too much stock before a slow week, or heavy cash-on-delivery returns). Open the Ledger Room. Show the Mentor's cited explanation.
5. 2:00 Replay from that decision. Show the side-by-side result.
6. 2:30 Show the Viability Score and the 200-run stress test. Show the service-based demo for 10 seconds.
7. 2:50 Close: agents plan and explain. The engine stays deterministic and trusted.
