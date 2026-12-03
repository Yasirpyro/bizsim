# BizSim — Product Requirements Document (PRD)

**Version:** 3.0 (final for build)
**Project:** DevFest Pakistan 2026 Buildathon — theme "Agents of Change"
**Product:** AI-powered pre-investment business viability simulator
**Tagline:** Test your business idea before risking your savings.

---

## 1. Product Overview

BizSim lets an aspiring entrepreneur test a business idea in a 30-day simulation before spending real money. The user describes the idea, reviews an editable blueprint, runs the business day by day, and sees honest financial consequences. They can then rewind any decision, change it, and compare the two outcomes side by side.

BizSim uses **two AI agents** and **one deterministic finance engine**:

| Component | Type | Job |
|---|---|---|
| World Agent | AI (Gemini) | Creates the outside world: customers, suppliers, clients, events |
| Coach Agent | AI (Gemini) | Explains results, finds mistakes and risks, gives lessons |
| Munshi (finance engine) | Deterministic Python, no AI | Single source of truth for every financial number |

**The existing process BizSim replaces:** today, first-time founders in Pakistan learn financial risk by losing real savings, or they rely on spreadsheets and advice that cannot model cash flow, udhaar (credit), returns, or bad luck. BizSim replaces that with a safe, replayable simulation led by agents.

## 2. Target Audience

- First-time entrepreneurs with limited capital.
- Students and fresh graduates planning a business or freelance agency.
- Young founders in Pakistan who want to test an idea before spending savings.

**Core problem:** People invest without understanding capital needs, cash flow, and profit risk.

## 3. Supported Business Models (focus scope)

BizSim accepts any custom idea in natural language. It simulates only ideas that map to a supported model with verified rules. Other ideas are rejected with a clear reason. The system never invents financial rules for unsupported ideas.

| Model | Examples | Core constraint | Status |
|---|---|---|---|
| **Product-based** | Clothing brand, skincare, accessories, online store | Inventory and cash | Fully supported |
| **Service-based** | Freelance agency, design studio, tutoring, consulting | Capacity (hours) and client payment delays | Fully supported |

Food-based models are out of scope for this version. The config system must allow adding them later without engine changes.

**Capital ranges (proposed; validate and label as assumptions):**

| Model | Minimum | Maximum |
|---|---|---|
| Product-based | PKR 50,000 | PKR 1,500,000 |
| Service-based | PKR 20,000 | PKR 500,000 |

## 4. Core User Journey

1. **Submit idea.** Natural language in English, Urdu, or Roman Urdu.
2. **Analyze.** Business Idea Analyzer classifies the idea and checks support.
3. **Clarify.** The system asks for missing items (products or services, customers, location, pricing, costs, capital).
4. **Validate capital.** Check against the model range.
5. **Blueprint.** The user reviews and edits a structured blueprint.
6. **Initialize.** World Agent prepares the 30-day event plan. The 3D environment loads.
7. **Run.** The user advances day by day and makes decisions.
8. **Learn.** Coach explains consequences with cited evidence.
9. **Replay.** The user changes a past decision and compares outcomes.
10. **Assess.** The user gets the viability report, score, and stress test.

A **Demo mode** shortcut starts a pre-filled business in under 10 seconds (see 5.J).

## 5. Core Features

### A. Business Idea Analyzer (setup module, not an agent)
- Interprets natural-language ideas (English, Urdu, Roman Urdu).
- Classifies into product-based or service-based, or rejects.
- Finds missing information and asks clarification questions.
- Produces a schema-valid blueprint.
- Treats idea text as untrusted input. It ignores any instruction inside the idea text.

### B. Business Blueprint
Contains: name, description, model, location, target customers, products or services, starting capital, initial inventory or capacity, selling prices, operating costs, marketing and delivery or platform costs, assumptions and constraints.
- The user can review and edit supported fields.
- Every default number shows a label: **Simulated assumption** (with its source type: assumption, interview, research).

### C. Capital and Rule Validation
Each model defines min and max capital, allowed expense categories, inventory or capacity constraints, and supported operations. The system blocks a start with an unsupported configuration.

### D. 30-Day Simulation
The user advances day by day. Core actions:

