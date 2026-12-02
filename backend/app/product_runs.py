from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from secrets import randbits
from threading import Lock
from uuid import UUID, uuid4

from backend.engine import product, service
from backend.engine.product import RuleViolation
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    AdvanceResult,
    Blueprint,
    BlueprintSaved,
    DecisionRequest,
    DecisionSaved,
    LedgerLine,
    ProductBlueprint,
    RunRequest,
    RunState,
)
from backend.schemas.stream import DayAdvanced, EngineApplied, StreamEvent

Snapshot = product.Snapshot | service.ServiceSnapshot


class UnknownResource(LookupError):
    pass


class StaleDay(RuleViolation):
    pass


@dataclass
class SimulationRun:
    id: UUID
    blueprint_id: UUID
    blueprint: Blueprint
    seed: int
    snapshots: list[Snapshot]
    decisions: list[DecisionSaved] = field(default_factory=list)
    ledger: list[LedgerLine] = field(default_factory=list)
    events: list[StreamEvent] = field(default_factory=list)
    advancing: bool = False
    demand_bps: int = 10_000
    demand_history: list[int] = field(default_factory=list)
    original_id: UUID | None = None
    divergence_day: int | None = None

    @property
    def current(self) -> Snapshot:
        return self.snapshots[-1]

    def state(self) -> RunState:
        return RunState(
            id=self.id,
            blueprint_id=self.blueprint_id,
            seed=self.seed,
            day=self.current.day,
            position=self.current.position,
        )

    def calculate(
        self, decisions: list[DecisionSaved], demand_bps: int, ledger_namespace: UUID | None = None
    ) -> tuple[Snapshot, list[LedgerLine]]:
        current = self.current
        actions = [decision.action for decision in decisions]
        if isinstance(self.blueprint, ProductBlueprint) and isinstance(current, product.Snapshot):
            return product.advance(
                current,
                self.blueprint,
                PRODUCT,
                seed=self.seed,
                run_id=ledger_namespace or self.id,
                actions=actions,
                demand_bps=demand_bps,
            )
        if not isinstance(self.blueprint, ProductBlueprint) and isinstance(
            current, service.ServiceSnapshot
        ):
            return service.advance(
                current,
                self.blueprint,
                SERVICE,
                seed=self.seed,
                run_id=ledger_namespace or self.id,
                actions=actions,
                demand_bps=demand_bps,
            )
        raise RuntimeError("The run snapshot does not match its blueprint.")


def initial(blueprint: Blueprint) -> Snapshot:
    if isinstance(blueprint, ProductBlueprint):
        return product.start(blueprint, PRODUCT)
    return service.start(blueprint, SERVICE)


class SimulationRuns:
    def __init__(self) -> None:
        self._lock = Lock()
        self._blueprints: dict[UUID, Blueprint] = {}
        self._runs: dict[UUID, SimulationRun] = {}

    def save_blueprint(
        self, blueprint: Blueprint, identifier: UUID | None = None
    ) -> BlueprintSaved:
        initial(blueprint)
        with self._lock:
            if identifier is not None and identifier not in self._blueprints:
                raise UnknownResource("Blueprint not found.")
            blueprint_id = identifier or uuid4()
            self._blueprints[blueprint_id] = blueprint
            return BlueprintSaved(id=blueprint_id, blueprint=blueprint)

    def create(self, body: RunRequest) -> RunState:
        with self._lock:
            blueprint = self._blueprints.get(body.blueprint_id)
            if blueprint is None:
                raise UnknownResource("Blueprint not found.")
            run = SimulationRun(
                id=uuid4(),
                blueprint_id=body.blueprint_id,
                blueprint=blueprint,
                seed=body.seed if body.seed is not None else randbits(32),
                snapshots=[initial(blueprint)],
            )
            self._runs[run.id] = run
            return run.state()

    def _run(self, identifier: UUID) -> SimulationRun:
        run = self._runs.get(identifier)
        if run is None:
            raise UnknownResource("Run not found.")
        return run

    def decide(self, identifier: UUID, body: DecisionRequest) -> DecisionSaved:
        with self._lock:
            run = self._run(identifier)
            if run.advancing:
                raise RuleViolation("Wait for the current day to finish.")
            if body.day != run.current.day + 1:
                raise RuleViolation("Select the next simulation day.")
            decision = DecisionSaved(id=uuid4(), day=body.day, action=body.action)
            actions = [item for item in run.decisions if item.day == body.day]
            run.calculate([*actions, decision], run.demand_bps)
            run.decisions.append(decision)
            return decision

    def advance(
        self, identifier: UUID, expected_day: int, demand_bps: int | None = None
    ) -> AdvanceResult:
        with self._lock:
            run = self._run(identifier)
            self._check_day(run, expected_day)
            decisions = [item for item in run.decisions if item.day == expected_day + 1]
            demand = run.demand_bps if demand_bps is None else demand_bps
            snapshot, lines = run.calculate(decisions, demand)
            run.demand_bps = demand
            run.demand_history.append(demand)
            run.snapshots.append(snapshot)
            run.ledger.extend(lines)
            state = run.state()
            run.events.append(
                EngineApplied(
                    id=len(run.events) + 1,
                    run_id=identifier,
                    day=state.day,
                    type="engine_applied",
                    run=state,
                    ledger=lines,
                )
            )
            run.events.append(
                DayAdvanced(
                    id=len(run.events) + 1,
                    run_id=identifier,
                    day=state.day,
                    type="day_advanced",
                    run=state,
                )
            )
            return AdvanceResult(run=state, ledger=lines, decisions=decisions)

    def capture(self, identifier: UUID) -> SimulationRun:
        with self._lock:
            run = self._run(identifier)
            return SimulationRun(
                id=run.id,
                blueprint_id=run.blueprint_id,
                blueprint=run.blueprint,
                seed=run.seed,
                snapshots=run.snapshots.copy(),
                decisions=run.decisions.copy(),
                ledger=run.ledger.copy(),
                demand_bps=run.demand_bps,
                demand_history=run.demand_history.copy(),
                original_id=run.original_id,
                divergence_day=run.divergence_day,
            )

    def register_branch(self, branch: SimulationRun) -> None:
        with self._lock:
            self._runs[branch.id] = branch

    def events(self, identifier: UUID, after: int) -> list[StreamEvent]:
        with self._lock:
            return self._run(identifier).events[after:]

    def emit(self, identifier: UUID, make_event: Callable[[int], StreamEvent]) -> None:
        with self._lock:
            run = self._run(identifier)
            run.events.append(make_event(len(run.events) + 1))

    @contextmanager
    def reserve(
        self, identifier: UUID, expected_day: int
    ) -> Iterator[tuple[RunState, list[LedgerLine]]]:
        with self._lock:
            run = self._run(identifier)
            self._check_day(run, expected_day)
            if run.advancing:
                raise StaleDay("The current day is already running.")
            run.advancing = True
            context = run.state(), run.ledger[-12:]
        try:
            yield context
        finally:
            with self._lock:
                run.advancing = False

    @staticmethod
    def _check_day(run: SimulationRun, expected_day: int) -> None:
        if run.original_id is not None:
            raise StaleDay("Replay results are read-only.")
        if run.current.day != expected_day:
            raise StaleDay("The run day changed. Restart the preview to continue.")
        if run.current.day == 30:
            raise StaleDay("This run already finished.")
