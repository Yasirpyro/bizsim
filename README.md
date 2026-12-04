# BizSim

BizSim lets you test a business strategy over 30 simulated days. Choose **Try your idea** to confirm your assumptions, or open a clothing or design studio demo. Respond to market decision cards, review the Coach's evidence, and replay a decision. Finish day 30 to open the viability report, compare ranked improvements, and share or download the report.

## Run locally

Use Python 3.12 or later and a supported Node.js release. Activate a Python virtual environment before installing packages.

```sh
python -m pip install -e . --group dev
npm ci
```

Start the API and frontend in separate terminals.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
npm run dev
```

Open http://localhost:3000. To use a private environment file, add `--env-file .env.local` to the API command. See the [release guide](docs/release.md) for Firebase, Gemini, and hosting setup.

## Architecture

Next.js serves onboarding and the workspace. FastAPI validates decisions and executes a deterministic finance engine. The World and Coach agents use Gemini with scripted fallback. Firebase Cloud Firestore stores blueprints, snapshots, ledger entries, and events. The workspace receives updates through Server-Sent Events. [System diagram](docs/diagrams/architecture.html) · [API contract](docs/api-contract.md)

The results use simulated assumptions. Use **Recorded live session** if the live agents are unavailable. It shows saved results from the two hosted presets. [Product preview guide](docs/product-preview.md) · [Demo paths](scenarios/demo_paths.json)
