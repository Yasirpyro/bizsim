# BizSim

BizSim lets you test a business strategy over 30 simulated days. Choose **Try your idea** to review and edit a business blueprint, or open a clothing or design studio demo. Review cash, profit, and inventory or capacity as the run advances. Replay a decision to compare outcomes. Finish day 30 to run the stress test and export a viability report.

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

The results use simulated assumptions. The idea flow provides editable templates for stocked products such as clothing, skincare and accessories, and client services such as design, tutoring and consulting. [Product preview guide](docs/product-preview.md)
