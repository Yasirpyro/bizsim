import unittest
from collections import Counter
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.log_export import export_events, make_log_router
from backend.app.product_runs import SimulationRuns
from backend.scenarios.config import SERVICE
from backend.schemas.models import (
    ApiError,
    CardOption,
    DecisionCard,
    DecisionPreview,
    DecisionRecord,
    RunRequest,
)
from backend.schemas.stream import (
    AgentCallStarted,
    AgentMessage,
    DecisionApplied,
    DecisionRequired,
    FallbackUsed,
    ReportProgress,
    StreamError,
    StreamEvent,
    ToolCalled,
    ValidationResult,
)


class PaginatedRuns(SimulationRuns):
    def events(self, identifier: UUID, after: int) -> list[StreamEvent]:
        return super().events(identifier, after)[:11]


class LogExportTests(unittest.TestCase):
    def test_export_keeps_every_day_and_new_event_across_pages(self) -> None:
        store = PaginatedRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        run = store.create(RunRequest(blueprint_id=saved.id, seed=2026))
        for day in range(30):
            with store.reserve(run.id, day):
                store.advance(run.id, day, auto_default=True)
        card = DecisionCard(
            id=uuid4(),
            event_id=uuid4(),
            day=30,
            deadline_day=30,
            character="client",
            dialogue="Can we extend the delivery date?",
            default_option_id="keep",
            options=[
                CardOption(id=option, label=option, preview=DecisionPreview(cash_impact_pkr=0))
                for option in ("keep", "extend")
            ],
        )
        store.emit(
            run.id,
            lambda index: DecisionRequired(
                id=index,
                run_id=run.id,
                day=30,
                type="decision_required",
                card=card,
            ),
        )
        store.emit(
            run.id,
            lambda index: DecisionApplied(
                id=index,
                run_id=run.id,
                day=30,
                type="decision_applied",
                decision=DecisionRecord(card_id=card.id, option_id="keep", day=30, source="user"),
            ),
        )
        store.emit(
            run.id,
            lambda index: ReportProgress(
                id=index,
                run_id=run.id,
                day=30,
                type="report_progress",
                job_id=uuid4(),
                stage="stress",
                percent=40,
            ),
        )
        call_id = uuid4()
        store.emit(
            run.id,
            lambda index: AgentCallStarted(
                id=index,
                run_id=run.id,
                day=30,
                type="agent_call_started",
                agent="coach",
                call_id=call_id,
                attempt=1,
            ),
        )
        store.emit(
            run.id,
            lambda index: ToolCalled(
                id=index,
                run_id=run.id,
                day=30,
                type="tool_called",
                agent="coach",
                call_id=call_id,
                attempt=1,
                tool="get_ledger",
                input_summary="Read the day 30 ledger.",
                result_summary="Read 4 recorded entries.",
            ),
        )
        store.emit(
            run.id,
            lambda index: AgentMessage(
                id=index,
                run_id=run.id,
                day=30,
                type="agent_message",
                agent="coach",
                call_id=call_id,
                attempt=1,
                summary="The review is ready.",
                claims=[],
                latency_ms=25,
                late=True,
            ),
        )
        store.emit(
            run.id,
            lambda index: ValidationResult(
                id=index,
                run_id=run.id,
                day=30,
                type="validation_result",
                agent="coach",
                call_id=call_id,
                attempt=1,
                passed=False,
                latency_ms=25,
                detail="Invalid result.",
            ),
        )
        store.emit(
            run.id,
            lambda index: FallbackUsed(
                id=index,
                run_id=run.id,
                day=30,
                type="fallback_used",
                agent="coach",
                call_id=call_id,
                attempt=1,
                reason="Invalid result.",
            ),
        )
        store.emit(
            run.id,
            lambda index: StreamError(
                id=index,
                run_id=run.id,
                day=30,
                type="error",
                error=ApiError(code="test", message="Test error."),
            ),
        )
        app = FastAPI()
        app.include_router(make_log_router(store))
        response = TestClient(app).get(f"/runs/{run.id}/log")
        self.assertEqual(response.status_code, 200)
        exported = response.json()
        self.assertIn("attachment;", response.headers["Content-Disposition"])
        self.assertEqual([event["id"] for event in exported], list(range(1, 86)))
        counts = Counter(event["type"] for event in exported)
        self.assertEqual(counts["engine_applied"], 30)
        self.assertEqual(counts["day_advanced"], 30)
        self.assertEqual(counts["decision_required"], 9)
        self.assertEqual(counts["decision_applied"], 9)
        self.assertEqual(counts["report_progress"], 1)
        self.assertEqual(exported[-5]["result_summary"], "Read 4 recorded entries.")
        self.assertTrue(exported[-4]["late"])
        self.assertEqual(
            set(counts),
            {
                "engine_applied",
                "day_advanced",
                "decision_required",
                "decision_applied",
                "report_progress",
                "agent_call_started",
                "tool_called",
                "agent_message",
                "validation_result",
                "fallback_used",
                "error",
            },
        )
        self.assertEqual(
            [event.model_dump(mode="json") for event in export_events(store, run.id)], exported
        )
