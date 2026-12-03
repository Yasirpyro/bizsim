import asyncio
from collections.abc import Callable
from os import getenv
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

from google import genai
from google.genai import types
from pydantic import BaseModel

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
CALL_TIMEOUT_SECONDS = 12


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
        model = getenv("GEMINI_MODEL_ID")
        key = getenv("GEMINI_API_KEY")
        if not model or not key:
            self.fallback("Gemini is not configured.")
            return None

        prompt = (PROMPTS / f"{self.agent}.md").read_text(encoding="utf-8")
        declaration = types.FunctionDeclaration(
            name=tool, description="Read the validated run data."
        )
        attempts: tuple[Literal[1, 2], ...] = (1, 2)
        for attempt in attempts:
            self.attempt = attempt
            clock = asyncio.get_running_loop().time
            started = clock()
            common = {
                "run_id": self.state.id,
                "day": self.day,
                "agent": self.agent,
                "call_id": self.call_id,
                "attempt": attempt,
            }
            self.runs.emit(
                self.state.id,
                lambda index: AgentCallStarted.model_validate(
                    common | {"id": index, "type": "agent_call_started"}
                ),
            )
            try:
                async with (
                    asyncio.timeout(CALL_TIMEOUT_SECONDS),
                    genai.Client(api_key=key).aio as client,
                ):
                    initial = "Read the provided simulation tool."
                    if attempt == 2:
                        initial += " Verify the answer against the returned data and output schema."
                    content = [
                        types.Content(role="user", parts=[types.Part.from_text(text=initial)])
                    ]
                    call = await client.models.generate_content(
                        model=model,
                        contents=content,
                        config=types.GenerateContentConfig(
                            system_instruction=prompt,
                            tools=[types.Tool(function_declarations=[declaration])],
                            tool_config=types.ToolConfig(
                                function_calling_config=types.FunctionCallingConfig(
                                    mode=types.FunctionCallingConfigMode.ANY,
                                    allowed_function_names=[tool],
                                )
                            ),
                        ),
                    )
                    calls = call.function_calls or []
                    if len(calls) != 1 or calls[0].name != tool or not call.candidates:
                        raise ValueError("Required tool call is missing.")
                    turn = call.candidates[0].content
                    if turn is None:
                        raise ValueError("Required tool turn is missing.")
                    self.runs.emit(
                        self.state.id,
                        lambda index: ToolCalled.model_validate(
                            common
                            | {
                                "id": index,
                                "type": "tool_called",
                                "tool": tool,
                                "input_summary": "Read the current simulation data.",
                            }
                        ),
                    )
                    readout = types.Part.from_function_response(name=tool, response=data)
                    result = await client.models.generate_content(
                        model=model,
                        contents=[*content, turn, types.Content(role="user", parts=[readout])],
                        config=types.GenerateContentConfig(
                            system_instruction=prompt,
                            response_mime_type="application/json",
                            response_json_schema=schema.model_json_schema(),
                        ),
                    )
                    proposal = schema.model_validate_json(result.text or "")
                    validate(proposal)
            except Exception as error:
                latency = int((clock() - started) * 1000)
                detail = (
                    "Gemini did not respond before the deadline."
                    if isinstance(error, TimeoutError)
                    else "The Gemini request or result did not pass."
                )
                self.runs.emit(
                    self.state.id,
                    lambda index: ValidationResult.model_validate(
                        common
                        | {
                            "id": index,
                            "type": "validation_result",
                            "passed": False,
                            "detail": detail,
                            "latency_ms": latency,
                        }
                    ),
                )
            else:
                latency = int((clock() - started) * 1000)
                self.latency_ms = latency
                self.runs.emit(
                    self.state.id,
                    lambda index: ValidationResult.model_validate(
                        common
                        | {
                            "id": index,
                            "type": "validation_result",
                            "passed": True,
                            "latency_ms": latency,
                        }
                    ),
                )
                return proposal
        self.fallback("Gemini was unavailable or returned an invalid result.", attempt=2)
        return None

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
