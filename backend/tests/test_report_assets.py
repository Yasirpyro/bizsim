from os import getenv
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.assessment import SCORE_FORMULA
from backend.app.firestore_runs import FirestoreRuns
from backend.app.product_runs import SimulationRuns, initial
from backend.app.report_assets import load_report, make_report_asset_router, publish_report
from backend.scenarios.config import SERVICE
from backend.schemas.models import (
    AlternativeResult,
    AssumptionItem,
    CashBin,
    Claim,
    ClaimMetric,
    DayCitation,
    ReportV2,
    RunState,
    ScoreComponent,
    StressResultV2,
)


def sample_report() -> ReportV2:
    return ReportV2(
        run=RunState(
            id=uuid4(),
            blueprint_id=uuid4(),
            day=30,
            seed=2026,
            position=initial(SERVICE.blueprint).position,
        ),
        initial_capital_pkr=100_000,
        margin_bps=-830,
        score_formula=SCORE_FORMULA,
        verdict="risky",
        score=46,
        score_components=[
            ScoreComponent(
                key=key, label=label, weight_bps=1000, value=46, detail="Recorded results."
            )
            for key, label in (
                ("return", "Return on capital"),
                ("runway", "Cash runway"),
                ("payback", "Sustained payback"),
                ("stability", "Cash stability"),
                ("collection", "Collection risk"),
                ("stress", "Stress resilience"),
            )
        ],
        stress=StressResultV2(
            runs=200,
            profit_chance_bps=4500,
            ruin_chance_bps=200,
            cash_p10=48_200,
            cash_p50=75_300,
            cash_p90=104_500,
            runway_p10=12,
            runway_p50=18,
            payback_day_p50=None,
            histogram=[
                CashBin(low=20_000 + index * 10_000, high=29_999 + index * 10_000, count=20)
                for index in range(10)
            ],
            varied_factors=["Sales", "Payment timing"],
        ),
        top_improvements=[
            AlternativeResult(
                change_label=label,
                params={"change_key": key},
                delta_net_profit=15_000,
                delta_profit_chance_bps=1000,
                delta_min_cash=11_700,
                delta_runway_days=3,
            )
            for key, label in (
                ("price_up", "Raise price by 15%"),
                ("marketing_down", "Cut marketing spend"),
                ("fixed_cost_down", "Reduce fixed costs"),
            )
        ],
        sensitivity=[],
        best_decisions=[],
        worst_decisions=[],
        assumptions_used=[
            AssumptionItem(
                key="price_pkr",
                value=50_000,
                low=30_000,
                high=75_000,
                rationale="Price per sale.",
                source="assumption",
            )
        ],
        narrative=[
            Claim(
                text="Review the pricing change in replay.",
                metrics=[ClaimMetric(name="net_profit", value=-8300, tool_call_id="sample")],
                citations=[DayCitation(kind="day", day=30)],
            )
        ],
    )


class ReportAssetsTests(TestCase):
    def test_share_page_and_pdf_open_without_credentials(self) -> None:
        store = SimulationRuns()
        report = sample_report()
        title = '<script>alert("unsafe")</script>'
        with patch.dict("os.environ", {"FIREBASE_REPORT_ORIGIN": "https://report.example"}):
            saved = publish_report(store, report, title, "en")
            repeated = publish_report(store, report, "Changed title", "ur")
        self.assertEqual(saved, repeated)
        self.assertEqual(load_report(store, report.run.id), saved)
        assert saved.hosted_url is not None and saved.pdf_url is not None
        app = FastAPI()
        app.include_router(make_report_asset_router(store))
        with TestClient(app) as browser:
            html = browser.get(saved.hosted_url.removeprefix("https://report.example"))
            pdf = browser.get(saved.pdf_url.removeprefix("https://report.example"))
        self.assertEqual(html.status_code, 200)
        self.assertIn("&lt;script&gt;", html.text)
        self.assertNotIn("<script>", html.text)
        self.assertIn("noindex", html.headers["X-Robots-Tag"])
        self.assertIn("attachment", pdf.headers["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF-"))

    @skipUnless(getenv("FIRESTORE_EMULATOR_HOST"), "Firestore emulator is not running.")
    def test_firebase_snapshot_survives_store_reopen(self) -> None:
        first = FirestoreRuns("demo-bizsim")
        report = sample_report()
        saved = publish_report(first, report, "میرے اسٹوڈیو کی رپورٹ", "ur")
        second = FirestoreRuns("demo-bizsim")
        self.assertEqual(load_report(second, report.run.id), saved)
        self.assertEqual(publish_report(second, report, "Ignored", "en"), saved)