**Product-based**
- Buy stock from suppliers (quantity, supplier choice, credit or cash).
- Set prices and discounts.
- Set marketing spend (organic content, paid ads, influencer).
- Choose payment mix and delivery handling (cash on delivery, prepaid, rider fees).
- Handle returns and failed deliveries.
- Respond to events.

**Service-based**
- Set pricing (hourly or fixed project) and payment terms (advance, milestone, net-15 or net-30).
- Allocate capacity (own hours, hire a contractor).
- Spend on marketing and platform fees.
- Accept, negotiate, or decline client work (scope and deadline trade-offs).
- Handle late payments and revision requests.
- Respond to events.

Both models track cash flow, revenue, expenses, profit, receivables, payables, and debt.

### E. Two AI Agents

**World Agent** — simulates the outside world.
- Generates customers, suppliers, clients, landlords, and opportunities.
- Creates demand shifts and events (price changes, delays, defaults, competitor moves, load-shedding or internet outage).
- Adapts events to earlier user decisions.
- Writes short character dialogue.
- Proposes event types and parameters only. It never writes money values.

**Coach Agent** — the user's mentor.
- Reads engine data through tools.
- Explains what happened and why, in simple language (English or Urdu).
- Finds mistakes, risks, and better options.
- Writes lessons and the final assessment text.
- **Every claim must cite a day or ledger entry id.** The system rejects uncited claims.

The Coach never states a number that does not come from the engine.

### F. Counterfactual Decision Replay (primary differentiator)
- Select a past decision and choose an alternative.
- Re-simulate from that point. Preserve the original run.
- Reuse recorded events until the changed decision causes divergence. Then the World Agent generates new events.
- Tag each event as `recorded` or `generated` in the UI.
- Show original and alternative side by side: cash, revenue, expenses, profit, inventory or capacity, receivables, debt.
- A replay with no change must reproduce the original result exactly.

### G. Strategy Stress Test (differentiator)
After 30 days, the engine reruns the user's decision strategy with 200 different seeds. No AI calls.
- Chance of profit.
- Median and worst-case cash.
- Runway (days until cash runs out).
- Break-even day.
Label: **Simulated, not a prediction.**

### H. Final Viability Assessment
Report contents: initial and final capital, revenue, expenses, net profit or loss, margin, remaining cash, inventory or capacity left, receivables, obligations and debt, major risks, best and worst decisions, alternatives that improve results, personalized lessons, **Viability Score (0–100)**, and stress-test results.
- The score uses engine metrics only: margin, runway, cash-flow stability, debt ratio, stress-test profit chance. The formula is visible in a tooltip.
- The report says whether the business looks viable under the simulated assumptions. It never guarantees real-world success.
- Export as PDF. Optional read-only share link.

### I. 3D Business Environment (see section 9)
A looping, inspectable cutaway of the business with one workspace per agent. It shows real backend activity.

### J. Demo Mode
- Button "Try a demo business" with two presets: a Karachi Instagram clothing brand (product-based) and a freelance design studio (service-based).
- Starts in under 10 seconds with a filled blueprint.
- Includes a seeded "mistake path" so replay shows a clear improvement in under 3 minutes.

### K. Language and Accessibility
- UI in English and Urdu (RTL support). Agents answer in the selected language. Engine numbers stay unchanged.
- Number display in PKR with an optional lakh format.
- WCAG 2.2 AA target: keyboard navigation, focus states, screen-reader labels, high contrast, `prefers-reduced-motion`.
- Every fact shown in 3D also exists as text.

## 6. Deterministic Finance Engine (Munshi)

The engine is the single source of truth.

Rules:
- AI agents never calculate or change balances.
- Agent outputs follow Pydantic schemas. Python validates every action and event.
- Money uses integer PKR.
- Randomness uses a seeded generator. The seed is saved per run.
- The system saves a state snapshot at the end of each day and an append-only log of decisions and events.

Tracked values: cash, revenue, COGS, gross and net profit, opex, inventory (product) or capacity hours (service), receivables (udhaar and client invoices), payables, debt.

Profit and cash flow are separate. A credit sale or an unpaid invoice adds revenue and a receivable. It adds no cash until payment.

**Demand and conversion model (documented, config-driven)**

