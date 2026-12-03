# Product preview

Use Python 3.12 or later and Node.js 22 or later. From the repository root, install the project into an active virtual environment and install the frontend packages.

```sh
python -m pip install -e . --group dev
npm ci
```

Start FastAPI in one terminal.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start Next.js in another terminal and open http://localhost:3000.

```sh
npm run dev
```

Choose **Try your idea** on the home page, describe what you sell and who buys it, and answer the clarification questions. Review the proposed blueprint and edit its capital, expenses, and operating assumptions before starting. The templates use the same product or service rules as the demos.

In the workspace, select **Run live** to advance automatically, or **Simulate day** to run one day. Select a completed day to see its snapshot. Open **Decision** to choose next-day actions. Product runs expose pricing, stocking, delivery, and return controls. Service runs expose pricing, capacity, payment terms, client enquiries, overdue invoices, and revisions. Options depend on the current day and scenario. Select a room to inspect it, enable **Tour** to move between rooms, or use **Lite view** to read the floor plan.

The demo uses seed 2026. Opening inventory reduces starting cash. Sales revenue and cost of goods affect profit on the sale day. The courier pays cash-on-delivery sales after the configured delay. Supplier credit increases payables until its due date. Returns go back to available stock and still incur a courier fee. Every estimate in the scenario is a simulated assumption.

Reloading a workspace restores the run in the same browser tab. The restart button creates a new run. Set up Firebase to preserve runs across API restarts. The local memory store is cleared when the API stops.

For replay, open **Decision**, save an action and simulate its day. In **Decision replay**, choose the action to revisit and adjust its available fields. Compare without editing the action to reproduce the original outcome. The market event list identifies reused and regenerated inputs.

Finish day 30 and select **Run stress test**. The report shows the result for 200 alternate seeds, the viability score, and its formula. Stress trials keep the decision schedule and skip actions that a different simulated state cannot support. Break-even reports the median among trials that reached it. Select **Save PDF** to print the report. Use the language button to switch between English and Urdu for controls, ledger entries, agent summaries, and the report.

Set `GEMINI_API_KEY` and `GEMINI_MODEL_ID` in the API process environment to exercise the live agents. The official [Gemini API guide](https://ai.google.dev/gemini-api/docs/get-started) lists the models and tool requirements. The local demo uses scripted market events and ledger-backed advice when Gemini is unavailable.

With both servers running, use `npm run preview:check` to verify the 30-day API flow, exercise the workspace, and capture desktop and mobile screenshots. The test uses Microsoft Edge on Windows. Set `BIZSIM_BROWSER_PATH` to use another installed Chromium browser. It writes screenshots to `.bizsim-local/preview/`.
