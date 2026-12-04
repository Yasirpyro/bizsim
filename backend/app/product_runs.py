from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from secrets import randbits
from threading import Lock
from time import time
from uuid import UUID, uuid4, uuid5

from backend.engine import decision_events, product, service
from backend.engine.decision_events import DECK_DAYS, DECK_VERSION, DeckEvent, SelectedEvent
from backend.engine.idea_assumptions import normalize_idea_blueprint, validate_run_assumptions
from backend.engine.product import RuleViolation
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    AdvanceResult,
    Blueprint,
    BlueprintSaved,
    CardAnswer,
    DecisionCard,
    DecisionRecord,
    DecisionRequest,
    DecisionSaved,
    LedgerLine,
    Locale,
    ProductBlueprint,
    RunRequest,
    RunSession,
    RunState,
)
from backend.schemas.stream import (
    DayAdvanced,
    DecisionApplied,
    DecisionRequired,
    EngineApplied,
    StreamEvent,
)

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
    recorded_replay: bool = False
    locale: Locale = "en"
    deck: list[DeckEvent] = field(default_factory=list)
    deck_locked: bool = False
    applied_events: list[DeckEvent] = field(default_factory=list)
    decision_cards: list[DecisionCard] = field(default_factory=list)
    card_decisions: list[DecisionRecord] = field(default_factory=list)
    pending_card: DecisionCard | None = None
    pending_answer: DecisionRecord | None = None

    def publish(self, make_event: Callable[[int], StreamEvent]) -> None:
        self.events.append(make_event(self.event_count + 1))
        self.event_count += 1

    @property
    def current(self) -> Snapshot:
        return self.snapshots[-1]

    @property
    def outstanding_card(self) -> DecisionCard | None:
        return self.pending_card if self.pending_answer is None else None

    @property
    def deck_key(self) -> str:
        return f"{DECK_VERSION}:{self.blueprint.model}:{self.seed}:{self.locale}"

    def upcoming_event(self) -> DeckEvent | None:
        day = self.current.day + 1
        event = next((event for event in self.deck if event.day == day), None)
        if event is None:
            return None
        return decision_events.adaptive_event(
            self.blueprint.model, event, self.decision_cards, self.card_decisions, self.deck
        )

    def state(self) -> RunState:
        return RunState(
            id=self.id,
            blueprint_id=self.blueprint_id,
            seed=self.seed,
            day=self.current.day,
            position=self.current.position,
        )

    def calculate(
        self,
        decisions: list[DecisionSaved],
        demand_bps: int,
        ledger_namespace: UUID | None = None,
        *,
        event: SelectedEvent | None = None,
    ) -> tuple[Snapshot, list[LedgerLine]]:
        current = self.current
        actions = [decision.action for decision in decisions]
        namespace = ledger_namespace or self.id
        if isinstance(self.blueprint, ProductBlueprint) and isinstance(current, product.Snapshot):
            if event:
                return decision_events.advance_product(
                    current,
                    self.blueprint,
                    event,
                    identifier=namespace,
                    seed=self.seed,
                    actions=actions,
                    demand=demand_bps,
                )
            return product.advance(
                current,
                self.blueprint,
                PRODUCT,
                seed=self.seed,
                run_id=namespace,
                actions=actions,
                demand_bps=demand_bps,
            )
        if not isinstance(self.blueprint, ProductBlueprint) and isinstance(
            current, service.ServiceSnapshot
        ):
            if event:
                return decision_events.advance_service(
                    current,
                    self.blueprint,
                    event,
                    identifier=namespace,
                    seed=self.seed,
                    actions=actions,
                    demand=demand_bps,
                )
            return service.advance(
                current,
                self.blueprint,
                SERVICE,
                seed=self.seed,
                run_id=namespace,
                actions=actions,
                demand_bps=demand_bps,
            )
        raise RuntimeError("The run snapshot does not match its blueprint.")


