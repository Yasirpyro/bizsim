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
| `POST /runs` | Create the day-zero snapshot after the user confirms the required custom assumptions. Return the seed and starting position. |
| `GET /runs/{id}/session` | Restore the blueprint, completed snapshots, ledger, applied card decisions, and any unanswered card. |
| `GET /runs/{id}/choices` | Return the next day, eligible supplier and rider, available business actions, and any unanswered card. |
| `POST /runs/{id}/decisions` | Save one action for the next day to simulate. |
| `POST /runs/{id}/cards/answer` | Save the selected option for the pending card. Return its decision record. The option takes effect on the next advance. |
| `POST /runs/{id}/advance` | Require the expected current day. An unanswered card returns with the day unchanged. With `auto_default` enabled, apply the card's default and advance. Return the snapshot, decisions, and ledger. |
| `POST /runs/{id}/replay` | Branch from the selected decision. For a card, pass its ID as `decision_id` and the replacement as `alternative_option_id`. An omitted alternative keeps the recorded choice. |
| `GET /runs/{id}/compare?branch_id=…` | Return both positions and their event origins. |
| `GET /runs/{id}/report` | Return the final snapshot, cited assessment, and stress test. |
| `POST /runs/{id}/report` | Return the cached Report v2, or return HTTP 202 with a report job ID. Follow `report_progress` on the run stream and repeat the request to retrieve the completed report. |
| `POST /runs/{id}/report/replay` | Accept a report improvement's `change_key`. Return a read-only replay with the selected change and the original market events. |
| `GET /shared/reports/{share_id}` | Open an unlisted, read-only report. The report link is the access token. |
| `GET /shared/reports/{share_id}/pdf` | Download the shared report as a PDF. |
| `POST /runs/{id}/stress-test` | Return the 200-run summary for a completed run. |
| `GET /runs/{id}/stream` | Send the live run log with Server-Sent Events. |
| `GET /runs/{id}/log` | Download all saved events in sequence as JSON. |

Days start at zero for the initial snapshot. Decisions use days 1 through 30. Monetary fields use integer PKR. Fields with the `_bps` suffix use basis points. The scenario will enforce model-specific capital bounds, eligible actions, and configurable limits.

Each SSE frame has an `id` line for the run-local sequence number, an `event` line for the event type, and a `data` line with the JSON payload. The JSON repeats the ID and type. On reconnect, send `Last-Event-ID` to resume after the last accepted event. Agent activity and visual updates use the same sequence.

The P0 contract defines decision cards, decision records, numeric assumptions, claims with verified metrics, and the second version of the stress test and report. The new stream events are `decision_required`, `decision_applied`, and `report_progress`. Earlier saved events can omit the new tool result, late message, and invocation metrics fields. Clients can still use the version 1 report route.

Replay branches are read-only. Card replay uses the original seed and recorded market events through the full horizon. The compare route uses the same day for both runs. Report and stress test require day 30. Firebase stores run data, the canonical event decks, and event history when a project is configured. Local development can use the memory store.
