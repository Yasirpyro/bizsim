import json
import zlib
from collections.abc import Callable, Sequence
from typing import Any, cast
from uuid import UUID

from google.api_core.exceptions import Aborted, NotFound
from google.api_core.retry import Retry, if_exception_type
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from pydantic import TypeAdapter

from backend.app.product_runs import SimulationRun, SimulationRuns, Snapshot, UnknownResource
from backend.engine import product, service
from backend.engine.decision_events import DeckEvent
from backend.engine.product import RuleViolation
from backend.schemas.models import (
    Blueprint,
    DecisionCard,
    DecisionRecord,
    DecisionSaved,
    LedgerLine,
)
from backend.schemas.stream import StreamEvent

PART_SIZE = 480_000
MAX_PARTS = 14
blueprint_schema = TypeAdapter(Blueprint)
product_snapshots = TypeAdapter(list[product.Snapshot])
service_snapshots = TypeAdapter(list[service.ServiceSnapshot])
decisions_schema = TypeAdapter(list[DecisionSaved])
ledger_schema = TypeAdapter(list[LedgerLine])
event_schema = TypeAdapter(StreamEvent)
deck_schema = TypeAdapter(list[DeckEvent])
cards_schema = TypeAdapter(list[DecisionCard])
records_schema = TypeAdapter(list[DecisionRecord])
retry_aborted_read = Retry(
    predicate=if_exception_type(Aborted), initial=0.02, maximum=0.1, timeout=0.6
)


def pack(run: SimulationRun) -> bytes:
    data: dict[str, Any] = {
        "blueprint": blueprint_schema.dump_python(run.blueprint, mode="json"),
        "blueprint_id": str(run.blueprint_id),
        "seed": run.seed,
        "decisions": decisions_schema.dump_python(run.decisions, mode="json"),
        "ledger": ledger_schema.dump_python(run.ledger, mode="json"),
        "demand_bps": run.demand_bps,
        "demand_history": run.demand_history,
        "original_id": str(run.original_id) if run.original_id is not None else None,
        "divergence_day": run.divergence_day,
        "recorded_replay": run.recorded_replay,
        "locale": run.locale,
        "deck": deck_schema.dump_python(run.deck, mode="json"),
        "deck_locked": run.deck_locked,
        "applied_events": deck_schema.dump_python(run.applied_events, mode="json"),
        "decision_cards": cards_schema.dump_python(run.decision_cards, mode="json"),
        "card_decisions": records_schema.dump_python(run.card_decisions, mode="json"),
        "pending_card": run.pending_card.model_dump(mode="json") if run.pending_card else None,
        "pending_answer": run.pending_answer.model_dump(mode="json")
        if run.pending_answer
        else None,
    }
    schema: TypeAdapter[Any] = (
        product_snapshots if run.blueprint.model == "product" else service_snapshots
    )
    data["snapshots"] = schema.dump_python(run.snapshots, mode="json")
    return zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


def unpack(identifier: UUID, payload: bytes, state: dict[str, Any]) -> SimulationRun:
    data = json.loads(zlib.decompress(payload))
    blueprint = blueprint_schema.validate_python(data["blueprint"])
    snapshots: Sequence[Snapshot] = (
        product_snapshots.validate_python(data["snapshots"])
        if blueprint.model == "product"
        else service_snapshots.validate_python(data["snapshots"])
    )
    return SimulationRun(
        id=identifier,
        blueprint_id=UUID(data["blueprint_id"]),
        blueprint=blueprint,
        seed=data["seed"],
        snapshots=list(snapshots),
        decisions=decisions_schema.validate_python(data["decisions"]),
        ledger=ledger_schema.validate_python(data["ledger"]),
        demand_bps=data["demand_bps"],
        demand_history=data["demand_history"],
        original_id=UUID(data["original_id"]) if data["original_id"] else None,
        divergence_day=data["divergence_day"],
        recorded_replay=data.get("recorded_replay", False),
        locale=data.get("locale", "en"),
        deck=deck_schema.validate_python(data.get("deck", [])),
        deck_locked=data.get("deck_locked", False),
        applied_events=deck_schema.validate_python(data.get("applied_events", [])),
        decision_cards=cards_schema.validate_python(data.get("decision_cards", [])),
        card_decisions=records_schema.validate_python(data.get("card_decisions", [])),
        pending_card=DecisionCard.model_validate(data["pending_card"])
        if data.get("pending_card")
        else None,
        pending_answer=DecisionRecord.model_validate(data["pending_answer"])
        if data.get("pending_answer")
        else None,
        lease_id=UUID(state["lease_id"]) if state["lease_id"] else None,
        lease_until=state["lease_until"],
        event_count=state["event_count"],
    )


