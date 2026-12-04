import json
import unittest
from os import environ
from unittest.mock import patch

from backend.agents.report_narrative import (
    RankedEvidence,
    enrich_report,
    fallback_proposal,
    report_claims,
    report_evidence,
    validate_narrative,
)
from backend.app.product_runs import SimulationRun, SimulationRuns
from backend.scenarios.config import SERVICE
from backend.schemas.models import (
    AlternativeResult,
    Locale,
    ReportV2,
    RunRequest,
    SensitivityResult,
    StressResultV2,
)
from backend.schemas.stream import AgentMessage, FallbackUsed, ToolCalled


def fixture(locale: Locale = "en") -> tuple[SimulationRuns, SimulationRun, ReportV2]:
    store = SimulationRuns()
    saved = store.save_blueprint(SERVICE.blueprint)
    start = store.create(RunRequest(blueprint_id=saved.id, seed=2026, locale=locale))
    for day in range(30):
        with store.reserve(start.id, day):
            store.advance(start.id, day, auto_default=True)
    source = store.capture(start.id)
    report = ReportV2.model_construct(
        run=source.state(),
        verdict="risky",
        score=45,
        stress=StressResultV2.model_construct(profit_chance_bps=4050, ruin_chance_bps=1000),
        top_improvements=[
            AlternativeResult(
                change_label=label,
                params={"change_key": key},
                delta_net_profit=profit,
                delta_profit_chance_bps=chance,
                delta_min_cash=minimum_cash,
                delta_runway_days=0,
            )
            for label, key, profit, chance, minimum_cash in [
                ("Raise price", "price_up", 24001, 1100, 1500),
                ("Lower ad spend", "marketing_down", 12000, 600, 3000),
                ("Lower fixed costs", "fixed_cost_down", 8000, 250, 4200),
            ]
        ],
        sensitivity=[
            SensitivityResult(
                key="price_pkr",
                label="Price",
                delta_net_profit_low=-1500,
                delta_net_profit_high=3300,
            )
        ],
        narrative=[],
    )
    return store, source, report


class ReportNarrativeTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_publishes_exact_metrics_in_one_ordered_batch(self) -> None:
        store, source, report = fixture("ur")
        cursor = store.events(source.id, 0)[-1].id
        with patch.dict(environ, {}, clear=True):
            enriched = await enrich_report(store, source, report)
        events = store.events(source.id, cursor)
        tools = [event for event in events if isinstance(event, ToolCalled)]
        self.assertEqual(len(tools), 3)
        exact = {
            (str(tool.call_id), name): value
            for tool in tools
            for name, value in json.loads(tool.result_summary or "{}").items()
        }
        self.assertIsInstance(events[-2], FallbackUsed)
        message = events[-1]
        assert isinstance(message, AgentMessage)
        self.assertEqual(message.claims, enriched.narrative)
        self.assertEqual(len(enriched.narrative), 3)
        self.assertIn("قیمت میں اضافہ", enriched.narrative[1].text)
        self.assertEqual([event.id for event in events], list(range(cursor + 1, cursor + 6)))
        for claim in enriched.narrative:
            for metric in claim.metrics:
                self.assertEqual(exact[(metric.tool_call_id, metric.name)], metric.value)

    def test_invented_improvement_and_mismatched_sensitivity_are_rejected(self) -> None:
        _, _, report = fixture()
        _, replay, sensitivity = report_evidence(report)
        proposal = fallback_proposal(replay, sensitivity)
        for patch_values in (
            {"improvement": RankedEvidence(rank=2, first_value=24001, second_value=1100)},
            {"sensitivity": RankedEvidence(rank=1, first_value=-1500, second_value=3301)},
            {"sensitivity": None},
        ):
            with self.subTest(changes=patch_values), self.assertRaises(ValueError):
                validate_narrative(proposal.model_copy(update=patch_values), replay, sensitivity)

    def test_absent_sensitivity_keeps_only_grounded_sections(self) -> None:
        _, _, report = fixture()
        report = report.model_copy(update={"sensitivity": []})
        _, replay, sensitivity = report_evidence(report)
        claims = report_claims(fallback_proposal(replay, sensitivity), report, "en", "turn")
        self.assertEqual(len(claims), 2)
        self.assertIn("40.5%", claims[0].text)
        self.assertIn("24,001", claims[1].text)
