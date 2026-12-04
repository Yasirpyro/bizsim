import asyncio
import unittest
from unittest.mock import patch

from backend.app.product_runs import SimulationRuns
from backend.app.report_jobs import ReportJobs, complete_forecast, signature
from backend.engine.errors import RuleViolation
from backend.scenarios.config import SERVICE
from backend.schemas.models import ReportJob, ReportV2, RunRequest
from backend.schemas.stream import ReportProgress


class ReportJobTests(unittest.IsolatedAsyncioTestCase):
    async def test_forecast_matches_unchanged_run_and_caches_one_job(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        created = store.create(RunRequest(blueprint_id=saved.id, seed=6206))
        jobs = ReportJobs()
        for day in range(28):
            store.advance(created.id, day, auto_default=True)
        partial = store.capture(created.id)
        with self.assertRaisesRegex(RuleViolation, "Finish all 30 days"):
            await jobs.request(store, partial)
        estimate = complete_forecast(partial)
        for day in (28, 29):
            store.advance(created.id, day, auto_default=True)
        final = store.capture(created.id)
        self.assertEqual(signature(estimate), signature(final))

        persisted: ReportV2 | None = None
        draft = ReportV2.model_construct(run=final.state())

        async def enrich(_store: SimulationRuns, _run: object, report: ReportV2) -> ReportV2:
            await asyncio.sleep(0.02)
            return report

        def publish(
            _store: SimulationRuns, report: ReportV2, _title: str, _locale: str
        ) -> ReportV2:
            nonlocal persisted
            persisted = report
            return report

        with (
            patch("backend.app.report_analysis.build_report", return_value=draft) as analysis,
            patch("backend.app.report_assets.load_report", side_effect=lambda *_: persisted),
            patch("backend.app.report_assets.publish_report", side_effect=publish),
            patch("backend.agents.report_narrative.enrich_report", side_effect=enrich),
        ):
            jobs.warm(partial)
            first, duplicate = await asyncio.gather(
                jobs.request(store, final), jobs.request(store, final)
            )
            assert isinstance(first, ReportJob) and isinstance(duplicate, ReportJob)
            self.assertEqual(first.job_id, duplicate.job_id)
            for _ in range(50):
                cached = await jobs.request(store, final)
                if isinstance(cached, ReportV2):
                    break
                await asyncio.sleep(0.01)
            else:
                self.fail("The report was never published.")
            self.assertEqual(cached, draft)
            analysis.assert_called_once()
        await jobs.stop()
        progress = [
            event for event in store.events(created.id, 0) if isinstance(event, ReportProgress)
        ]
        self.assertEqual(
            [event.stage for event in progress],
            [
                "queued",
                "stress",
                "alternatives",
                "pdf",
                "complete",
            ],
        )
        self.assertEqual(progress[-1].percent, 100)