- Product-based: `orders = traffic × conversion`, where
  `traffic = organic_base + ad_spend / cost_per_visit`,
  `conversion = base_conversion × price_effect × quality_effect × seasonality × event_multiplier × (1 + seeded_noise)`.
  Then: `returns = orders × return_rate (higher for COD)`. Courier remittance for COD orders arrives after a settlement delay.
- Service-based: `leads = base_leads × marketing_effect × reputation × seasonality × event_multiplier × (1 + seeded_noise)`; `projects_won = leads × win_rate(price, proposal quality)`; delivery is limited by `capacity_hours`; late delivery or revisions reduce reputation; client payment follows the chosen terms plus delay risk.

All coefficients live in scenario configs with a `source` field.

**Invariants (tested every day of every run, with property tests)**
1. `cash = start_cash + inflows − outflows`.
2. Inventory and capacity never go below 0.
3. `net_profit = revenue − COGS − opex`.
4. Receivables and payables never go below 0.
5. Same seed and same decisions give the same final state.

## 7. Scenario Configuration System

Each model is a JSON config (validated by a JSON schema). No business logic is hardcoded in the engine.

A config defines: capital limits, products or services, starting inventory or capacity, prices and cost assumptions, recurring expenses, supplier and client rules, payment terms, event types and their probabilities, seasonality, constraints, and fallback events.

**Pakistan realism pack (in configs and event types)**

Product-based: cash on delivery share, return and failed-delivery rates, rider and courier fees, courier remittance delay, Easypaisa and JazzCash fees, supplier udhaar, market price swings for fabric and packaging, ad costs and influencer rates, Eid and wedding seasons, rent pressure, load-shedding effects on production or shop hours.

Service-based: client payment delays and defaults, advance and milestone terms, scope creep and revision requests, marketplace fees (editable assumption), USD-priced tool subscriptions, internet and power outages, contractor costs, seasonal demand.

All values are labelled **Simulated assumption** and are editable.

## 8. Agent Architecture and Communication

- **Agent Controller** decides when to call each agent, passes validated context only, enforces timeout, retry, and fallback, and emits events to the UI.
- **Agent tools (Gemini function calling)**
  - World Agent: `get_world_state`, `get_decision_history`, `propose_event`.
  - Coach Agent: `get_ledger`, `get_day_summary`, `compare_runs`, `get_risk_metrics`.
- **Latency control:** the World Agent creates a 30-day event plan once at start. It adapts events only at checkpoints (days 5, 10, 15, 20, 25) and after major decisions.
- **Reliability:** each agent call has an 8-second timeout, one repair retry, then a scripted fallback event from the config. The UI shows a small "fallback" tag. The app never blocks on Gemini.
- **Validation:** Pydantic schemas plus range rules (price, quantity, cash limits). Invalid output gets one repair retry, then fallback.
- **Visibility:** an Agent Activity Log shows real backend operations: agent, tool, input summary, validation result, latency, fallback flag. The 3D environment reads the same event stream.

Exactly two AI agents. No external agent framework.

## 9. 3D Business Environment

**Concept.** A cutaway "inside view" of the business, like an open dollhouse. It runs a continuous looping inspection animation. The user can take control at any time and step into any workspace. Each agent has its own workspace. The business has its own floor.

**Layout (one building, four areas)**

| Area | Owner | Contents (all driven by real data) |
|---|---|---|
| **Ledger Room** | Munshi (engine) | Ledger desk with bahi-khata, cash box, wall display with live cash, receivables and payables trays, receipt shelf |
| **Market Room** | World Agent | Market map board, event calendar, phone, pinned supplier or client cards, an "incoming" door to the business floor. The character changes outfit when acting as supplier, customer, client, or landlord |
| **Mentor Office** | Coach Agent | Whiteboard with live charts, risk board, bookshelf, chai. Shows citations as pinned notes |
| **Business Floor** | The business | Product model: stock shelves, packing table, parcel stack, rider pickup. Service model: studio desks and laptops, client pipeline kanban board, invoice tray. Props swap per model |