class FirestoreRuns(SimulationRuns):
    stream_poll_seconds = 1.0
    storage_name = "firebase"

    def __init__(self, project: str, database: str = "(default)") -> None:
        super().__init__()
        self.client = firestore.Client(project=project, database=database)
        self.runs = self.client.collection("bizsim_runs")
        self.blueprints = self.client.collection("bizsim_blueprints")
        self.decks = self.client.collection("bizsim_event_decks")

    def saved_deck(self, key: str) -> list[DeckEvent] | None:
        data = self.decks.document(key).get().to_dict()
        return deck_schema.validate_python(data["events"]) if data is not None else None

    def fix_deck(self, key: str, proposal: list[DeckEvent]) -> list[DeckEvent]:
        ref = self.decks.document(key)

        @firestore.transactional
        def choose(transaction: firestore.Transaction) -> list[DeckEvent]:
            data = ref.get(transaction=transaction).to_dict()
            if data is not None:
                return deck_schema.validate_python(data["events"])
            transaction.create(ref, {"events": deck_schema.dump_python(proposal, mode="json")})
            return proposal.copy()

        return cast(
            list[DeckEvent], retry_aborted_read(lambda: choose(self.client.transaction()))()
        )

    def check_storage(self) -> None:
        self.runs.document("_health").get(timeout=4, retry=None)

    def _write_blueprint(self, identifier: UUID, blueprint: Blueprint, *, existing: bool) -> None:
        reference = self.blueprints.document(str(identifier))
        data = {"blueprint": blueprint_schema.dump_python(blueprint, mode="json")}
        try:
            if existing:
                reference.update(data)
            else:
                reference.create(data)
        except NotFound as error:
            raise UnknownResource("Blueprint not found.") from error

    def _read_blueprint(self, identifier: UUID) -> Blueprint:
        data = self.blueprints.document(str(identifier)).get().to_dict()
        if data is None:
            raise UnknownResource("Blueprint not found.")
        return blueprint_schema.validate_python(data["blueprint"])

    def ensure_run(self, identifier: UUID) -> None:
        if not self.runs.document(str(identifier)).get().exists:
            raise UnknownResource("Run not found.")

    def _load(
        self, identifier: UUID, transaction: firestore.Transaction
    ) -> tuple[SimulationRun, bytes, int]:
        reference = self.runs.document(str(identifier))
        state = reference.get(transaction=transaction).to_dict()
        if state is None:
            raise UnknownResource("Run not found.")
        count = int(state["parts"])
        part_collection = reference.collection("bizsim_run_parts")
        refs = [part_collection.document(f"{index:04d}") for index in range(count)]
        parts: dict[str, bytes] = {}
        for part in self.client.get_all(refs, transaction=transaction):
            data = part.to_dict()
            if data is not None:
                parts[part.id] = data["payload"]
        if len(parts) != count:
            raise RuntimeError("The Firestore run archive is incomplete.")
        payload = b"".join(parts[name] for name in sorted(parts))
        return unpack(identifier, payload, state), payload, count

    def _save(
        self,
        transaction: firestore.Transaction | firestore.WriteBatch,
        run: SimulationRun,
        payload: bytes,
        before: bytes | None,
        previous_count: int,
    ) -> None:
        reference = self.runs.document(str(run.id))
        count = (len(payload) + PART_SIZE - 1) // PART_SIZE
        if count > MAX_PARTS:
            raise RuleViolation("The run archive exceeds the supported size.")
        state = {
            "parts": count,
            "lease_id": str(run.lease_id) if run.lease_id is not None else None,
            "lease_until": run.lease_until,
            "event_count": run.event_count,
        }
        if before is None:
            transaction.create(reference, state)
        else:
            transaction.set(reference, state)
        if before != payload:
            collection = reference.collection("bizsim_run_parts")
            for index in range(count):
                start = index * PART_SIZE
                part = payload[start : start + PART_SIZE]
                if before is None or part != before[start : start + PART_SIZE]:
                    transaction.set(collection.document(f"{index:04d}"), {"payload": part})
            for index in range(count, previous_count):
                transaction.delete(collection.document(f"{index:04d}"))
        for event in run.events:
            transaction.create(
                reference.collection("bizsim_events").document(str(event.id)),
                {
                    "id": event.id,
                    "event": event.model_dump(mode="json"),
                },
            )

    def register_branch(self, branch: SimulationRun) -> None:
        transaction = self.client.batch()
        self._save(transaction, branch, pack(branch), None, 0)
        transaction.commit()

    def _change[T](self, identifier: UUID, apply: Callable[[SimulationRun], T]) -> T:
        @firestore.transactional
        def write(transaction: firestore.Transaction) -> T:
            run, before, count = self._load(identifier, transaction)
            original = run.lease_id, run.lease_until, run.event_count
            result = apply(run)
            payload = pack(run)
            if payload != before or original != (run.lease_id, run.lease_until, run.event_count):
                self._save(transaction, run, payload, before, count)
            return result

        # The SDK retries an aborted commit. An abort during the transaction read
        # also needs a fresh transaction so the operation can read current state.
        return cast(T, retry_aborted_read(lambda: write(self.client.transaction()))())

    def _inspect[T](self, identifier: UUID, read: Callable[[SimulationRun], T]) -> T:
        @firestore.transactional
        def inspect(transaction: firestore.Transaction) -> T:
            run, _, _ = self._load(identifier, transaction)
            return read(run)

        return cast(
            T,
            retry_aborted_read(lambda: inspect(self.client.transaction(read_only=True)))(),
        )

    def events(self, identifier: UUID, after: int) -> list[StreamEvent]:
        collection = self.runs.document(str(identifier)).collection("bizsim_events")
        result = collection.where(filter=FieldFilter("id", ">", after)).order_by("id").limit(100)
        events = []
        for snapshot in result.stream():
            data = snapshot.to_dict()
            if data is not None:
                events.append(event_schema.validate_python(data["event"]))
        return events
