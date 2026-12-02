import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Any, Never
from uuid import UUID

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend.agents.controller import CHECKPOINTS, coach, world
from backend.app.ideas import analyze
from backend.app.product_runs import SimulationRuns, StaleDay, UnknownResource
from backend.engine.product import RuleViolation
from backend.schemas.models import (
    AdvanceRequest,
    AdvanceResult,
    ApiError,
    Blueprint,
    BlueprintSaved,
    ClarifyRequest,
    CompareResult,
    DecisionRequest,
    DecisionSaved,
    IdeaRequest,
    IdeaResult,
    ReplayRequest,
    ReplayResult,
    Report,
    RunRequest,
    RunState,
    StressResult,
)
from backend.schemas.stream import StreamEvent

STREAM_PATH = "/runs/{id}/stream"


class BizSimAPI(FastAPI):
    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        # FastAPI puts the frame model under JSON when the route has no default media type.
        media_types = schema["paths"][STREAM_PATH]["get"]["responses"]["200"]["content"]
        if "application/json" in media_types:
            media_types["text/event-stream"] = media_types.pop("application/json")
        return schema


app = BizSimAPI(title="BizSim", version="0.1.0", responses={501: {"model": ApiError}})
product_runs = SimulationRuns()


class OperationPending(Exception):
    pass


@app.exception_handler(OperationPending)
async def handle_pending(_request: Request, _error: Exception) -> JSONResponse:
    body = ApiError(code="not_implemented", message="This operation is not implemented yet.")
    return JSONResponse(body.model_dump(), status_code=501)


@app.exception_handler(UnknownResource)
async def handle_unknown(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse(
        ApiError(code="not_found", message=str(error)).model_dump(), status_code=404
    )


@app.exception_handler(StaleDay)
async def handle_stale_day(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse(
        ApiError(code="day_conflict", message=str(error)).model_dump(), status_code=409
    )


@app.exception_handler(RuleViolation)
async def handle_rule(_request: Request, error: Exception) -> JSONResponse:
    detail = {"loc": ["body"], "msg": str(error), "type": "value_error"}
    return JSONResponse({"detail": [detail]}, status_code=422)


def pending() -> Never:
    raise OperationPending


@app.post("/ideas/analyze")
def analyze_idea(body: IdeaRequest) -> IdeaResult:
    return analyze(body.idea)


@app.post("/ideas/clarify")
def clarify_idea(body: ClarifyRequest) -> IdeaResult:
    return analyze(body.idea, body.answers)


@app.post("/blueprints", status_code=201)
def create_blueprint(body: Blueprint) -> BlueprintSaved:
    return product_runs.save_blueprint(body)


@app.patch("/blueprints/{id}")
def update_blueprint(id: UUID, body: Blueprint) -> BlueprintSaved:
    return product_runs.save_blueprint(body, id)


@app.post("/runs", status_code=201)
def create_run(body: RunRequest) -> RunState:
    return product_runs.create(body)


@app.post("/runs/{id}/decisions", status_code=201)
def record_decision(id: UUID, body: DecisionRequest) -> DecisionSaved:
    return product_runs.decide(id, body)


@app.post("/runs/{id}/advance", responses={409: {"model": ApiError}})
async def advance_run(id: UUID, body: AdvanceRequest) -> AdvanceResult:
    with product_runs.reserve(id, body.expected_day) as (state, ledger):
        checkpoint = state.day + 1 in CHECKPOINTS
        demand = await world(product_runs, state, ledger) if checkpoint else None
        result = product_runs.advance(id, body.expected_day, demand)
        if checkpoint or result.decisions:
            await coach(product_runs, result.run, result.ledger)
        return result


@app.post("/runs/{id}/replay", status_code=201)
def replay_run(id: UUID, body: ReplayRequest) -> ReplayResult:
    pending()


@app.get("/runs/{id}/compare")
def compare_runs(id: UUID, branch_id: UUID) -> CompareResult:
    pending()


@app.get("/runs/{id}/report")
def get_report(id: UUID) -> Report:
    pending()


@app.post("/runs/{id}/stress-test")
def stress_test(id: UUID) -> StressResult:
    pending()


class EventStream(StreamingResponse):
    media_type = "text/event-stream"


@app.get(
    STREAM_PATH,
    response_class=Response,
    responses={200: {"model": StreamEvent, "description": "JSON data in each SSE frame."}},
)
def stream_run(id: UUID, last_event_id: Annotated[int | None, Header(ge=0)] = None) -> EventStream:
    after = last_event_id or 0
    product_runs.events(id, after)

    async def frames() -> AsyncIterator[str]:
        cursor = after
        yield ": connected\n\n"
        clock = asyncio.get_running_loop().time
        heartbeat = clock()
        while True:
            for event in product_runs.events(id, cursor):
                cursor = event.id
                yield f"id: {event.id}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
                heartbeat = clock()
            if clock() - heartbeat >= 10:
                yield ": keepalive\n\n"
                heartbeat = clock()
            await asyncio.sleep(0.25)

    return EventStream(
        frames(), headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    )
