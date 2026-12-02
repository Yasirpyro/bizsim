from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, NonNegativeInt

from backend.schemas.models import (
    Agent,
    ApiError,
    CitedClaim,
    Contract,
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


class AgentMessage(AgentEntry):
    type: Literal["agent_message"]
    summary: Text
    claims: list[CitedClaim]
    latency_ms: NonNegativeInt


class ValidationResult(AgentEntry):
    type: Literal["validation_result"]
    passed: bool
    detail: Text | None = None
    latency_ms: NonNegativeInt


class EngineApplied(StreamEntry):
    type: Literal["engine_applied"]
    run: RunState
    ledger: list[LedgerLine]


class DayAdvanced(StreamEntry):
    type: Literal["day_advanced"]
    run: RunState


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
    | FallbackUsed
    | StreamError,
    Field(discriminator="type"),
]