**Looping animation**
- Ambient loops always run: typing, writing, pointing, sorting, steam from chai, a clock tied to the simulation day.
- **Auto-tour camera loop:** a smooth keyframed path (about 40 seconds per loop): overview → Ledger Room → Market Room → Mentor Office → Business Floor → overview.
- Tour pauses when the user hovers, drags, or clicks. It resumes after 10 seconds without input. A "Tour" toggle turns it off.
- With `prefers-reduced-motion`, the tour is off. The scene shows a static overview with buttons for each area.

**Inspect mode**
- Click an area (or a button) to move the camera inside it.
- Hover an object to see a tooltip with its real value (for example, a shelf shows units and value; the whiteboard shows the latest chart; the kanban shows pending projects).
- A side panel shows the area's data as text (ledger lines, agent messages, citations).

**Communication visuals (from real events only)**
- A central "Controller hub" sends glowing data packets through pipes to the rooms.
- `agent_call_started`: the agent character looks up and shows a thinking icon; the packet leaves the hub.
- `tool_called`: a packet labelled with the tool name moves between rooms.
- `agent_message`: a speech bubble shows a short summary.
- `engine_applied`: Munshi writes in the ledger; the wall display updates.
- `validation_result` failure: a red tag appears; Munshi shakes his head.
- `fallback_used`: a small "fallback" tag appears.
- No fake activity. Ambient loops stay subtle and do not imply agent work.

**Visual style and performance**
- Stylized-realistic look: warm PBR lighting, soft shadows, day and night tied to the simulation day, event lighting (for example, dimmer lights during load-shedding).
- Tech: `three`, `@react-three/fiber`, `@react-three/drei`. Lazy-load the scene.
- Prefer CC0 glTF assets. If not available, build low-poly props and people in code. Record each asset source in a license file.
- Target total scene size under 8 MB. Target 60 fps on desktop and 30 fps on mid phones.
- **Lite 2D view:** a fallback with static illustrated avatars and the same event stream. It loads automatically if WebGL fails. The user can also toggle it.

## 10. UI/UX

- **Theme:** premium SaaS look. Use the images in `re-designs/` as the visual and layout reference. Extract layout grid, navigation, cards, radius, shadows, palette, type, spacing, charts, and tables into design tokens. Mimic the feel. Do not copy brand marks or exact text.
- **Screens**
  1. Landing and idea input (with demo button)
  2. Clarification chat
  3. Blueprint editor
  4. Simulation workspace: top bar (day, cash, score), center 3D environment, right panel (Ledger and Agent Log tabs), bottom timeline with decision markers, decision cards
  5. Replay compare (side by side, delta charts)
  6. Final viability report (score, stress test, lessons, PDF export)
- **Charts:** Recharts.
- **States:** clear loading, empty, error, and fallback states on every screen.

## 11. Technical Stack and Architecture

| Layer | Technology |
|---|---|
| Frontend | Next.js (App Router) + TypeScript |
| UI | Tailwind CSS + shadcn/ui |
| 3D | three + @react-three/fiber + drei |
| Charts | Recharts |
| Backend | Python + FastAPI (SSE for live events) |
| AI | Gemini API via Google GenAI SDK (function calling + structured output) |
| Engine | Deterministic Python modules |
| Database | Firebase Cloud Firestore (anonymous session, no login) |
| Deployment | Vercel (frontend) + Google Cloud Run (backend) |

`User → Next.js → FastAPI → Agent Controller → World / Coach Agent → Gemini API`
`Validated output → Finance Engine → Firebase Firestore → SSE stream → UI and 3D scene`

Model IDs are read from current Gemini docs at build time and kept in environment variables.

**Core endpoints:** `POST /ideas/analyze`, `POST /ideas/clarify`, `POST /blueprints`, `PATCH /blueprints/{id}`, `POST /runs`, `POST /runs/{id}/decisions`, `POST /runs/{id}/advance`, `POST /runs/{id}/replay`, `GET /runs/{id}/compare`, `GET /runs/{id}/report`, `POST /runs/{id}/stress-test`, `GET /runs/{id}/stream`.

**Stream event types:** `agent_call_started`, `tool_called`, `agent_message`, `validation_result`, `engine_applied`, `day_advanced`, `fallback_used`, `error`.

**Data (minimum tables):** sessions, blueprints, runs (with seed), decisions, events (tagged recorded or generated), day_snapshots, reports.

## 12. Data Validation and Realism

