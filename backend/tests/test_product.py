import unittest
from uuid import UUID

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.app.product_runs import SimulationRuns, StaleDay
from backend.engine.product import advance, start
from backend.scenarios.config import PRODUCT
from backend.schemas.models import Action, DecisionRequest, Delivery, RunRequest, StockPurchase

RUN_ID = UUID(int=1)


class ProductEngineTests(unittest.TestCase):
    @given(st.integers(min_value=0, max_value=2**32 - 1))
    @settings(max_examples=24, deadline=None)
    def test_invariants_and_determinism_for_all_30_days(self, seed: int) -> None:
        blueprint = PRODUCT.blueprint
        previous = start(blueprint, PRODUCT)
        for day in range(1, 31):
            actions: list[Action] = []
            if day % 5 == 0:
                actions.append(
                    StockPurchase(
                        kind="buy_stock",
                        product_id="tee",
                        supplier_id="default",
                        quantity=30,
                        payment="credit",
                    )
                )
            current, ledger = advance(
                previous, blueprint, PRODUCT, seed=seed, run_id=RUN_ID, actions=actions
            )
            self.assertEqual(
                (current, ledger),
                advance(previous, blueprint, PRODUCT, seed=seed, run_id=RUN_ID, actions=actions),
            )
            self.assertEqual(current.day, day)
            position = current.position
            self.assertEqual(
                position.cash_pkr,
                previous.position.cash_pkr + sum(line.cash_change_pkr for line in ledger),
            )
            self.assertEqual(
                position.net_profit_pkr,
                position.revenue_pkr - position.cogs_pkr - position.opex_pkr,
            )
            self.assertTrue(all(value >= 0 for value in position.stock.values()))
            self.assertGreaterEqual(position.receivables_pkr, 0)
            self.assertGreaterEqual(position.payables_pkr, 0)
            previous = current

    def test_cod_books_revenue_before_courier_cash(self) -> None:
        blueprint = PRODUCT.blueprint
        initial = start(blueprint, PRODUCT)
        cod = Delivery(kind="set_delivery", cod_bps=10_000, rider_id=PRODUCT.rider_id)
        snapshot, ledger = advance(
            initial, blueprint, PRODUCT, seed=2026, run_id=RUN_ID, actions=[cod]
        )
        self.assertGreater(snapshot.position.revenue_pkr, 0)
        self.assertEqual(snapshot.position.revenue_pkr, snapshot.position.receivables_pkr)
        self.assertTrue(all(line.cash_change_pkr <= 0 for line in ledger))
        first_due = 1 + PRODUCT.courier_delay_days
        for day in range(2, first_due + 1):
            snapshot, ledger = advance(
                snapshot, blueprint, PRODUCT, seed=2026, run_id=RUN_ID, actions=[]
            )
            self.assertEqual(
                any(line.description == "Courier remittance received" for line in ledger),
                day == first_due,
            )

    def test_failed_advance_cannot_commit_a_duplicate_day(self) -> None:
        store = SimulationRuns()
        blueprint = store.save_blueprint(PRODUCT.blueprint)
        run = store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        purchase = StockPurchase(
            kind="buy_stock", product_id="tee", supplier_id="default", quantity=5, payment="credit"
        )
        decision = store.decide(run.id, DecisionRequest(day=1, action=purchase))
        first = store.advance(run.id, 0)
        with self.assertRaises(StaleDay):
            store.advance(run.id, 0)
        self.assertEqual(first.decisions, [decision])
        self.assertEqual(store.advance(run.id, 1).run.day, 2)
