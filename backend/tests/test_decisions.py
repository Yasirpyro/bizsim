import unittest
from dataclasses import replace
from uuid import uuid4

from backend.app.choices import choices
from backend.app.product_runs import SimulationRun, SimulationRuns
from backend.engine import product, service
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    ClientWork,
    DecisionRequest,
    EventResponse,
    ReturnResponse,
    RunRequest,
)


class DecisionTests(unittest.TestCase):
    def test_return_retry_records_revenue_and_dispatch_fee(self) -> None:
        blueprint = PRODUCT.blueprint
        scenario = PRODUCT.model_copy(update={"organic_visits": 0})
        opening = product.start(blueprint, scenario)
        offer = blueprint.products[0]
        previous = replace(
            opening,
            day=1,
            return_case=product.ReturnCase(offer.id, offer.price_pkr, False),
            marketing={},
        )
        run = SimulationRun(uuid4(), uuid4(), blueprint, 2026, [opening, previous])
        retry = choices(run).offers[0].options[-1].action
        self.assertIsInstance(retry, ReturnResponse)
        result, ledger = product.advance(
            previous,
            blueprint,
            scenario,
            seed=2026,
            run_id=run.id,
            actions=[retry],
        )
        self.assertEqual(result.position.stock[offer.id], previous.position.stock[offer.id] - 1)
        self.assertEqual(result.position.revenue_pkr, offer.price_pkr)
        retry_charge = next(
            line for line in ledger if line.description == "Delivery retry completed"
        )
        self.assertEqual(retry_charge.opex_change_pkr, blueprint.delivery_cost_pkr)
        self.assertEqual(
            result.position.cash_pkr,
            previous.position.cash_pkr + sum(line.cash_change_pkr for line in ledger),
        )
        self.assertIsNone(result.return_case)

    def test_negotiated_service_work_survives_until_its_delivery_day(self) -> None:
        store = SimulationRuns()
        blueprint = store.save_blueprint(SERVICE.blueprint)
        run = store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        negotiate = choices(store.capture(run.id)).offers[0].options[1].action
        self.assertIsInstance(negotiate, ClientWork)
        store.decide(
            run.id,
            DecisionRequest(
                day=1,
                action=negotiate.model_copy(update={"proposed_deadline": 2}),
            ),
        )
        self.assertEqual(choices(store.capture(run.id)).offers, [])
        with store.reserve(run.id, 0):
            first = store.advance(run.id, 0)
        self.assertNotIn(
            "Booked client work delivered", [line.description for line in first.ledger]
        )
        with store.reserve(run.id, 1):
            second = store.advance(run.id, 1)
        delivered = next(
            line for line in second.ledger if line.description == "Booked client work delivered"
        )
        self.assertEqual(delivered.revenue_change_pkr, SERVICE.blueprint.services[0].price_pkr // 2)

    def test_following_up_on_an_overdue_invoice_trades_fee_for_cash(self) -> None:
        blueprint = SERVICE.blueprint
        scenario = SERVICE.model_copy(update={"organic_leads": 0})
        opening = service.start(blueprint, scenario)
        previous = replace(
            opening,
            day=8,
            receivables=(product.Settlement(9, 8000),),
            position=opening.position.model_copy(update={"receivables_pkr": 8000}),
        )
        run = SimulationRun(uuid4(), uuid4(), blueprint, 2026, [previous])
        follow, wait = [option.action for option in choices(run).offers[0].options]
        self.assertIsInstance(follow, EventResponse)
        collected, _ = service.advance(
            previous,
            blueprint,
            scenario,
            seed=2026,
            run_id=run.id,
            actions=[follow],
        )
        deferred, _ = service.advance(
            previous,
            blueprint,
            scenario,
            seed=2026,
            run_id=run.id,
            actions=[wait],
        )
        self.assertEqual(collected.position.cash_pkr - deferred.position.cash_pkr, 7750)
        self.assertEqual(deferred.receivables, (product.Settlement(12, 8000),))
        self.assertEqual(collected.position.receivables_pkr, 0)
