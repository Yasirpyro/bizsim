"""Run with python -m unittest backend.tests.agent_eval."""

import json
import unittest
from os import environ
from unittest.mock import AsyncMock, patch
from uuid import UUID

from pydantic import ValidationError

from backend.agents.background import BackgroundAgents, BufferedEvents
from backend.agents.coach_claims import validate_claim
from backend.agents.coach_review import ProposedMetric, ProposedReview, fallback_review, make_claim
from backend.agents.coach_tools import Review, ToolResult, weekly_review
from backend.agents.controller import COACH_CHECKPOINTS, _result_cache, coach
from backend.agents.transport import Invocation
from backend.app.product_runs import SimulationRuns
from backend.scenarios.config import SERVICE
from backend.schemas.models import Claim, ClaimMetric, DayCitation, RunRequest
from backend.schemas.stream import AgentMessage, FallbackUsed, ToolCalled, ValidationResult

CALL = str(UUID(int=1))
CITATION = DayCitation(kind="day", day=7)
FACTS = {"cash_pkr": 30_000, "runway_days": 9}
TOOL_RESULTS = {CALL: FACTS}


def liquidity_review() -> Review:
    return Review(
        tools=(ToolResult("get_risk_metrics", "day=7", FACTS),),
        focuses={"liquidity": ("cash_pkr", "runway_days")},
        preferred_focus="liquidity",
    )


def claim(text: str) -> Claim:
    return Claim(
        text=text,
        metrics=[ClaimMetric(name="cash_pkr", value=30_000, tool_call_id=CALL)],
        citations=[CITATION],
    )


