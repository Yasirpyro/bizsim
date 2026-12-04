from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID, uuid4, uuid5

from backend.app.product_runs import (
    SimulationRun,
    SimulationRuns,
    UnknownResource,
    calculate_card_day,
)
from backend.engine.decision_events import SelectedEvent, selected_event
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
        self.branch.publish(make_event)


World = Callable[[DraftEvents, RunState, list[LedgerLine]], Awaitable[int]]


def _branch(source: SimulationRun, day: int) -> SimulationRun:
    return replace(
        source,
        id=uuid4(),
        snapshots=source.snapshots[:day],
        ledger=[line for line in source.ledger if line.day < day],
        decisions=[decision for decision in source.decisions if decision.day < day],
        events=[],
        event_count=0,
        lease_id=None,
        lease_until=0,
        demand_bps=source.demand_history[day - 2] if day > 1 else 10_000,
        demand_history=source.demand_history[: day - 1],
        original_id=source.id,
        divergence_day=None,
        decision_cards=source.decision_cards.copy(),
        card_decisions=source.card_decisions.copy(),
        applied_events=source.applied_events.copy(),
        pending_card=None,
        pending_answer=None,
    )


def _recorded_event(source: SimulationRun, day: int) -> SelectedEvent | None:
    decision = next((record for record in source.card_decisions if record.day == day), None)
    event = next((event for event in source.applied_events if event.day == day), None)
    if event is None or decision is None:
        return None
    return selected_event(source.blueprint.model, event, decision.option_id)


def replay_card_branch(
    source: SimulationRun, card_id: UUID, option_id: str | None
) -> SimulationRun:
    """Recompute an applied card against recorded market data and earlier decisions."""
    chosen = next((record for record in source.card_decisions if record.card_id == card_id), None)
    if chosen is None:
        raise UnknownResource("The run does not contain that applied card decision.")
    branch = _branch(source, chosen.day)
    branch.recorded_replay = True
    if option_id is not None and option_id != chosen.option_id:
        original = _recorded_event(source, chosen.day)
        if original is None:
            raise RuntimeError("An applied card is missing its recorded event.")
        selected_event(source.blueprint.model, original.draft, option_id)
        branch.divergence_day = chosen.day
        branch.card_decisions = [
            record.model_copy(update={"option_id": option_id, "source": "user"})
            if record.card_id == card_id
            else record
            for record in branch.card_decisions
        ]
    for day in range(chosen.day, source.current.day + 1):
        actions = [decision for decision in source.decisions if decision.day == day]
        demand = source.demand_history[day - 1]
        event = _recorded_event(branch, day)
        snapshot, ledger, accepted = calculate_card_day(
            branch,
            actions,
            demand,
            event=event,
            namespace=source.id if branch.divergence_day is None else branch.id,
        )
        branch.snapshots.append(snapshot)
        branch.ledger.extend(ledger)
        branch.decisions.extend(accepted)
        branch.demand_history.append(demand)
        branch.demand_bps = demand
    return branch


async def replay(
    store: SimulationRuns, source: SimulationRun, request: ReplayRequest, world: World
) -> ReplayResult:
    if source.original_id is not None:
        raise RuleViolation("Open the original run to replay another decision.")
    card = next(
        (record for record in source.card_decisions if record.card_id == request.decision_id),
        None,
    )
    if card is not None:
        if request.alternative is not None:
            raise RuleViolation("Select an alternative card option.")
        branch = replay_card_branch(source, request.decision_id, request.alternative_option_id)
        store.register_branch(branch)
        return ReplayResult(original_run_id=source.id, branch=branch.state(), branch_day=card.day)
    if request.alternative_option_id is not None:
        raise UnknownResource("The run does not contain that applied card decision.")
    chosen = next(
        (decision for decision in source.decisions if decision.id == request.decision_id), None
    )
    if chosen is None:
        raise UnknownResource("The run does not contain that decision.")
    if chosen.day > source.current.day:
        raise RuleViolation("Replay a decision after its day has been simulated.")

    branch = _branch(source, chosen.day)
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
            snapshot, ledger, decisions = calculate_card_day(
                branch, decisions, demand, namespace=source.id, event=_recorded_event(branch, day)
            )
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
            snapshot, ledger, decisions = calculate_card_day(
                branch, decisions, demand, event=_recorded_event(branch, day)
            )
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
                if branch
                and not run.recorded_replay
                and run.divergence_day is not None
                and day > run.divergence_day
                else "recorded",
            )
        )
        event = _recorded_event(run, day)
        if event is not None:
            card = next(card for card in run.decision_cards if card.day == day)
            label = next(option.label for option in card.options if option.id == event.option_id)
            events.append(
                SimulatedEvent(
                    id=card.event_id,
                    day=day,
                    kind=event.draft.kind,
                    summary=f"{card.dialogue} {label}",
                    origin="recorded",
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
