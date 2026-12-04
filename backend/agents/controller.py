import asyncio
import hashlib
import json
from collections import OrderedDict
from collections.abc import Callable
from os import getenv
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError

from backend.agents.transport import client_for_call, generate, generation_config
from backend.schemas.models import Agent, CitedClaim, LedgerCitation, LedgerLine, RunState
from backend.schemas.stream import (
    AgentCallStarted,
    AgentMessage,
    FallbackUsed,
    StreamEvent,
    ToolCalled,
    ValidationResult,
)

PROMPTS = Path(__file__).with_name("prompts")
DEMAND = {"steady": 10_000, "increased": 11_500, "decreased": 8_500}
CHECKPOINTS = {1, 5, 10, 15, 20, 25, 30}
CALL_TIMEOUT_SECONDS = 6
CACHE_LIMIT = 256
_result_cache: OrderedDict[str, str] = OrderedDict()


class EventPublisher(Protocol):
    def emit(self, identifier: UUID, make_event: Callable[[int], StreamEvent]) -> None: ...


class DemandProposal(BaseModel):
    kind: Literal["steady", "increased", "decreased"]


class CoachProposal(BaseModel):
    entry_id: UUID
    takeaway: Literal["cash_in", "cash_out", "activity"]


class AgentCall:
    def __init__(self, runs: EventPublisher, state: RunState, day: int, agent: Agent) -> None:
        self.runs = runs
        self.state = state
        self.agent = agent
        self.day = day
        self.call_id = uuid4()
        self.attempt: Literal[1, 2] = 1
        self.latency_ms = 0

    async def ask[T: BaseModel](
        self, schema: type[T], tool: str, data: dict[str, object], validate: Callable[[T], None]
    ) -> T | None:
        fast = getenv("GEMINI_MODEL_FAST") or getenv("GEMINI_MODEL_ID")
        fallback = getenv("GEMINI_MODEL_FALLBACK")
        key = getenv("GEMINI_API_KEY") or ""
        vertex_project = getenv("GEMINI_VERTEX_PROJECT") or ""
        if not fast or not (key or vertex_project):
            self.fallback("Gemini is not configured.")
            return None
        models = [fast]
        if fallback and fallback != fast:
            models.append(fallback)
        prompt = (PROMPTS / f"{self.agent}.md").read_text(encoding="utf-8")
        state_json = json.dumps(data, sort_keys=True, separators=(",", ":"))
        cache_key = hashlib.sha256(
            (vertex_project + fast + prompt + schema.__name__ + state_json).encode()
        ).hexdigest()
        cached = _result_cache.get(cache_key)
        if cached is not None:
            proposal = schema.model_validate_json(cached)
            validate(proposal)
            _result_cache.move_to_end(cache_key)
            self.tool_event(tool, data, cached=True)
            self.runs.emit(
                self.state.id,
                lambda sequence: ValidationResult(
                    id=sequence,
                    run_id=self.state.id,
                    day=self.day,
                    agent=self.agent,
                    call_id=self.call_id,
                    attempt=1,
                    type="validation_result",
                    passed=True,
                    detail="Reused a validated result for the identical state.",
                    latency_ms=0,
                    model=fast,
                ),
            )
            return proposal
        self.tool_event(tool, data)
        async with client_for_call(key) as owner:
            for index, model in enumerate(models):
                attempt: Literal[1, 2] = 1 if index == 0 else 2
                self.attempt = attempt
                started = asyncio.get_running_loop().time()
                common = {
                    "run_id": self.state.id,
                    "day": self.day,
                    "agent": self.agent,
                    "call_id": self.call_id,
                    "attempt": attempt,
                }
                self.runs.emit(
                    self.state.id,
                    lambda sequence: AgentCallStarted.model_validate(
                        common | {"id": sequence, "type": "agent_call_started"}
                    ),
                )
                measured: dict[str, object] = {"model": model}
                try:
                    instruction = state_json
                    if attempt == 2:
                        instruction += "\nUse only supplied facts and the required output schema."
                    result = await generate(
                        owner,
                        model,
                        instruction,
                        generation_config(model, schema.model_json_schema(), prompt),
                        timeout_seconds=CALL_TIMEOUT_SECONDS,
                    )
                    measured.update(
                        {
                            "http_status": result.http_status,
                            "ttft_ms": result.ttft_ms,
                            "prompt_tokens": result.prompt_tokens,
                            "output_tokens": result.output_tokens,
                            "thinking_tokens": result.thinking_tokens,
                        }
                    )
                    proposal = schema.model_validate_json(result.text)
                    validate(proposal)
                except Exception as error:
                    latency = round((asyncio.get_running_loop().time() - started) * 1000)
                    status = getattr(error, "code", None)
                    if isinstance(error, TimeoutError):
                        failure = "timeout"
                        detail = "Gemini did not respond before the deadline."
                    elif status == 429:
                        failure = "429"
                        detail = "Gemini rate limit reached."
                    elif isinstance(error, (ValidationError, ValueError)):
                        failure = "schema"
                        detail = "The Gemini result did not pass validation."
                    else:
                        failure = "other"
                        detail = "The Gemini request failed."
                    if isinstance(status, int) and 100 <= status <= 599:
                        measured["http_status"] = status
                    self.runs.emit(
                        self.state.id,
                        lambda sequence: ValidationResult.model_validate(
                            common
                            | measured
                            | {
                                "id": sequence,
                                "type": "validation_result",
                                "passed": False,
                                "detail": detail,
                                "failure_reason": failure,
                                "latency_ms": latency,
                            }
                        ),
                    )
                else:
                    self.latency_ms = result.latency_ms
                    self.runs.emit(
                        self.state.id,
                        lambda sequence: ValidationResult.model_validate(
                            common
                            | measured
                            | {
                                "id": sequence,
                                "type": "validation_result",
                                "passed": True,
                                "latency_ms": result.latency_ms,
                            }
                        ),
                    )
                    _result_cache[cache_key] = proposal.model_dump_json()
                    while len(_result_cache) > CACHE_LIMIT:
                        _result_cache.popitem(last=False)
                    return proposal
        self.fallback("Gemini was unavailable or returned an invalid result.", attempt=self.attempt)
        return None

    def tool_event(self, tool: str, data: dict[str, object], *, cached: bool = False) -> None:
        summary = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
        self.runs.emit(
            self.state.id,
            lambda index: ToolCalled(
                id=index,
                run_id=self.state.id,
                day=self.day,
                agent=self.agent,
                call_id=self.call_id,
                attempt=self.attempt,
                type="tool_called",
                tool=tool,
                input_summary=f"{tool}(day={data.get('day', self.day)})",
                result_summary=("Cached validated proposal. " if cached else "") + summary[:1600],
            ),
        )

    def fallback(self, reason: str, *, attempt: Literal[1, 2] = 1) -> None:
        self.runs.emit(
            self.state.id,
            lambda index: FallbackUsed(
                id=index,
                run_id=self.state.id,
                day=self.day,
                agent=self.agent,
                call_id=self.call_id,
                attempt=attempt,
                type="fallback_used",
                reason=reason,
            ),
        )

    def message(self, summary: str, claims: list[CitedClaim]) -> None:
        self.runs.emit(
            self.state.id,
            lambda index: AgentMessage(
                id=index,
                run_id=self.state.id,
                day=self.day,
                agent=self.agent,
                call_id=self.call_id,
                attempt=self.attempt,
                type="agent_message",
                summary=summary,
                claims=list(claims),
                latency_ms=self.latency_ms,
            ),
        )


