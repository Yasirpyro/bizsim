from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from secrets import randbits
from threading import Lock
from time import time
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
    RunSession,
    RunState,
)
from backend.schemas.stream import DayAdvanced, EngineApplied, StreamEvent

Snapshot = product.Snapshot | service.ServiceSnapshot
active_lease: ContextVar[tuple[UUID, UUID] | None] = ContextVar("active_run_lease", default=None)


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
    event_count: int = 0
    lease_id: UUID | None = None
    lease_until: float = 0
    demand_bps: int = 10_000
    demand_history: list[int] = field(default_factory=list)
    original_id: UUID | None = None
    divergence_day: int | None = None

    def publish(self, make_event: Callable[[int], StreamEvent]) -> None:
        self.events.append(make_event(self.event_count + 1))
        self.event_count += 1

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
    stream_poll_seconds = 0.25
    storage_name = "memory"

    def __init__(self) -> None:
        self._lock = Lock()
        self._blueprints: dict[UUID, Blueprint] = {}
        self._runs: dict[UUID, SimulationRun] = {}

    def save_blueprint(
        self, blueprint: Blueprint, identifier: UUID | None = None
    ) -> BlueprintSaved:
        initial(blueprint)
        blueprint_id = identifier or uuid4()
        self._write_blueprint(blueprint_id, blueprint, existing=identifier is not None)
        return BlueprintSaved(id=blueprint_id, blueprint=blueprint)

    def create(self, body: RunRequest) -> RunState:
        blueprint = self._read_blueprint(body.blueprint_id)
        run = SimulationRun(
            id=uuid4(),
            blueprint_id=body.blueprint_id,
            blueprint=blueprint,
            seed=body.seed if body.seed is not None else randbits(32),
            snapshots=[initial(blueprint)],
        )
        self.register_branch(run)
        return run.state()

    def _write_blueprint(self, identifier: UUID, blueprint: Blueprint, *, existing: bool) -> None:
        with self._lock:
            if existing and identifier not in self._blueprints:
                raise UnknownResource("Blueprint not found.")
            self._blueprints[identifier] = blueprint

    def _read_blueprint(self, identifier: UUID) -> Blueprint:
        with self._lock:
            blueprint = self._blueprints.get(identifier)
            if blueprint is None:
                raise UnknownResource("Blueprint not found.")
            return blueprint

    def _run(self, identifier: UUID) -> SimulationRun:
        run = self._runs.get(identifier)
        if run is None:
            raise UnknownResource("Run not found.")
        return run

    def _change[T](self, identifier: UUID, apply: Callable[[SimulationRun], T]) -> T:
        with self._lock:
            return apply(self._run(identifier))

    def _inspect[T](self, identifier: UUID, read: Callable[[SimulationRun], T]) -> T:
        return self._change(identifier, read)

    def check_storage(self) -> None:
        return

    def decide(self, identifier: UUID, body: DecisionRequest) -> DecisionSaved:
        decision = DecisionSaved(id=uuid4(), day=body.day, action=body.action)

        def save(run: SimulationRun) -> DecisionSaved:
            if run.lease_id is not None and run.lease_until > time():
                raise RuleViolation("Wait for the current day to finish.")
            if run.original_id is not None:
                raise RuleViolation("Replay results are read-only.")
            if body.day != run.current.day + 1:
                raise RuleViolation("Select the next simulation day.")
            actions = [item for item in run.decisions if item.day == body.day]
            run.calculate([*actions, decision], run.demand_bps)
            run.decisions.append(decision)
            return decision

        return self._change(identifier, save)

    def advance(
        self, identifier: UUID, expected_day: int, demand_bps: int | None = None
    ) -> AdvanceResult:
        def simulate(run: SimulationRun) -> AdvanceResult:
            self._check_lease(run)
            self._check_day(run, expected_day)
            decisions = [item for item in run.decisions if item.day == expected_day + 1]
            demand = run.demand_bps if demand_bps is None else demand_bps
            snapshot, lines = run.calculate(decisions, demand)
            run.demand_bps = demand
            run.demand_history.append(demand)
            run.snapshots.append(snapshot)
            run.ledger.extend(lines)
            state = run.state()
            run.publish(
                lambda index: EngineApplied(
                    id=index,
                    run_id=identifier,
                    day=state.day,
                    type="engine_applied",
                    run=state,
                    ledger=lines,
                )
            )
            run.publish(
                lambda index: DayAdvanced(
                    id=index,
                    run_id=identifier,
                    day=state.day,
                    type="day_advanced",
                    run=state,
                )
            )
            return AdvanceResult(run=state, ledger=lines, decisions=decisions)

        return self._change(identifier, simulate)

    def capture(self, identifier: UUID) -> SimulationRun:
        def copy(run: SimulationRun) -> SimulationRun:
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

        return self._inspect(identifier, copy)

    def restore(self, identifier: UUID) -> RunSession:
        run = self.capture(identifier)
        days = [
            AdvanceResult(
                run=RunState(
                    id=run.id,
                    blueprint_id=run.blueprint_id,
                    seed=run.seed,
                    day=snapshot.day,
                    position=snapshot.position,
                ),
                ledger=[line for line in run.ledger if line.day == snapshot.day],
                decisions=[decision for decision in run.decisions if decision.day == snapshot.day],
            )
            for snapshot in run.snapshots
        ]
        pending = [decision for decision in run.decisions if decision.day > run.current.day]
        return RunSession(blueprint=run.blueprint, days=days, pending_decisions=pending)

    def register_branch(self, branch: SimulationRun) -> None:
        with self._lock:
            self._runs[branch.id] = branch

    def events(self, identifier: UUID, after: int) -> list[StreamEvent]:
        with self._lock:
            return self._run(identifier).events[after:]

    def emit(self, identifier: UUID, make_event: Callable[[int], StreamEvent]) -> None:
        def send(run: SimulationRun) -> None:
            self._check_lease(run)
            run.publish(make_event)

        self._change(identifier, send)

    def emit_buffered(self, identifier: UUID, events: list[StreamEvent]) -> None:
        def send(run: SimulationRun) -> None:
            self._check_lease(run)
            ordered = [
                event.model_copy(update={"id": run.event_count + offset})
                for offset, event in enumerate(events, 1)
            ]
            run.events.extend(ordered)
            run.event_count += len(ordered)

        self._change(identifier, send)

    def ensure_run(self, identifier: UUID) -> None:
        with self._lock:
            self._run(identifier)

    @contextmanager
    def reserve(
        self, identifier: UUID, expected_day: int
    ) -> Iterator[tuple[RunState, list[LedgerLine]]]:
        lease_id = uuid4()

        def claim(run: SimulationRun) -> tuple[RunState, list[LedgerLine]]:
            self._check_day(run, expected_day)
            if run.lease_id is not None and run.lease_until > time():
                raise StaleDay("The current day is already running.")
            run.lease_id = lease_id
            run.lease_until = time() + 120
            return run.state(), run.ledger[-12:]

        def release(run: SimulationRun) -> None:
            if run.lease_id == lease_id:
                run.lease_id = None
                run.lease_until = 0

        context = self._change(identifier, claim)
        marker = active_lease.set((identifier, lease_id))
        try:
            yield context
        finally:
            active_lease.reset(marker)
            self._change(identifier, release)

    @staticmethod
    def _check_lease(run: SimulationRun) -> None:
        owner = active_lease.get()
        if owner is not None and (owner != (run.id, run.lease_id) or run.lease_until <= time()):
            raise StaleDay("The simulation lease expired.")
        if owner is None and run.lease_id is not None and run.lease_until > time():
            raise StaleDay("The current day is already running.")

    @staticmethod
    def _check_day(run: SimulationRun, expected_day: int) -> None:
        if run.original_id is not None:
            raise StaleDay("Replay results are read-only.")
        if run.current.day != expected_day:
            raise StaleDay("The run day changed. Restart the preview to continue.")
        if run.current.day == 30:
            raise StaleDay("This run already finished.")
