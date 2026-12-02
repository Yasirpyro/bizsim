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

The home page is onboarding. Use the idea form for clothing products and design services, or choose a demo. In the workspace, select **Run live** to advance automatically, or **Simulate day** to run one day. Select a completed day to see its snapshot. Select **Decision** to change the next day's paid ads budget. Select a room to inspect it, enable **Tour** to move between rooms, or use **Lite view** to read the floor plan.

The demo uses seed 2026. Opening inventory reduces starting cash. Sales revenue and cost of goods affect profit on the sale day. The courier pays cash-on-delivery sales after the configured delay. Supplier credit increases payables until its due date. Returns go back to available stock and still incur a courier fee. Every estimate in the scenario is a simulated assumption.

The local API keeps all data in memory. The demo restarts on a fresh page or when the API process restarts.

Set `GEMINI_API_KEY` and `GEMINI_MODEL_ID` in the API process environment to exercise the live agents. The official [Gemini API guide](https://ai.google.dev/gemini-api/docs/get-started) lists the models and tool requirements. The local demo uses scripted market events and ledger-backed advice when Gemini is unavailable.

With both servers running, use `npm run preview:check` to verify the 30-day API flow, exercise the workspace, and capture desktop and mobile screenshots. The test uses Microsoft Edge on Windows. Set `BIZSIM_BROWSER_PATH` to use another installed Chromium browser. It writes screenshots to `.bizsim-local/preview/`.
