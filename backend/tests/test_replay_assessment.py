import unittest

from backend.app.assessment import report, stress
from backend.app.product_runs import SimulationRun, SimulationRuns
from backend.app.replay import DraftEvents, compare, replay
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    DecisionRequest,
    DecisionSaved,
    LedgerLine,
    Marketing,
    ReplayRequest,
    RunRequest,
    RunState,
)


class ReplayAssessmentTests(unittest.IsolatedAsyncioTestCase):
    def prepared(
        self, model: str, days: int
    ) -> tuple[SimulationRuns, SimulationRun, DecisionSaved]:
        store = SimulationRuns()
        preset = PRODUCT.blueprint if model == "product" else SERVICE.blueprint
        saved = store.save_blueprint(preset)
        run = store.create(RunRequest(blueprint_id=saved.id, seed=2026))
        decision = store.decide(
            run.id,
            DecisionRequest(
                day=1,
                action=Marketing(kind="set_marketing", channel="paid_ads", spend_pkr=3000),
            ),
        )
        for day in range(days):
            store.advance(run.id, day, 8500 if day == 2 else 10_000, auto_default=True)
        return store, store.capture(run.id), decision

    async def test_unchanged_replay_is_exact_for_both_models(self) -> None:
        async def unexpected(
            _events: DraftEvents, _state: RunState, _ledger: list[LedgerLine]
        ) -> int:
            self.fail("An unchanged replay must use recorded market inputs.")

        for model in ("product", "service"):
            store, source, decision = self.prepared(model, 8)
            result = await replay(store, source, ReplayRequest(decision_id=decision.id), unexpected)
            branch = store.capture(result.branch.id)
            self.assertEqual(source.snapshots, branch.snapshots)
            self.assertEqual(source.ledger, branch.ledger)
            self.assertEqual(source.demand_history, branch.demand_history)
            compared = compare(source, branch)
            self.assertTrue(
                all(event.origin == "recorded" for event in compared.alternative_events)
            )

    async def test_changed_branch_reuses_then_generates_and_preserves_original(self) -> None:
        calls: list[int] = []

        async def next_market(
            _events: DraftEvents, state: RunState, _ledger: list[LedgerLine]
        ) -> int:
            calls.append(state.day + 1)
            return 9500

        store, source, decision = self.prepared("product", 8)
        alternative = Marketing(kind="set_marketing", channel="paid_ads", spend_pkr=0)
        result = await replay(
            store,
            source,
            ReplayRequest(
                decision_id=decision.id,
                alternative=alternative,
            ),
            next_market,
        )
        branch = store.capture(result.branch.id)
        compared = compare(source, branch)
        self.assertEqual(calls, [2, 5])
        self.assertEqual(compared.alternative_events[0].origin, "recorded")
        self.assertEqual(compared.alternative_events[1].origin, "generated")
        self.assertNotEqual(compared.original.position, compared.alternative.position)
        self.assertEqual(store.capture(source.id).snapshots, source.snapshots)

    def test_stress_and_report_are_reproducible_for_both_models(self) -> None:
        for model in ("product", "service"):
            _, source, _ = self.prepared(model, 30)
            one = report(source)
            self.assertEqual(one.stress, stress(source))
            self.assertEqual(one.stress.runs, 200)
            self.assertEqual(one.best_decisions, [])
            self.assertEqual(one.worst_decisions, [])
            self.assertLessEqual(one.stress.worst_cash_pkr, one.stress.median_cash_pkr)
            assert one.run.viability_score is not None
            self.assertGreaterEqual(one.run.viability_score, 0)
            self.assertLessEqual(one.run.viability_score, 100)
            self.assertTrue(
                all(claim.citations for claim in one.assessment + one.lessons + one.risks)
            )
