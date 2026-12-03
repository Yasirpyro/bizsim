import json
import unittest
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from backend.app.main import app
from backend.schemas.models import CitedClaim, DecisionRequest
from backend.schemas.stream import StreamEvent


class ContractTests(unittest.TestCase):
    def test_openapi_artifact_matches_app(self) -> None:
        artifact = Path(__file__).resolve().parents[2] / "shared" / "openapi.json"
        self.assertEqual(json.loads(artifact.read_text(encoding="utf-8")), app.openapi())

    def test_stream_documents_every_event_and_json_errors(self) -> None:
        responses = app.openapi()["paths"]["/runs/{id}/stream"]["get"]["responses"]
        schema = responses["200"]["content"]["text/event-stream"]["schema"]
        self.assertNotIn("type", schema)
        self.assertEqual(
            set(schema["discriminator"]["mapping"]),
            {
                "agent_call_started",
                "tool_called",
                "agent_message",
                "validation_result",
                "engine_applied",
                "day_advanced",
                "decision_required",
                "decision_applied",
                "report_progress",
                "fallback_used",
                "error",
            },
        )
        self.assertIn("application/json", responses["501"]["content"])

    def test_openapi_contains_frozen_p0_models(self) -> None:
        schemas = app.openapi()["components"]["schemas"]
        for name in (
            "AlternativeResult",
            "AssumptionItem",
            "CardAnswer",
            "Claim",
            "DecisionCard",
            "DecisionRecord",
            "ReportJob",
            "ReportV2",
            "StressResultV2",
        ):
            with self.subTest(name=name):
                self.assertIn(name, schemas)
        self.assertIn("late", schemas["AgentMessage"]["properties"])
        self.assertIn("result_summary", schemas["ToolCalled"]["properties"])

    def test_stream_rejects_unknown_event_types(self) -> None:
        with self.assertRaises(ValidationError):
            TypeAdapter(StreamEvent).validate_python({"type": "unknown"})

    def test_decision_rejects_fractional_pkr(self) -> None:
        with self.assertRaises(ValidationError):
            DecisionRequest.model_validate(
                {
                    "day": 1,
                    "action": {"kind": "set_price", "offer_id": "shirt", "price_pkr": 99.5},
                }
            )

    def test_coach_claim_requires_a_citation(self) -> None:
        with self.assertRaises(ValidationError):
            CitedClaim.model_validate({"text": "Explanation", "citations": []})
