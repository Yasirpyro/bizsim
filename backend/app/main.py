import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hmac import compare_digest
from os import getenv
from typing import Annotated, Any
from uuid import UUID

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic.json_schema import models_json_schema
from starlette.middleware.base import RequestResponseEndpoint

from backend.agents.background import background_agents
from backend.agents.controller import world
from backend.agents.transport import client_pool
from backend.agents.world_deck import world_decks
from backend.app import assessment
from backend.app.choices import choices
from backend.app.firestore_runs import FirestoreRuns
from backend.app.ideas import analyze
from backend.app.log_export import make_log_router
from backend.app.product_runs import SimulationRuns, StaleDay, UnknownResource
from backend.app.replay import compare, replay
from backend.engine.product import RuleViolation
from backend.schemas.models import (
    AdvanceRequest,
    AdvanceResult,
    ApiError,
    Blueprint,
    BlueprintSaved,
    CardAnswer,
    ClarifyRequest,
    CompareResult,
    DecisionRecord,
    DecisionRequest,
    DecisionSaved,
    IdeaRequest,
    IdeaResult,
    ReplayRequest,
    ReplayResult,
    Report,
    ReportJob,
    ReportV2,
    RunChoices,
    RunRequest,
    RunSession,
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
        components = schema["components"]["schemas"]
        if "ReportV2" not in components:
            _, definitions = models_json_schema(
                [
                    (CardAnswer, "validation"),
                    (ReportJob, "serialization"),
                    (ReportV2, "serialization"),
                ],
                ref_template="#/components/schemas/{model}",
            )
            for name, definition in definitions["$defs"].items():
                components.setdefault(name, definition)
        return schema


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    async with client_pool():
        try:
            yield
        finally:
            await world_decks.stop()
            await background_agents.stop()


app = BizSimAPI(
    title="BizSim", version="0.1.0", responses={501: {"model": ApiError}}, lifespan=lifespan
)


def build_store() -> SimulationRuns:
    project = getenv("FIREBASE_PROJECT_ID")
    if project:
        return FirestoreRuns(project, getenv("FIREBASE_DATABASE_ID", "(default)"))
    if getenv("K_SERVICE") or getenv("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Set FIREBASE_PROJECT_ID to start BizSim with Firestore.")
    return SimulationRuns()


product_runs = build_store()
app.include_router(make_log_router(product_runs))


@app.get("/healthz", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok", "storage": product_runs.storage_name}


@app.get("/readyz", include_in_schema=False)
def readiness() -> Response:
    try:
        product_runs.check_storage()
    except Exception:
        return JSONResponse({"status": "storage_unavailable"}, status_code=503)
    return JSONResponse({"status": "ok", "storage": product_runs.storage_name})


@app.middleware("http")
async def protect_backend(request: Request, call_next: RequestResponseEndpoint) -> Response:
    token = getenv("BIZSIM_PROXY_TOKEN")
    if token and request.url.path not in {"/healthz", "/readyz"}:
        provided = request.headers.get("x-bizsim-proxy-key", "")
        if not compare_digest(provided.encode(), token.encode()):
            return JSONResponse(
                {"code": "unauthorized", "message": "Use the BizSim web app."}, status_code=401
            )
    return await call_next(request)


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
async def create_run(body: RunRequest) -> RunState:
    state = await asyncio.to_thread(product_runs.create, body)
    snapshot = await asyncio.to_thread(product_runs.capture, state.id)
    world_decks.start(product_runs, snapshot)
    background_agents.start(product_runs, snapshot)
    return state


@app.get("/runs/{id}/session")
def restore_run(id: UUID) -> RunSession:
    return product_runs.restore(id)


@app.get("/runs/{id}/choices")
def run_choices(id: UUID) -> RunChoices:
    return choices(product_runs.capture(id))


@app.post("/runs/{id}/decisions", status_code=201)
def record_decision(id: UUID, body: DecisionRequest) -> DecisionSaved:
    return product_runs.decide(id, body)


@app.post("/runs/{id}/cards/answer", status_code=201)
def answer_card(id: UUID, body: CardAnswer) -> DecisionRecord:
    return product_runs.answer_card(id, body)


@app.post("/runs/{id}/advance", responses={409: {"model": ApiError}})
async def advance_run(id: UUID, body: AdvanceRequest) -> AdvanceResult:
    with product_runs.reserve(id, body.expected_day):
        day = body.expected_day + 1
        demand = background_agents.demand(id, day, consume=False)
        result = await asyncio.to_thread(
            product_runs.advance,
            id,
            body.expected_day,
            demand,
            auto_default=body.auto_default,
        )
    if result.run.day == day:
        background_agents.demand(id, day)
        snapshot = await asyncio.to_thread(product_runs.capture, id)
        background_agents.after_advance(
            product_runs,
            snapshot,
            decision=bool(result.decisions or result.decision_records),
        )
    return result


@app.post("/runs/{id}/replay", status_code=201)
async def replay_run(id: UUID, body: ReplayRequest) -> ReplayResult:
    return await replay(product_runs, product_runs.capture(id), body, world)


@app.get("/runs/{id}/compare")
def compare_runs(id: UUID, branch_id: UUID) -> CompareResult:
    return compare(product_runs.capture(id), product_runs.capture(branch_id))


@app.get("/runs/{id}/report")
def get_report(id: UUID) -> Report:
    return assessment.report(product_runs.capture(id))


@app.post("/runs/{id}/stress-test")
def stress_test(id: UUID) -> StressResult:
    return assessment.stress(product_runs.capture(id))


class EventStream(StreamingResponse):
    media_type = "text/event-stream"


@app.get(
    STREAM_PATH,
    response_class=Response,
    responses={200: {"model": StreamEvent, "description": "JSON data in each SSE frame."}},
)
def stream_run(id: UUID, last_event_id: Annotated[int | None, Header(ge=0)] = None) -> EventStream:
    after = last_event_id or 0
    product_runs.ensure_run(id)

    async def frames() -> AsyncIterator[str]:
        cursor = after
        yield ": connected\n\n"
        clock = asyncio.get_running_loop().time
        heartbeat = clock()
        while True:
            for event in await asyncio.to_thread(product_runs.events, id, cursor):
                cursor = event.id
                yield f"id: {event.id}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
                heartbeat = clock()
            if clock() - heartbeat >= 10:
                yield ": keepalive\n\n"
                heartbeat = clock()
            await asyncio.sleep(product_runs.stream_poll_seconds)

    return EventStream(
        frames(), headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    )
