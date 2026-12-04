import unittest
from uuid import UUID

from backend.agents.controller import CoachProposal, coach_claim
from backend.app.product_runs import SimulationRuns
from backend.scenarios.config import SERVICE
from backend.schemas.models import LedgerLine, RunRequest


class PhaseTwoTests(unittest.TestCase):
    def test_service_run_reconciles_and_keeps_a_resumable_event_log(self) -> None:
        store = SimulationRuns()
        blueprint = store.save_blueprint(SERVICE.blueprint)
        run = store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        cash = run.position.cash_pkr
        for day in range(30):
            with store.reserve(run.id, day):
                result = store.advance(run.id, day, auto_default=True)
            position = result.run.position
            self.assertEqual(result.run.day, day + 1)
            cash += sum(line.cash_change_pkr for line in result.ledger)
            self.assertEqual(cash, position.cash_pkr)
            self.assertEqual(
                position.net_profit_pkr,
                position.revenue_pkr - position.cogs_pkr - position.opex_pkr,
            )
            self.assertGreaterEqual(position.receivables_pkr, 0)
        events = store.events(run.id, 73)
        self.assertEqual(
            [(event.id, event.type) for event in events],
            [(74, "day_advanced"), (75, "engine_applied"), (76, "day_advanced")],
        )

    def test_coach_checks_citation_and_cash_direction(self) -> None:
        identifier = UUID(int=1)
        ledger = [
            LedgerLine(
                id=identifier,
                day=1,
                description="Client payment",
                cash_change_pkr=50,
                revenue_change_pkr=0,
                cogs_change_pkr=0,
                opex_change_pkr=0,
            )
        ]
        good = CoachProposal(entry_id=identifier, takeaway="cash_in")
        self.assertEqual(coach_claim(good, ledger).citations[0].kind, "ledger")
        with self.assertRaises(ValueError):
            coach_claim(CoachProposal(entry_id=UUID(int=2), takeaway="cash_in"), ledger)
        with self.assertRaises(ValueError):
            coach_claim(CoachProposal(entry_id=identifier, takeaway="cash_out"), ledger)
