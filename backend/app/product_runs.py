from dataclasses import dataclass, field
from secrets import randbits
from threading import Lock
from uuid import UUID, uuid4

from backend.engine.product import RuleViolation, Snapshot, advance, start
from backend.scenarios.config import PRODUCT
from backend.schemas.models import (
    AdvanceResult,
    BlueprintSaved,
    DecisionRequest,
    DecisionSaved,
    LedgerLine,
    ProductBlueprint,
    RunRequest,
    RunState,
)


class UnknownResource(LookupError):
    pass


class StaleDay(RuleViolation):
    pass


@dataclass
class ProductRun:
    id: UUID
    blueprint_id: UUID
    blueprint: ProductBlueprint
    seed: int
    snapshots: list[Snapshot]
    decisions: list[DecisionSaved] = field(default_factory=list)
    ledger: list[LedgerLine] = field(default_factory=list)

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

    def calculate(self, decisions: list[DecisionSaved]) -> tuple[Snapshot, list[LedgerLine]]:
        return advance(
            self.current,
            self.blueprint,
            PRODUCT,
            seed=self.seed,
            run_id=self.id,
            actions=[decision.action for decision in decisions],
        )


class ProductRuns:
    def __init__(self) -> None:
        self._lock = Lock()
        self._blueprints: dict[UUID, ProductBlueprint] = {}
        self._runs: dict[UUID, ProductRun] = {}

    def save_blueprint(
        self, blueprint: ProductBlueprint, identifier: UUID | None = None
    ) -> BlueprintSaved:
        start(blueprint, PRODUCT)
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
            run = ProductRun(
                id=uuid4(),
                blueprint_id=body.blueprint_id,
                blueprint=blueprint,
                seed=body.seed if body.seed is not None else randbits(32),
                snapshots=[start(blueprint, PRODUCT)],
            )
            self._runs[run.id] = run
            return run.state()

    def _run(self, identifier: UUID) -> ProductRun:
        run = self._runs.get(identifier)
        if run is None:
            raise UnknownResource("Run not found.")
        return run

    def decide(self, identifier: UUID, body: DecisionRequest) -> DecisionSaved:
        with self._lock:
            run = self._run(identifier)
            if body.day != run.current.day + 1:
                raise RuleViolation("Select the next simulation day.")
            decision = DecisionSaved(id=uuid4(), day=body.day, action=body.action)
            actions = [item for item in run.decisions if item.day == body.day]
            run.calculate([*actions, decision])
            run.decisions.append(decision)
            return decision

    def advance(self, identifier: UUID, expected_day: int) -> AdvanceResult:
        with self._lock:
            run = self._run(identifier)
            if run.current.day != expected_day:
                raise StaleDay("The run day changed. Restart the preview to continue.")
            if run.current.day == 30:
                raise StaleDay("This run already finished.")
            decisions = [item for item in run.decisions if item.day == expected_day + 1]
            snapshot, lines = run.calculate(decisions)
            run.snapshots.append(snapshot)
            run.ledger.extend(lines)
            return AdvanceResult(run=run.state(), ledger=lines, decisions=decisions)
