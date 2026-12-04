from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.app.product_runs import SimulationRuns
from backend.schemas.stream import StreamEvent


def export_events(store: SimulationRuns, identifier: UUID) -> list[StreamEvent]:
    store.ensure_run(identifier)
    events: list[StreamEvent] = []
    after = 0
    while batch := store.events(identifier, after):
        if any(event.run_id != identifier for event in batch):
            raise RuntimeError("The event log contains another run.")
        for event in batch:
            if event.id != after + 1:
                raise RuntimeError("The event log contains a sequence gap.")
            events.append(event)
            after = event.id
    return events


def make_log_router(store: SimulationRuns) -> APIRouter:
    router = APIRouter()

    @router.get("/runs/{id}/log", response_model=list[StreamEvent])
    def download_log(id: UUID) -> JSONResponse:
        events = export_events(store, id)
        return JSONResponse(
            [event.model_dump(mode="json") for event in events],
            headers={
                "Content-Disposition": f'attachment; filename="bizsim-{id}-events.json"',
                "Cache-Control": "no-store",
            },
        )

    return router
