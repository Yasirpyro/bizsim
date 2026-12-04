import unittest
from os import getenv
from unittest.mock import patch
from uuid import UUID, uuid4

from google.api_core.exceptions import Aborted
from google.cloud import firestore

from backend.app.firestore_runs import FirestoreRuns, pack, unpack
from backend.app.product_runs import SimulationRun, StaleDay, active_lease, initial
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import DecisionRequest, Marketing, RunRequest


class FirestoreArchiveTests(unittest.TestCase):
    def test_snapshots_round_trip_for_both_scenarios(self) -> None:
        for blueprint in (PRODUCT.blueprint, SERVICE.blueprint):
            with self.subTest(model=blueprint.model):
                run = SimulationRun(uuid4(), uuid4(), blueprint, 2026, [initial(blueprint)])
                snapshot, ledger = run.calculate([], 8500)
                run.snapshots.append(snapshot)
                run.ledger.extend(ledger)
                run.demand_history.append(8500)
                restored = unpack(
                    run.id,
                    pack(run),
                    {
                        "lease_id": None,
                        "lease_until": 0,
                        "event_count": 2,
                    },
                )
                self.assertEqual(restored.snapshots, run.snapshots)
                self.assertEqual(restored.ledger, run.ledger)
                self.assertEqual(restored.demand_history, [8500])
                self.assertEqual(restored.event_count, 2)


@unittest.skipUnless(getenv("FIRESTORE_EMULATOR_HOST"), "Requires the Firestore emulator")
class FirestoreEmulatorTests(unittest.TestCase):
    def test_aborted_archive_read_retries_and_commits_once(self) -> None:
        store = FirestoreRuns(getenv("FIREBASE_PROJECT_ID", "demo-bizsim"))
        blueprint = store.save_blueprint(PRODUCT.blueprint)
        run = store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        load = store._load
        count = 0

        def read(
            identifier: UUID, transaction: firestore.Transaction
        ) -> tuple[SimulationRun, bytes, int]:
            nonlocal count
            count += 1
            if count == 1:
                raise Aborted("Contended read")  # type: ignore[no-untyped-call]
            return load(identifier, transaction)

        with store.reserve(run.id, 0):
            with patch.object(store, "_load", side_effect=read):
                result = store.advance(run.id, 0)
        self.assertEqual(count, 2)
        self.assertEqual(result.run.day, 1)
        self.assertEqual(
            [event.type for event in store.events(run.id, 0)], ["engine_applied", "day_advanced"]
        )

    def test_run_and_event_cursor_persist_across_clients(self) -> None:
        project = getenv("FIREBASE_PROJECT_ID", "demo-bizsim")
        first, second = FirestoreRuns(project), FirestoreRuns(project)
        blueprint = first.save_blueprint(PRODUCT.blueprint)
        run = second.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        first.decide(
            run.id,
            DecisionRequest(
                day=1,
                action=Marketing(kind="set_marketing", channel="paid_ads", spend_pkr=100),
            ),
        )
        with first.reserve(run.id, 0):
            other = active_lease.set(None)
            try:
                with self.assertRaises(StaleDay), second.reserve(run.id, 0):
                    self.fail("The second request acquired an active lease.")
            finally:
                active_lease.reset(other)
            committed = first.advance(run.id, 0, 8500)
        archived = second.capture(run.id)
        self.assertEqual(archived.state(), committed.run)
        self.assertEqual(archived.ledger, committed.ledger)
        self.assertEqual(archived.demand_history, [8500])
        self.assertEqual([event.type for event in second.events(run.id, 1)], ["day_advanced"])
        with second.reserve(run.id, 1):
            continued = second.advance(run.id, 1)
        self.assertEqual(first.capture(run.id).state(), continued.run)
        self.assertEqual([event.id for event in first.events(run.id, 0)], [1, 2, 3, 4])
        restored = second.restore(run.id)
        self.assertEqual(restored.days[0].run.day, 0)
        self.assertEqual(restored.days[1].decisions, committed.decisions)
        self.assertEqual(restored.days[-1].run, continued.run)
        self.assertEqual(restored.pending_decisions, [])
