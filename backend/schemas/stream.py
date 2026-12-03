from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, NonNegativeInt

from backend.schemas.models import (
    Agent,
    ApiError,
    CitedClaim,
    Claim,
    Contract,
    DecisionCard,
    DecisionRecord,
    LedgerLine,
    RunState,
    SnapshotDay,
    Text,
)


class StreamEntry(Contract):
    id: Annotated[int, Field(strict=True, gt=0)]
    run_id: UUID
    day: SnapshotDay


class AgentEntry(StreamEntry):
    agent: Agent
    call_id: UUID
    attempt: Literal[1, 2]


class AgentCallStarted(AgentEntry):
    type: Literal["agent_call_started"]


class ToolCalled(AgentEntry):
    type: Literal["tool_called"]
    tool: Text
    input_summary: Text
    result_summary: Text | None = None


class AgentMessage(AgentEntry):
    type: Literal["agent_message"]
    summary: Text
    claims: list[Claim | CitedClaim]
    latency_ms: NonNegativeInt
    late: bool = False


class ValidationResult(AgentEntry):
    type: Literal["validation_result"]
    passed: bool
    detail: Text | None = None
    latency_ms: NonNegativeInt
    model: Text | None = None
    http_status: Annotated[int, Field(ge=100, le=599)] | None = None
    ttft_ms: NonNegativeInt | None = None
    prompt_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    thinking_tokens: NonNegativeInt | None = None
    failure_reason: Literal["timeout", "429", "schema", "other"] | None = None


class EngineApplied(StreamEntry):
    type: Literal["engine_applied"]
    run: RunState
    ledger: list[LedgerLine]


class DayAdvanced(StreamEntry):
    type: Literal["day_advanced"]
    run: RunState


class DecisionRequired(StreamEntry):
    type: Literal["decision_required"]
    card: DecisionCard


class DecisionApplied(StreamEntry):
    type: Literal["decision_applied"]
    decision: DecisionRecord


class ReportProgress(StreamEntry):
    type: Literal["report_progress"]
    job_id: UUID
    stage: Literal["queued", "stress", "alternatives", "pdf", "complete", "failed"]
    percent: Annotated[int, Field(ge=0, le=100)]


class FallbackUsed(AgentEntry):
    type: Literal["fallback_used"]
    reason: Text


class StreamError(StreamEntry):
    type: Literal["error"]
    error: ApiError


StreamEvent = Annotated[
    AgentCallStarted
    | ToolCalled
    | AgentMessage
    | ValidationResult
    | EngineApplied
    | DayAdvanced
    | DecisionRequired
    | DecisionApplied
    | ReportProgress
    | FallbackUsed
    | StreamError,
    Field(discriminator="type"),
]
