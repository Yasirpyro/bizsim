from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4, uuid5

from backend.app.product_runs import SimulationRun, SimulationRuns, Snapshot, UnknownResource
from backend.engine.product import RuleViolation
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    CompareResult,
    DecisionSaved,
    LedgerLine,
    ReplayRequest,
    ReplayResult,
    RunState,
    SimulatedEvent,
)
from backend.schemas.stream import StreamEvent


class DraftEvents:
    def __init__(self, branch: SimulationRun) -> None:
        self.branch = branch

    def emit(self, identifier: UUID, make_event: Callable[[int], StreamEvent]) -> None:
        if identifier != self.branch.id:
            raise UnknownResource("The event does not belong to this replay.")
        self.branch.events.append(make_event(len(self.branch.events) + 1))


World = Callable[[DraftEvents, RunState, list[LedgerLine]], Awaitable[int]]


def try_day(
    run: SimulationRun, decisions: list[DecisionSaved], demand: int
) -> tuple[Snapshot, list[LedgerLine], list[DecisionSaved]]:
    accepted: list[DecisionSaved] = []
    skipped: list[LedgerLine] = []
    snapshot, ledger = run.calculate([], demand)
    for decision in decisions:
        try:
            snapshot, ledger = run.calculate([*accepted, decision], demand)
        except RuleViolation:
            day = run.current.day + 1
            skipped.append(
                LedgerLine(
                    id=uuid5(run.id, f"{day}:skipped:{decision.id}"),
                    day=day,
                    description=f"Decision skipped: {decision.action.kind.replace('_', ' ')}",
                    cash_change_pkr=0,
                    revenue_change_pkr=0,
                    cogs_change_pkr=0,
                    opex_change_pkr=0,
                )
            )
        else:
            accepted.append(decision)
    return snapshot, [*ledger, *skipped], accepted


async def replay(
    store: SimulationRuns, source: SimulationRun, request: ReplayRequest, world: World
) -> ReplayResult:
    if source.original_id is not None:
        raise RuleViolation("Open the original run to replay another decision.")
    chosen = next(
        (decision for decision in source.decisions if decision.id == request.decision_id), None
    )
    if chosen is None:
        raise UnknownResource("The run does not contain that decision.")
    if chosen.day > source.current.day:
        raise RuleViolation("Replay a decision after its day has been simulated.")

    branch = SimulationRun(
        id=uuid4(),
        blueprint_id=source.blueprint_id,
        blueprint=source.blueprint,
        seed=source.seed,
        snapshots=source.snapshots[: chosen.day],
        ledger=[line for line in source.ledger if line.day < chosen.day],
        decisions=[decision for decision in source.decisions if decision.day < chosen.day],
        demand_history=source.demand_history[: chosen.day - 1],
        original_id=source.id,
    )
    emitter = DraftEvents(branch)
    for day in range(chosen.day, source.current.day + 1):
        decisions = [decision for decision in source.decisions if decision.day == day]
        if day == chosen.day and request.alternative is not None:
            decisions = [
                DecisionSaved(day=day, id=decision.id, action=request.alternative)
                if decision.id == chosen.id
                else decision
                for decision in decisions
            ]
        if branch.divergence_day is None:
            demand = source.demand_history[day - 1]
            snapshot, ledger = branch.calculate(decisions, demand, source.id)
            original_snapshot = source.snapshots[day]
            original_lines = [line for line in source.ledger if line.day == day]
            if snapshot != original_snapshot or ledger != original_lines:
                branch.divergence_day = day
                ledger = [
                    line.model_copy(update={"id": uuid5(branch.id, f"{day}:{index}")})
                    for index, line in enumerate(ledger)
                ]
        else:
            demand = branch.demand_bps
            if day == branch.divergence_day + 1 or day in {5, 10, 15, 20, 25, 30}:
                demand = await world(emitter, branch.state(), branch.ledger[-12:])
            snapshot, ledger, decisions = try_day(branch, decisions, demand)
        branch.snapshots.append(snapshot)
        branch.ledger.extend(ledger)
        branch.decisions.extend(decisions)
        branch.demand_history.append(demand)
        branch.demand_bps = demand

    store.register_branch(branch)
    return ReplayResult(original_run_id=source.id, branch=branch.state(), branch_day=chosen.day)


def _markets(run: SimulationRun, horizon: int, *, branch: bool = False) -> list[SimulatedEvent]:
    events: list[SimulatedEvent] = []
    scenario = PRODUCT if run.blueprint.model == "product" else SERVICE
    for day, demand in enumerate(run.demand_history[:horizon], 1):
        titles = [event.title for event in scenario.events if event.day == day]
        outlook = "Steady demand" if demand == 10_000 else f"Market demand at {demand / 100:g}%"
        summary = ", ".join([outlook, *titles])
        events.append(
            SimulatedEvent(
                id=uuid5(run.id, f"demand:{day}"),
                day=day,
                kind="market_conditions",
                summary=summary,
                origin="generated"
                if branch and run.divergence_day is not None and day > run.divergence_day
                else "recorded",
            )
        )
    return events


def compare(original: SimulationRun, alternative: SimulationRun) -> CompareResult:
    if alternative.original_id != original.id:
        raise UnknownResource("That replay does not belong to this run.")
    horizon = alternative.current.day
    state = original.state().model_copy(
        update={"day": horizon, "position": original.snapshots[horizon].position}
    )
    return CompareResult(
        original=state,
        alternative=alternative.state(),
        original_events=_markets(original, horizon),
        alternative_events=_markets(alternative, horizon, branch=True),
    )
