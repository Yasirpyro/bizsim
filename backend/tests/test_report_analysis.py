import unittest

from backend.app.assessment import score, stress_trials
from backend.app.product_runs import SimulationRuns
from backend.app.report_analysis import build_report, replay_report_change, verdict
from backend.engine.errors import RuleViolation
from backend.scenarios.config import PRODUCT
from backend.schemas.models import RunRequest


class ReportAnalysisTests(unittest.TestCase):
    def test_verdict_checks_each_threshold_and_ruin_override(self) -> None:
        self.assertEqual(verdict(70, 7_000, 1_000), "viable")
        self.assertEqual(verdict(70, 6_999, 1_000), "viable_with_conditions")
        self.assertEqual(verdict(45, 4_900, 2_000), "risky")
        self.assertEqual(verdict(82, 9_000, 4_001), "not_viable")
        self.assertEqual(verdict(29, 4_900, 2_000), "not_viable")

    def test_report_preserves_cards_and_replays_ranked_change(self) -> None:
        store = SimulationRuns()
        blueprint = store.save_blueprint(PRODUCT.blueprint)
        state = store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))
        for day in range(30):
            with store.reserve(state.id, day):
                store.advance(state.id, day, auto_default=True)
        source = store.capture(state.id)
        report = build_report(source)
        self.assertEqual(report.score, report.run.viability_score)
        self.assertEqual(sum(item.count for item in report.stress.histogram), 200)
        self.assertEqual(len(report.top_improvements), 3)
        self.assertTrue(report.best_decisions)
        self.assertTrue(report.worst_decisions)
        self.assertTrue(any(not item.confirmed for item in report.assumptions_used))
        self.assertGreater(len(report.sensitivity), 5)
        key = report.top_improvements[0].params["change_key"]
        assert isinstance(key, str)
        first = replay_report_change(source, key)
        second = replay_report_change(source, key)
        self.assertEqual(first.current, second.current)
        self.assertEqual(first.seed, source.seed)
        self.assertEqual(first.demand_history, source.demand_history)
        self.assertEqual(first.applied_events, source.applied_events)
        self.assertEqual(first.card_decisions, source.card_decisions)
        self.assertEqual(
            score(first, stress_trials(first, record_market=True).result),
            report.top_improvements[0].params["score"],
        )
        self.assertEqual(store.capture(state.id).current, source.current)
        with self.assertRaises(RuleViolation):
            replay_report_change(source, "missing")
