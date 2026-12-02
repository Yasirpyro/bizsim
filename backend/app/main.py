from typing import Annotated, Any, Never
from uuid import UUID

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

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


class OperationPending(Exception):
    pass


@app.exception_handler(OperationPending)
async def handle_pending(_request: Request, _error: Exception) -> JSONResponse:
    body = ApiError(code="not_implemented", message="This operation is not implemented yet.")
    return JSONResponse(body.model_dump(), status_code=501)


def pending() -> Never:
    raise OperationPending


@app.post("/ideas/analyze")
def analyze_idea(body: IdeaRequest) -> IdeaResult:
    pending()


@app.post("/ideas/clarify")
def clarify_idea(body: ClarifyRequest) -> IdeaResult:
    pending()


@app.post("/blueprints", status_code=201)
def create_blueprint(body: Blueprint) -> BlueprintSaved:
    pending()


@app.patch("/blueprints/{id}")
def update_blueprint(id: UUID, body: Blueprint) -> BlueprintSaved:
    pending()


@app.post("/runs", status_code=201)
def create_run(body: RunRequest) -> RunState:
    pending()


@app.post("/runs/{id}/decisions", status_code=201)
def record_decision(id: UUID, body: DecisionRequest) -> DecisionSaved:
    pending()


@app.post("/runs/{id}/advance", responses={409: {"model": ApiError}})
def advance_run(id: UUID, body: AdvanceRequest) -> AdvanceResult:
    pending()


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
    pending()