def no_extra_validation(_result: DemandProposal) -> None:
    return


async def world(runs: EventPublisher, state: RunState, ledger: list[LedgerLine]) -> int:
    call = AgentCall(runs, state, state.day + 1, "world")
    result = await call.ask(
        DemandProposal,
        "get_world_state",
        {
            "day": state.day,
            "position": state.position.model_dump(mode="json"),
            "recent_entries": [entry.description for entry in ledger],
        },
        no_extra_validation,
    )
    if result is None:
        return DEMAND["steady"]
    call.message(f"Demand outlook: {result.kind}.", [])
    return DEMAND[result.kind]


def coach_claim(proposal: CoachProposal, ledger: list[LedgerLine]) -> CitedClaim:
    entry = next((item for item in ledger if item.id == proposal.entry_id), None)
    if entry is None:
        raise ValueError("The coach must cite a current ledger entry.")
    if proposal.takeaway == "cash_in" and entry.cash_change_pkr > 0:
        text = f"{entry.description} increased available cash."
    elif proposal.takeaway == "cash_out" and entry.cash_change_pkr < 0:
        text = f"{entry.description} reduced available cash."
    elif proposal.takeaway == "activity":
        text = f"The ledger records {entry.description.lower()}."
    else:
        raise ValueError("The selected takeaway does not match its cited ledger entry.")
    return CitedClaim(text=text, citations=[LedgerCitation(kind="ledger", entry_id=entry.id)])


async def coach(runs: EventPublisher, state: RunState, ledger: list[LedgerLine]) -> None:
    if not ledger:
        return
    call = AgentCall(runs, state, state.day, "coach")

    def validate(proposal: CoachProposal) -> None:
        coach_claim(proposal, ledger)

    result = await call.ask(
        CoachProposal,
        "get_ledger",
        {
            "day": state.day,
            "ledger": [line.model_dump(mode="json") for line in ledger],
        },
        validate,
    )
    if result is None:
        item = max(ledger, key=lambda line: abs(line.cash_change_pkr))
        result = CoachProposal(entry_id=item.id, takeaway="activity")
    claim = coach_claim(result, ledger)
    call.message(claim.text, [claim])
