"""Prefetch bounded agent calls without delaying a simulation request."""

import asyncio
import contextvars
import hashlib
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field, replace
from time import monotonic
from typing import Any
from uuid import UUID

from backend.agents.coach_tools import decision_review, get_ledger, weekly_review
from backend.agents.controller import CHECKPOINTS, COACH_CHECKPOINTS, coach, world
from backend.app.product_runs import SimulationRun, SimulationRuns, StaleDay
from backend.schemas.models import DecisionRecord, LedgerLine, RunState
from backend.schemas.stream import AgentCallStarted, AgentMessage, StreamEvent, ValidationResult

logger = logging.getLogger(__name__)


def state_hash(state: RunState, ledger: list[LedgerLine]) -> str:
    payload = state.model_dump_json() + "".join(line.model_dump_json() for line in ledger)
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass
class BufferedEvents:
    events: list[StreamEvent] = field(default_factory=list)

    def emit(self, identifier: UUID, make_event: Callable[[int], StreamEvent]) -> None:
        event = make_event(1)
        if event.run_id != identifier:
            raise ValueError("The agent event belongs to a different run.")
        self.events.append(event)


class BackgroundAgents:
    def __init__(self) -> None:
        self.tasks: set[asyncio.Task[None]] = set()
        self.scheduled: set[tuple[UUID, int, str]] = set()
        self.world_results: dict[tuple[UUID, int], int] = {}
        self.last_seen: dict[UUID, float] = {}

    def _expire(self, identifier: UUID, day: int) -> None:
        self.last_seen[identifier] = monotonic()
        expired = {run_id for run_id, seen in self.last_seen.items() if monotonic() - seen > 1800}
        if len(self.last_seen) > 128:
            expired.update(sorted(self.last_seen, key=lambda run_id: self.last_seen[run_id])[:-128])
        self.scheduled = {
            key
            for key in self.scheduled
            if key[0] not in expired and not (key[0] == identifier and key[1] < day)
        }
        self.world_results = {
            key: value
            for key, value in self.world_results.items()
            if key[0] not in expired and not (key[0] == identifier and key[1] <= day)
        }
        for run_id in expired:
            self.last_seen.pop(run_id, None)

    def start(self, store: SimulationRuns, run: SimulationRun) -> None:
        self._expire(run.id, run.current.day)
        self._schedule_world(store, run)
        self._schedule_forecast(store, run)

    def demand(self, identifier: UUID, day: int, *, consume: bool = True) -> int | None:
        key = (identifier, day)
        return self.world_results.pop(key, None) if consume else self.world_results.get(key)

    def after_advance(self, store: SimulationRuns, run: SimulationRun, *, decision: bool) -> None:
        self._expire(run.id, run.current.day)
        self._schedule_world(store, run)
        self._schedule_forecast(store, run)
        if run.current.day in COACH_CHECKPOINTS:
            self._schedule_coach(store, run)
        if decision:
            for record in run.card_decisions:
                if record.day == run.current.day:
                    self._schedule_coach(store, run, record=record)

    def _schedule_world(self, store: SimulationRuns, run: SimulationRun) -> None:
        if run.deck:
            return
        target = run.current.day + 1
        if target not in CHECKPOINTS:
            return
        key = (run.id, target, "world")
        if key in self.scheduled:
            return
        self.scheduled.add(key)

        async def run_world() -> None:
            buffer = BufferedEvents()
            demand = await world(buffer, run.state(), run.ledger[-12:])
            current = await asyncio.to_thread(store.capture, run.id)
            if current.current.day < target:
                self.world_results[(run.id, target)] = demand
            await self._publish(store, run.id, target, buffer)

        self._track(run_world())

    def _schedule_forecast(self, store: SimulationRuns, run: SimulationRun) -> None:
        target = run.current.day + 1
        if target not in COACH_CHECKPOINTS:
            return
        pending = [decision for decision in run.decisions if decision.day == target]
        try:
            snapshot, ledger = run.calculate(pending, run.demand_bps)
        except ValueError:
            return
        forecast = replace(run, snapshots=[*run.snapshots, snapshot], ledger=[*run.ledger, *ledger])
        self._schedule_coach(store, forecast)

    def _schedule_coach(
        self, store: SimulationRuns, run: SimulationRun, *, record: DecisionRecord | None = None
    ) -> None:
        state = run.state()
        day_ledger = get_ledger(run, state.day, state.day)
        fingerprint = state_hash(state, day_ledger) if record is None else None
        purpose = f"decision:{record.card_id}" if record is not None else f"weekly:{fingerprint}"
        key = (state.id, state.day, purpose)
        if key in self.scheduled:
            return
        self.scheduled.add(key)

        async def run_coach() -> None:
            buffer = BufferedEvents()
            review = (
                await asyncio.to_thread(decision_review, run, record)
                if record is not None
                else weekly_review(run)
            )
            await coach(buffer, state, day_ledger, review, run.locale)
            await self._publish(store, state.id, state.day, buffer, expected=fingerprint)

        self._track(run_coach())

    def _track(self, coroutine: Coroutine[Any, Any, None]) -> None:
        async def run() -> None:
            try:
                await coroutine
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Background agent work failed.")

        task = asyncio.create_task(run(), context=contextvars.Context())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _publish(
        self,
        store: SimulationRuns,
        identifier: UUID,
        day: int,
        buffer: BufferedEvents,
        *,
        expected: str | None = None,
    ) -> None:
        deadline = monotonic() + 120
        late = None
        while monotonic() < deadline:
            snapshot = await asyncio.to_thread(store.capture, identifier)
            if late is None:
                late = snapshot.current.day >= day
            if expected is not None:
                if snapshot.current.day < day:
                    await asyncio.sleep(0.1)
                    continue
                recorded = snapshot.snapshots[day]
                recorded_state = snapshot.state().model_copy(
                    update={"day": day, "position": recorded.position}
                )
                entries = [line for line in snapshot.ledger if line.day == day]
                if state_hash(recorded_state, entries) != expected:
                    buffer.events[:] = [
                        event
                        for event in buffer.events
                        if isinstance(event, (AgentCallStarted, ValidationResult))
                    ]
                expected = None
            try:
                events = [
                    event.model_copy(update={"late": late})
                    if isinstance(event, AgentMessage)
                    else event
                    for event in buffer.events
                ]
                if events:
                    await asyncio.to_thread(store.emit_buffered, identifier, events)
                return
            except StaleDay:
                await asyncio.sleep(0.05)
        logger.warning("Agent events could not be published before the lease deadline.")

    async def drain(self) -> None:
        while self.tasks:
            await asyncio.gather(*tuple(self.tasks))

    async def stop(self) -> None:
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


background_agents = BackgroundAgents()