class ClaimEvaluation(unittest.TestCase):
    def test_exact_numeric_metric_is_valid(self) -> None:
        validate_claim(claim("Reserve cash for the next delivery."), TOOL_RESULTS, [CITATION])

    def test_adjacent_amount_is_rejected(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.metrics[0].value += 1
        with self.assertRaisesRegex(ValueError, "exact value"):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_metric_name_cannot_borrow_another_value(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.metrics[0].name = "runway_days"
        with self.assertRaises(ValueError):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_unsupplied_tool_invocation_is_rejected(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.metrics[0].tool_call_id = str(UUID(int=2))
        with self.assertRaises(ValueError):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_multiple_metrics_are_checked_individually(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.metrics.append(ClaimMetric(name="runway_days", value=11, tool_call_id=CALL))
        with self.assertRaises(ValueError):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_duplicate_metric_is_rejected(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.metrics.append(wrong.metrics[0])
        with self.assertRaises(ValueError):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_metric_is_required_in_the_contract(self) -> None:
        data = claim("Reserve cash for the next delivery.").model_dump()
        data["metrics"] = []
        with self.assertRaises(ValidationError):
            Claim.model_validate(data)

    def test_citation_must_be_part_of_the_turn(self) -> None:
        wrong = claim("Reserve cash for the next delivery.")
        wrong.citations = [DayCitation(kind="day", day=8)]
        with self.assertRaisesRegex(ValueError, "cite evidence"):
            validate_claim(wrong, TOOL_RESULTS, [CITATION])

    def test_ledger_text_copied_verbatim_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "repeat a ledger"):
            validate_claim(claim("Studio rent"), TOOL_RESULTS, [CITATION], ["Studio rent"])

    def test_old_ledger_restatement_templates_are_rejected(self) -> None:
        for text in (
            "THE LEDGER RECORDS Studio rent.",
            "Studio rent reduced available cash.",
            "Studio rent was PKR 30,000.",
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "repeat a ledger"):
                validate_claim(claim(text), TOOL_RESULTS, [CITATION], ["Studio rent"])

    def test_insight_can_reference_a_ledger_subject(self) -> None:
        validate_claim(
            claim("Studio rent is fixed. Review discretionary spending before the next payment."),
            TOOL_RESULTS,
            [CITATION],
            ["Studio rent"],
        )

    def test_gemini_cannot_add_a_focus_or_round_metrics(self) -> None:
        review = liquidity_review()
        for focus, metrics in [
            ("growth", fallback_review(review).metrics),
            (
                "liquidity",
                [
                    ProposedMetric(name="cash_pkr", value=29_999),
                    ProposedMetric(name="runway_days", value=9),
                ],
            ),
        ]:
            with self.subTest(focus=focus, metrics=metrics), self.assertRaises(ValueError):
                make_claim(ProposedReview(focus=focus, metrics=metrics), review, 7, CALL, [])

    def test_fallback_keeps_verified_metrics_and_localizes(self) -> None:
        review = liquidity_review()
        proposal = fallback_review(review)
        english = make_claim(proposal, review, 7, CALL, [])
        urdu = make_claim(proposal, review, 7, CALL, [], "ur")
        self.assertEqual(english.metrics, urdu.metrics)
        self.assertIn("30,000", english.text)
        self.assertIn("نقدی", urdu.text)
        self.assertNotEqual(english.text, urdu.text)


class AgentEvaluation(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        _result_cache.clear()
        self.addCleanup(_result_cache.clear)
        environment = patch.dict(environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.store = SimulationRuns()
        blueprint = self.store.save_blueprint(SERVICE.blueprint)
        self.state = self.store.create(RunRequest(blueprint_id=blueprint.id, seed=2026))

    async def test_four_weekly_reviews_and_eight_decisions_publish_verified_numbers(self) -> None:
        agents = BackgroundAgents()
        for day in range(1, 31):
            with self.store.reserve(self.state.id, day - 1):
                result = self.store.advance(self.state.id, day - 1, auto_default=True)
            agents.after_advance(
                self.store,
                self.store.capture(self.state.id),
                decision=bool(result.decision_records),
            )
        await agents.drain()
        run = self.store.capture(self.state.id)
        self.assertGreaterEqual(len(run.card_decisions), 8)
        events = self.store.events(run.id, 0)
        calls: dict[str, dict[str, int]] = {}
        debrief_days: set[int] = set()
        decision_days: set[int] = set()
        for event in events:
            if not isinstance(event, ToolCalled) or event.agent != "coach":
                continue
            calls.setdefault(str(event.call_id), {}).update(
                json.loads(event.result_summary or "{}")
            )
            if event.tool == "get_day_summary":
                debrief_days.add(event.day)
            if event.tool == "get_decision_result":
                decision_days.add(event.day)
        self.assertEqual(debrief_days, COACH_CHECKPOINTS)
        self.assertEqual(decision_days, {decision.day for decision in run.card_decisions})
        reviews = [
            event for event in events if isinstance(event, AgentMessage) and event.agent == "coach"
        ]
        self.assertEqual(len(reviews), len(debrief_days) + len(decision_days))
        for event in reviews:
            for verified in event.claims:
                self.assertIsInstance(verified, Claim)
                assert isinstance(verified, Claim)
                self.assertTrue(verified.metrics)
                for metric in verified.metrics:
                    self.assertEqual(metric.tool_call_id, str(event.call_id))
                    self.assertEqual(metric.value, calls[metric.tool_call_id][metric.name])

    async def test_validation_failure_repairs_once_on_different_model(self) -> None:
        run = self.store.capture(self.state.id)
        for day in range(1, 8):
            with self.store.reserve(run.id, day - 1):
                self.store.advance(run.id, day - 1, auto_default=True)
        run = self.store.capture(run.id)
        review = weekly_review(run)
        good = fallback_review(review)
        bad = good.model_copy(deep=True)
        bad.metrics[0].value += 1
        proposals = [
            Invocation(proposal.model_dump_json(), model, 200, 18, 3, 20, 12, 0)
            for proposal, model in [(bad, "fast"), (good, "fallback")]
        ]
        buffer = BufferedEvents()
        with (
            patch.dict(
                environ,
                {
                    "GEMINI_MODEL_FAST": "fast",
                    "GEMINI_MODEL_FALLBACK": "fallback",
                    "GEMINI_API_KEY": "test",
                },
            ),
            patch("backend.agents.controller.client_for_call"),
            patch("backend.agents.controller.generate", AsyncMock(side_effect=proposals)) as call,
        ):
            await coach(buffer, run.state(), [], review)
        self.assertEqual(call.await_count, 2)
        attempts = [event for event in buffer.events if isinstance(event, ValidationResult)]
        self.assertEqual([event.passed for event in attempts], [False, True])
        self.assertEqual([event.model for event in attempts], ["fast", "fallback"])
        self.assertFalse(any(isinstance(event, FallbackUsed) for event in buffer.events))
        self.assertIsInstance(buffer.events[-1], AgentMessage)