def calculate_card_day(
    run: SimulationRun,
    decisions: list[DecisionSaved],
    demand: int,
    *,
    event: SelectedEvent | None,
    namespace: UUID | None = None,
) -> tuple[Snapshot, list[LedgerLine], list[DecisionSaved]]:
    """Retain compatible operational actions when the event changes available resources."""
    try:
        snapshot, ledger = run.calculate(decisions, demand, namespace, event=event)
    except RuleViolation:
        snapshot, ledger = run.calculate([], demand, namespace, event=event)
    else:
        return snapshot, ledger, decisions
    accepted: list[DecisionSaved] = []
    skipped: list[LedgerLine] = []
    for decision in decisions:
        try:
            snapshot, ledger = run.calculate([*accepted, decision], demand, namespace, event=event)
        except RuleViolation:
            skipped.append(
                LedgerLine(
                    id=uuid5(namespace or run.id, f"{decision.day}:skipped:{decision.id}"),
                    day=decision.day,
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


def preview_option(
    state: SimulationRun, card: DeckEvent, option_id: str, *, baseline_cash: int | None = None
) -> int:
    """Compute the seven-day cash delta versus no intervention from this card."""
    option = decision_events.selected_event(state.blueprint.model, card, option_id)
    baseline = _forecast_cash(state, card.day, None) if baseline_cash is None else baseline_cash
    return _forecast_cash(state, card.day, option) - baseline


def _forecast_cash(state: SimulationRun, day: int, event: SelectedEvent | None) -> int:
    forecast = replace(state, snapshots=[state.current])
    for target in range(day, min(30, day + 6) + 1):
        actions = [decision for decision in state.decisions if decision.day == target]
        snapshot, _, _ = calculate_card_day(
            forecast,
            actions,
            state.demand_bps,
            event=event if target == day else None,
        )
        forecast.snapshots.append(snapshot)
    return forecast.current.position.cash_pkr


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
        self._decks: dict[str, list[DeckEvent]] = {}

    def save_blueprint(
        self, blueprint: Blueprint, identifier: UUID | None = None
    ) -> BlueprintSaved:
        blueprint = normalize_idea_blueprint(blueprint)
        initial(blueprint)
        blueprint_id = identifier or uuid4()
        self._write_blueprint(blueprint_id, blueprint, existing=identifier is not None)
        return BlueprintSaved(id=blueprint_id, blueprint=blueprint)

    def create(self, body: RunRequest) -> RunState:
        blueprint = self._read_blueprint(body.blueprint_id)
        validate_run_assumptions(blueprint)
        seed = body.seed if body.seed is not None else randbits(32)
        run = SimulationRun(
            id=uuid4(),
            blueprint_id=body.blueprint_id,
            blueprint=blueprint,
            seed=seed,
            snapshots=[initial(blueprint)],
            locale=body.locale,
            deck=decision_events.scripted_deck(blueprint.model, seed, body.locale),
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

    def saved_deck(self, key: str) -> list[DeckEvent] | None:
        with self._lock:
            deck = self._decks.get(key)
            return deck.copy() if deck is not None else None

    def fix_deck(self, key: str, proposal: list[DeckEvent]) -> list[DeckEvent]:
        with self._lock:
            return self._decks.setdefault(key, proposal.copy()).copy()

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
        self,
        identifier: UUID,
        expected_day: int,
        demand_bps: int | None = None,
        *,
        auto_default: bool = False,
    ) -> AdvanceResult:
        canonical_deck: list[DeckEvent] | None = None
        if expected_day + 1 == DECK_DAYS[0]:
            captured = self.capture(identifier)
            self._check_day(captured, expected_day)
            if captured.deck and not captured.deck_locked:
                canonical_deck = self.fix_deck(captured.deck_key, captured.deck)

        def simulate(run: SimulationRun) -> AdvanceResult:
            self._check_lease(run)
            self._check_day(run, expected_day)
            if canonical_deck is not None and not run.deck_locked:
                run.deck = canonical_deck
                run.deck_locked = True
            upcoming = run.upcoming_event()
            applied: list[DecisionRecord] = []
            card = None
            event = None
            if upcoming is not None:
                card = self._require_card(run, upcoming)
                record = run.pending_answer
                if record is None and not auto_default:
                    return AdvanceResult(
                        run=run.state(), ledger=[], decisions=[], pending_card=card
                    )
                if record is None:
                    record = DecisionRecord(
                        card_id=card.id,
                        option_id=card.default_option_id,
                        day=card.day,
                        source="auto_default",
                    )
                applied.append(record)
                event = decision_events.selected_event(
                    run.blueprint.model, upcoming, record.option_id
                )

            decisions = [item for item in run.decisions if item.day == expected_day + 1]
            demand = run.demand_bps if demand_bps is None else demand_bps
            if event:
                snapshot, lines, decisions = calculate_card_day(run, decisions, demand, event=event)
                run.decisions = [
                    decision for decision in run.decisions if decision.day != expected_day + 1
                ] + decisions
            else:
                snapshot, lines = run.calculate(decisions, demand)
            run.demand_bps = demand
            run.demand_history.append(demand)
            run.snapshots.append(snapshot)
            run.ledger.extend(lines)
            state = run.state()
            if card is not None and upcoming is not None:
                run.applied_events.append(upcoming)
                run.decision_cards.append(card)
                run.card_decisions.extend(applied)
                run.pending_card = None
                run.pending_answer = None
                run.publish(
                    lambda index: DecisionApplied(
                        id=index,
                        run_id=identifier,
                        day=state.day,
                        type="decision_applied",
                        decision=applied[0],
                    )
                )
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
            return AdvanceResult(
                run=state,
                ledger=lines,
                decisions=decisions,
                decision_records=applied,
            )

        return self._change(identifier, simulate)

    @staticmethod
    def _require_card(run: SimulationRun, event: DeckEvent) -> DecisionCard:
        card = run.pending_card
        if card is None:
            baseline = _forecast_cash(run, event.day, None)
            spec = decision_events.CARD_TYPES[run.blueprint.model][event.kind]
            previews = {
                option.id: preview_option(run, event, option.id, baseline_cash=baseline)
                for option in spec.options
            }
            card = decision_events.decision_card(
                run.blueprint.model,
                run.id,
                event,
                run.locale,
                previews,
            )
            run.pending_card = card
            run.publish(
                lambda index: DecisionRequired(
                    id=index,
                    run_id=run.id,
                    day=event.day,
                    type="decision_required",
                    card=card,
                )
            )
        return card

    def answer_card(self, identifier: UUID, answer: CardAnswer) -> DecisionRecord:
        def save(run: SimulationRun) -> DecisionRecord:
            self._check_lease(run)
            if run.original_id is not None:
                raise RuleViolation("Replay results are read-only.")
            previous = next(
                (record for record in run.card_decisions if record.card_id == answer.card_id), None
            )
            if previous is not None:
                if previous.option_id != answer.option_id:
                    raise RuleViolation("This decision already applied. Use replay to change it.")
                return previous
            card = run.pending_card
            if card is None or card.id != answer.card_id:
                raise UnknownResource("This run does not have that pending card.")
            if not any(option.id == answer.option_id for option in card.options):
                raise RuleViolation("Select a listed card option.")
            if run.pending_answer is not None:
                if run.pending_answer.option_id != answer.option_id:
                    raise RuleViolation("This card already has an answer.")
                return run.pending_answer
            run.pending_answer = DecisionRecord(
                card_id=card.id,
                option_id=answer.option_id,
                day=card.day,
                source="user",
            )
            return run.pending_answer

        return self._change(identifier, save)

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
                recorded_replay=run.recorded_replay,
                locale=run.locale,
                deck=run.deck.copy(),
                deck_locked=run.deck_locked,
                applied_events=run.applied_events.copy(),
                decision_cards=run.decision_cards.copy(),
                card_decisions=run.card_decisions.copy(),
                pending_card=run.pending_card,
                pending_answer=run.pending_answer,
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
                decision_records=[
                    record for record in run.card_decisions if record.day == snapshot.day
                ],
            )
            for snapshot in run.snapshots
        ]
        pending = [decision for decision in run.decisions if decision.day > run.current.day]
        return RunSession(
            blueprint=run.blueprint,
            days=days,
            pending_decisions=pending,
            pending_card=run.outstanding_card,
        )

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
