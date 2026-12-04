import unittest
from dataclasses import replace
from uuid import UUID

from backend.engine import product, service
from backend.scenarios.config import PRODUCT, SERVICE

RUN_ID = UUID(int=20)


class RealisticEconomicsTests(unittest.TestCase):
    def test_service_pipeline_keeps_seeded_daily_invariants(self) -> None:
        blueprint = SERVICE.blueprint
        for seed in range(12):
            state = service.start(blueprint, SERVICE)
            for day in range(1, 31):
                result, lines = service.advance(
                    state,
                    blueprint,
                    SERVICE,
                    seed=seed,
                    run_id=RUN_ID,
                    actions=[],
                )
                self.assertEqual(
                    (result, lines),
                    service.advance(
                        state, blueprint, SERVICE, seed=seed, run_id=RUN_ID, actions=[]
                    ),
                )
                self.assertEqual(result.day, day)
                self.assertEqual(
                    result.position.cash_pkr,
                    state.position.cash_pkr + sum(line.cash_change_pkr for line in lines),
                )
                self.assertEqual(
                    result.position.net_profit_pkr,
                    result.position.revenue_pkr
                    - result.position.cogs_pkr
                    - result.position.opex_pkr,
                )
                self.assertGreaterEqual(result.position.capacity_hours, 0)
                self.assertGreaterEqual(result.position.receivables_pkr, 0)
                state = result

    def test_owner_draw_is_expensed_exactly_once_over_thirty_days(self) -> None:
        blueprint = SERVICE.blueprint.model_copy(
            update={
                "owner_draw_pkr": 40_000,
                "marketing_cost_pkr": 0,
                "operating_costs_pkr": {},
                "assumption_items": [],
            }
        )
        state = service.start(blueprint, SERVICE)
        owner_cost = 0
        for _ in range(30):
            before = state.position.cash_pkr
            state, lines = service.advance(
                state,
                blueprint,
                SERVICE,
                seed=2026,
                run_id=RUN_ID,
                actions=[],
                demand_bps=0,
            )
            owner_cost += sum(
                line.opex_change_pkr for line in lines if line.description == "Owner living cost"
            )
            self.assertEqual(
                state.position.cash_pkr, before + sum(line.cash_change_pkr for line in lines)
            )
        self.assertEqual(owner_cost, 40_000)
        self.assertEqual(state.position.net_profit_pkr, -40_000)

    def test_new_service_starts_without_clients_and_cannot_sell_on_day_one(self) -> None:
        opening = service.start(SERVICE.blueprint, SERVICE)
        self.assertFalse(opening.bookings)
        self.assertFalse(opening.pipeline)
        for seed in range(30):
            state, _ = service.advance(
                opening,
                SERVICE.blueprint,
                SERVICE,
                seed=seed,
                run_id=RUN_ID,
                actions=[],
            )
            self.assertEqual(state.position.revenue_pkr, 0)
            self.assertLess(state.position.net_profit_pkr, 0)

    def test_capacity_delay_consumes_hours_and_reduces_reputation(self) -> None:
        blueprint = SERVICE.blueprint
        opening = service.start(blueprint, SERVICE)
        booking = service.Booking(1, 20, 50_000, 5000, "milestone", remaining_hours=20)
        previous = replace(opening, bookings=(booking,))
        state, lines = service.advance(
            previous,
            blueprint,
            SERVICE,
            seed=2026,
            run_id=RUN_ID,
            actions=[],
            demand_bps=0,
        )
        self.assertEqual(state.position.capacity_hours, 0)
        self.assertEqual(state.bookings[0].remaining_hours, 12)
        self.assertLess(state.reputation_bps, previous.reputation_bps)
        self.assertIn("Client project delayed by capacity", [line.description for line in lines])

    def test_client_default_writes_off_balance_without_inventing_cash(self) -> None:
        blueprint = SERVICE.blueprint
        opening = service.start(blueprint, SERVICE)
        ledger = product.DayLedger(RUN_ID, 10, opening.position)
        invoices: list[product.Settlement] = []
        booking = service.Booking(
            10,
            8,
            50_000,
            5000,
            "milestone",
            remaining_hours=0,
            advance_paid_pkr=15_000,
            defaulted=True,
        )
        service.deliver_project(ledger, blueprint, SERVICE, booking, invoices)
        self.assertFalse(invoices)
        writeoff = next(
            line for line in ledger.lines if line.description == "Client invoice written off"
        )
        self.assertEqual(writeoff.opex_change_pkr, 35_000)
        self.assertEqual(writeoff.cash_change_pkr, 0)
        self.assertEqual(sum(line.revenue_change_pkr for line in ledger.lines), 50_000)

    def test_product_owner_draw_and_packaging_are_separate_ledger_costs(self) -> None:
        initial = product.start(PRODUCT.blueprint, PRODUCT)
        _, lines = product.advance(
            initial,
            PRODUCT.blueprint,
            PRODUCT,
            seed=2026,
            run_id=RUN_ID,
            actions=[],
        )
        names = {line.description for line in lines}
        self.assertTrue({"Owner living cost", "Order packaging", "Courier dispatch fees"} <= names)