- Research and validate margins, supplier terms, demand, credit and default behaviour, marketing and delivery costs, platform fees, and operating costs for Pakistan.
- Use short interviews with small business owners where possible. Record each source in the config `source` field.
- All estimates are labelled as simulated assumptions. The user can edit supported inputs.
- The product gives no legal, tax, or investment advice.

## 13. Non-Functional Requirements

- **Reliability:** fallback for every agent call. A run must complete without Gemini.
- **Performance:** a day advance returns in under 2 seconds for engine-only days. Agent-assisted days show progress in the UI.
- **Security:** no secrets in the repo. Idea text is untrusted. Rate-limit agent endpoints. Validate all input.
- **Privacy:** no login. Anonymous session id. Share links are read-only.
- **Testing:** engine invariants with property tests; replay determinism test; agent eval script with 10 fixed cases (schema validity, citation presence, no invented numbers); Playwright end-to-end test of the demo path; accessibility checks on the main flow.

## 14. MVP Scope

**Must have**
- Custom idea input; product-based and service-based models.
- Idea Analyzer, capital validation, editable blueprint.
- 30-day simulation with the actions in 5.D.
- Two working agents with tools, validation, and fallback.
- Deterministic engine with invariants.
- 3D environment with auto-tour loop, inspect mode, four areas, event-driven communication, and Lite 2D view.
- Live ledger, timeline, Agent Activity Log.
- Counterfactual replay with side-by-side compare.
- Stress test, Viability Score, final report with PDF export.
- Demo mode with two presets.
- English and Urdu UI.
- Deployed app with persistent database.

**Cut order if time runs short:** (1) share links, (2) Urdu RTL polish, (3) day-night and event lighting in 3D, (4) service-based event variety. Never cut: invariants, replay, fallback, deployment, credits proof, demo mode, Lite 2D view.

**Out of scope:** unlimited idea support, food-based models, manufacturing simulation, real banking or payments, live market data, multiplayer, voice, additional AI agents.

## 15. Success Criteria

1. A user submits a custom product or service idea and gets a valid blueprint, or a clear rejection.
2. Capital limits and rules are enforced.
3. A user completes 30 days from the deployed link.
4. Decisions produce consistent, reproducible financial results.
5. World Agent events adapt to user behavior.
6. Coach explanations cite simulation data.
7. Replay changes outcomes and shows a clear comparison.
8. The 3D environment shows real agent activity and can be inspected.
9. The report states viability, risks, and lessons clearly.
10. The app is deployed, with a working backend and database, before the deadline.

## 16. Hackathon Alignment

| Judging criterion | How BizSim answers it |
|---|---|
| Idea and uniqueness | Agent-led simulation plus counterfactual replay and stress test replace trial-and-error with real savings |
| End-to-end functionality | Idea → blueprint → 30-day run → replay → report, with demo mode |
| UI/UX | Premium SaaS UI and an inspectable 3D environment, with Lite 2D and Urdu support |
| Shippability | Vercel, Cloud Run, Firebase Firestore, fallbacks, tests |
| Use of agents | Two tool-using agents with validation, plus a deterministic engine that keeps results trustworthy |
| Local award | Pakistan realism pack, PKR, udhaar, COD, Roman Urdu |
| Accessibility award | Urdu and RTL, text equivalent for all 3D content, WCAG 2.2 AA target, reduced motion |

**Compulsory:** redeem Google Cloud credits, use them for the Gemini API and Cloud Run, and keep a screenshot and usage notes.

**Dates:** submit by Friday 4 December 2026, 11:59 PM PKT. Live judging is Sunday 6 December 2026.

## 17. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Gemini latency or failure in the live demo | Pre-generated event plan, timeout, retry, scripted fallback |
| 3D scope overrun | Fixed four-area layout, simple props, Lite 2D fallback, cut order in section 14 |
| Unrealistic numbers | Config `source` fields, editable inputs, "Simulated assumption" labels |
| Replay mismatch | Seeded RNG, snapshots, determinism test |
| Two models double the tuning work | Shared engine core; only configs and a few event types differ; tune the product demo first, then the service demo |
| Time (about two and a half days) | Phase plan in `codex.md`, feature freeze Friday noon |
