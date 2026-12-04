# BizSim

## The problem

When you are testing a business idea, a sales projection leaves out decisions that can determine whether you run out of cash. You may need to pay for stock before a sale, wait for a courier payout, or cover costs while a client invoice is overdue. The first time those assumptions get tested is often after you have spent money.

BizSim gives founders and students a 30-day simulation to test those assumptions. Start with your own idea or a preset, make decisions as events unfold, and see how each choice affects cash, profit, and stock or capacity.

**Try it live** · [BizSim](https://bizsimulator.vercel.app/) · [Clothing store demo](https://bizsimulator.vercel.app/workspace) · [Design studio demo](https://bizsimulator.vercel.app/workspace?demo=service)

## What makes BizSim different

- **Start with your own idea.** BizSim turns a plain-language business description into an editable blueprint. You confirm the price, expected volume, and three highest costs before the run starts.
- **See where the money goes.** A deterministic finance engine tracks cash, profit, inventory, receivables, and payables. Product simulations model opening stock, courier payouts, and returns. Service simulations model capacity, client work, and payment terms.
- **Make decisions as conditions change.** The Gemini-powered World Agent proposes events that the simulator validates. The Coach explains results using verified metrics. The finance engine calculates the outcomes, and scripted events keep the simulation playable when live agents are unavailable.
- **Replay one decision.** Change a recorded choice and compare both outcomes using the same seed and recorded events. The report also ranks changes you can try in replay.
- **Test the plan under uncertainty.** The viability report includes 200 stress trials, an ending-cash histogram, sensitivity to assumptions, and a share link and PDF.

Simulation results depend on the assumptions you enter. **Simulated, not a prediction.**

## Try a 30-day run

1. Select **Try your idea** and describe a stocked-product or client-service business. For example, start with a fitness supplements store in Karachi.
2. Review the blueprint, name one specific offer, and confirm the assumptions.
3. Advance one day at a time or use **Run live**. Answer a decision card and review the ledger and Coach response. Use the interactive 3D studio or **Lite view** to follow the run.
4. Replay a choice, then finish Day 30 and generate the viability report. Compare improvements, copy the report link, or download the PDF.

The workspace supports English and Urdu.

## Architecture

| Layer | Responsibility |
| --- | --- |
| Next.js on Vercel | Onboarding, blueprint editor, simulation workspace, and report UI |
| FastAPI on Cloud Run | Run management, finance calculations, replay, and background report generation |
| Gemini on Vertex AI | World event proposals and Coach reviews grounded in tool results |
| Firebase Cloud Firestore | Blueprints, run snapshots, event history, and shareable reports |
| Server-Sent Events | Streams ledger updates, agent activity, and report progress to the workspace |

[Architecture diagram](docs/diagrams/architecture.html) · [API contract](docs/api-contract.md) · [Deployment guide](docs/release.md)

## Google Cloud usage and buildathon credits

BizSim uses Cloud Run for the simulation API, Firestore for runs and reports, and Gemini on Vertex AI for agent reviews. The Devfest buildathon credits were claimed through Google Builders Hub, and the BizSim project was linked to the event billing account. [Credit claim and deployment evidence](docs/credits-proof.md)

## Run locally

Use Python 3.12 or later and Node.js 22 or later. Install dependencies from the repository root in an activated Python virtual environment.

```sh
python -m pip install -e . --group dev
npm ci
```

Start the API in one terminal.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal and open [localhost:3000](http://localhost:3000).

```sh
npm run dev
```

The local API can run with an in-memory store and scripted agents. For Firebase persistence or live Gemini, copy [`.env.example`](.env.example) to `.env.local`, configure it using the [deployment guide](docs/release.md), and pass `--env-file .env.local` when starting the API.

## Verification

```sh
python -m unittest discover -s backend/tests
python -m unittest backend.tests.agent_eval
npm run check:types
npm run typecheck
npm run lint
npm run build
```

[Product walkthrough](docs/product-preview.md) · [Simulation calibration](docs/calibration.md) · [Release checks](docs/progress.md)
