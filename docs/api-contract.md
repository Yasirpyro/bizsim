# API contract

Pydantic models in `backend/schemas` define the Phase 0 contract. FastAPI supplies the endpoint list and OpenAPI schema. Record approved contract changes in [decisions.md](decisions.md) and regenerate both artifacts.

Run these commands from the repository root with Python 3.12 or later and Node.js 20 or later. Activate a Python virtual environment first.

```sh
python -m pip install -e . --group dev
npm ci
python -m backend.export_openapi
npm run generate:types
python -m ruff check backend
python -m ruff format --check backend
python -m mypy -p backend
python -m unittest discover -s backend/tests -v
npm run check:types
```

| Route | Contract |
| --- | --- |
| `POST /ideas/analyze` | Return an editable blueprint, clarification questions, or a reason the idea is unsupported. |
| `POST /ideas/clarify` | Accept the idea and answers keyed by question ID. Return the same result types as analysis. |
| `POST /blueprints` | Save a complete blueprint and return its ID. |
| `PATCH /blueprints/{id}` | Replace the editable blueprint document. Keep its ID and validate the complete document. |
| `POST /runs` | Create the day-zero snapshot. Return the seed and starting position. |
| `GET /runs/{id}/session` | Restore the blueprint, completed snapshots, ledger, and pending decisions for a browser reload. |
| `GET /runs/{id}/choices` | Return the next day, eligible supplier and rider, and available responses to scenario events. |
| `POST /runs/{id}/decisions` | Save one action for the next day to simulate. |
| `POST /runs/{id}/advance` | Require the expected current day. Return a conflict for a stale request. Return the committed snapshot, decisions, and ledger. |
| `POST /runs/{id}/replay` | Branch from the selected decision. An omitted alternative keeps the existing action. |
| `GET /runs/{id}/compare?branch_id=…` | Return both positions and their event origins. |
| `GET /runs/{id}/report` | Return the final snapshot, cited assessment, and stress test. |
| `POST /runs/{id}/stress-test` | Return the 200-run summary for a completed run. |
| `GET /runs/{id}/stream` | Send the live run log with Server-Sent Events. |
| `GET /runs/{id}/log` | Download all saved events in sequence as JSON. |

Days start at zero for the initial snapshot. Decisions use days 1 through 30. Monetary fields use integer PKR. Fields with the `_bps` suffix use basis points. The scenario will enforce model-specific capital bounds, eligible actions, and configurable limits.

Each SSE frame has an `id` line for the run-local sequence number, an `event` line for the event type, and a `data` line with the JSON payload. The JSON repeats the ID and type. On reconnect, send `Last-Event-ID` to resume after the last accepted event. Agent activity and visual updates use the same sequence.

The P0 contract defines decision cards, decision records, numeric assumptions, claims with verified metrics, and the second version of the stress test and report. The new stream events are `decision_required`, `decision_applied`, and `report_progress`. Earlier saved events can omit the new tool result, late message, and invocation metrics fields. The version 1 report route stays available while the new report route is built.

The preview implements these routes. Replay branches are read-only. Replay uses the original seed and the recorded market inputs until the first changed day result. Later days use the World Agent or its fallback. The compare route uses the same day for both runs. Report and stress test require day 30. Firebase stores run data and event history when a project is configured. Local development can use the memory store.
