"""Generate final reports in the background and reuse forecasts when they match."""

import asyncio
import logging
from collections import OrderedDict
from dataclasses import replace
from hashlib import sha256
from time import time
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from google.cloud import firestore

from backend.app.firestore_runs import FirestoreRuns, retry_aborted_read
from backend.app.product_runs import SimulationRun, SimulationRuns, StaleDay
from backend.engine.errors import RuleViolation
from backend.schemas.models import ReportJob, ReportV2
from backend.schemas.stream import ReportProgress

logger = logging.getLogger(__name__)


def report_identifier(run_id: UUID) -> UUID:
    return uuid5(NAMESPACE_URL, f"bizsim:report:v2:{run_id}")


def complete_forecast(source: SimulationRun) -> SimulationRun:
    forecast = replace(
        source,
        snapshots=source.snapshots.copy(),
        ledger=source.ledger.copy(),
        demand_history=source.demand_history.copy(),
    )
    for day in range(source.current.day + 1, 31):
        actions = [decision for decision in source.decisions if decision.day == day]
        snapshot, ledger = forecast.calculate(actions, source.demand_bps)
        forecast.snapshots.append(snapshot)
        forecast.ledger.extend(ledger)
        forecast.demand_history.append(source.demand_bps)
    return forecast


def signature(source: SimulationRun) -> str:
    digest = sha256()
    digest.update(source.state().model_dump_json().encode())
    for decisions in (
        source.decisions,
        source.card_decisions,
        source.applied_events,
        source.ledger,
    ):
        for decision in decisions:
            digest.update(decision.model_dump_json().encode())
    digest.update(repr(source.demand_history).encode())
    return digest.hexdigest()


class ReportJobs:
    def __init__(self) -> None:
        self._jobs: dict[UUID, asyncio.Task[None]] = {}
        self._warmers: dict[UUID, asyncio.Task[None]] = {}
        self._forecasts: OrderedDict[str, ReportV2] = OrderedDict()
        self._analysis_slots = asyncio.Semaphore(1)
        self._requests = asyncio.Lock()

    def warm(self, source: SimulationRun) -> None:
        if source.current.day == 28 and source.id not in self._warmers:
            task = asyncio.create_task(self._warm(source))
            self._warmers[source.id] = task
            task.add_done_callback(lambda _: self._warmers.pop(source.id, None))

    async def _warm(self, source: SimulationRun) -> None:
        from backend.app.report_analysis import build_report

        try:
            forecast = await asyncio.to_thread(complete_forecast, source)
            key = signature(forecast)
            async with self._analysis_slots:
                if key not in self._forecasts:
                    self._forecasts[key] = await asyncio.to_thread(build_report, forecast)
                    if len(self._forecasts) > 16:
                        self._forecasts.popitem(last=False)
        except RuleViolation:
            logger.info("Report forecast needs the final run.")
        except Exception:
            logger.exception("Report forecast failed. The report can still be requested.")

    async def request(self, store: SimulationRuns, source: SimulationRun) -> ReportJob | ReportV2:
        from backend.app.report_assets import load_report

        if source.current.day != 30:
            raise RuleViolation("Finish all 30 days before generating the report.")
        async with self._requests:
            cached = await asyncio.to_thread(load_report, store, source.id)
            if cached is not None:
                return cached
            identifier = report_identifier(source.id)
            if source.id in self._jobs:
                return ReportJob(job_id=identifier, status="running")
            owner = uuid4()
            if not await asyncio.to_thread(_claim, store, identifier, owner):
                return ReportJob(job_id=identifier, status="running")
            task = asyncio.create_task(self._generate(store, source, identifier, owner))
            self._jobs[source.id] = task
            task.add_done_callback(lambda _: self._jobs.pop(source.id, None))
            return ReportJob(job_id=identifier, status="queued")

    async def _generate(
        self, store: SimulationRuns, source: SimulationRun, identifier: UUID, owner: UUID
    ) -> None:
        from backend.agents.report_narrative import enrich_report
        from backend.app.report_analysis import build_report
        from backend.app.report_assets import publish_report

        async def progress(stage: str, percent: int) -> None:
            event = ReportProgress.model_validate(
                {
                    "id": 1,
                    "run_id": source.id,
                    "day": 30,
                    "type": "report_progress",
                    "job_id": identifier,
                    "stage": stage,
                    "percent": percent,
                }
            )
            for _ in range(8):
                try:
                    await asyncio.to_thread(store.emit_buffered, source.id, [event])
                    return
                except StaleDay:
                    await asyncio.sleep(0.1)
                except Exception:
                    logger.exception("Could not write report progress.")
                    return

        try:
            await progress("queued", 0)
            await progress("stress", 20)
            async with self._analysis_slots:
                report = self._forecasts.pop(signature(source), None)
                if report is None:
                    report = await asyncio.to_thread(build_report, source)
            await progress("alternatives", 65)
            report = await enrich_report(store, source, report)
            await progress("pdf", 85)
            await asyncio.to_thread(
                publish_report, store, report, source.blueprint.name, source.locale
            )
            await progress("complete", 100)
        except Exception:
            logger.exception("Report generation failed.")
            await progress("failed", 0)
        finally:
            try:
                await asyncio.to_thread(_release, store, identifier, owner)
            except Exception:
                logger.exception("Could not release the report job lease.")

    async def stop(self) -> None:
        tasks = [*self._jobs.values(), *self._warmers.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._forecasts.clear()


def _claim(store: SimulationRuns, identifier: UUID, owner: UUID) -> bool:
    if not isinstance(store, FirestoreRuns):
        return True
    ref = store.client.collection("bizsim_report_jobs").document(str(identifier))

    @firestore.transactional
    def claim(transaction: firestore.Transaction) -> bool:
        current = ref.get(transaction=transaction).to_dict() or {}
        now = time()
        if float(current.get("expires", 0)) > now:
            return False
        transaction.set(ref, {"owner": str(owner), "expires": now + 150})
        return True

    return bool(retry_aborted_read(lambda: claim(store.client.transaction()))())


def _release(store: SimulationRuns, identifier: UUID, owner: UUID) -> None:
    if not isinstance(store, FirestoreRuns):
        return
    ref = store.client.collection("bizsim_report_jobs").document(str(identifier))

    @firestore.transactional
    def release(transaction: firestore.Transaction) -> None:
        current = ref.get(transaction=transaction).to_dict() or {}
        if current.get("owner") == str(owner):
            transaction.delete(ref)

    retry_aborted_read(lambda: release(store.client.transaction()))()
