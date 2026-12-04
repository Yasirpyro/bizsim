"""Publish immutable report snapshots and serve their unlisted share links."""

from dataclasses import dataclass
from os import getenv
from re import fullmatch
from secrets import token_urlsafe
from threading import Lock
from uuid import UUID
from weakref import WeakKeyDictionary

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response
from google.api_core.exceptions import AlreadyExists

from backend.app.firestore_runs import FirestoreRuns
from backend.app.product_runs import SimulationRuns, UnknownResource
from backend.app.report_rendering import render_html, render_pdf
from backend.schemas.models import Locale, ReportV2

SHARE_PATH = "/shared/reports"
HEADERS = {
    "Cache-Control": "private, max-age=300",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
}
MAX_ASSET_BYTES = 900_000


@dataclass(frozen=True)
class SharedReport:
    html: str
    pdf: bytes


@dataclass(frozen=True)
class ReportRecord:
    share_id: str
    report_json: str
    assets: SharedReport


memory_reports: WeakKeyDictionary[SimulationRuns, dict[UUID, ReportRecord]] = WeakKeyDictionary()
memory_lock = Lock()


def load_report(store: SimulationRuns, run_id: UUID) -> ReportV2 | None:
    if isinstance(store, FirestoreRuns):
        document = store.client.collection("bizsim_reports").document(str(run_id))
        data = document.get().to_dict()
        return ReportV2.model_validate_json(data["report"]) if data else None
    with memory_lock:
        item = memory_reports.get(store, {}).get(run_id)
    return ReportV2.model_validate_json(item.report_json) if item else None


def publish_report(store: SimulationRuns, report: ReportV2, title: str, locale: Locale) -> ReportV2:
    saved = load_report(store, report.run.id)
    if saved is not None:
        return saved
    share_id = token_urlsafe(24)
    origin = getenv("FIREBASE_REPORT_ORIGIN", "").rstrip("/")
    prefix = origin or "/api"
    location = f"{prefix}{SHARE_PATH}/{share_id}"
    complete = report.model_copy(update={"hosted_url": location, "pdf_url": f"{location}/pdf"})
    html = render_html(complete, title, locale)
    pdf = render_pdf(complete, title, locale)
    snapshot = complete.model_dump_json()
    if max(len(snapshot.encode()), len(html.encode()) + len(pdf)) > MAX_ASSET_BYTES:
        raise ValueError("The generated report is too large to publish.")
    if isinstance(store, FirestoreRuns):
        batch = store.client.batch()
        batch.create(
            store.client.collection("bizsim_reports").document(str(report.run.id)),
            {"report": snapshot},
        )
        batch.create(
            store.client.collection("bizsim_report_shares").document(share_id),
            {"html": html, "pdf": pdf},
        )
        try:
            batch.commit()
        except AlreadyExists:
            saved = load_report(store, report.run.id)
            if saved is not None:
                return saved
            raise
    else:
        with memory_lock:
            item = memory_reports.setdefault(store, {}).setdefault(
                report.run.id, ReportRecord(share_id, snapshot, SharedReport(html, pdf))
            )
        return ReportV2.model_validate_json(item.report_json)
    return complete


def _shared_report(store: SimulationRuns, share_id: str) -> SharedReport:
    if fullmatch(r"[A-Za-z0-9_-]{32}", share_id) is None:
        raise UnknownResource("Report not found.")
    if isinstance(store, FirestoreRuns):
        data = store.client.collection("bizsim_report_shares").document(share_id).get().to_dict()
        if data is not None:
            return SharedReport(html=data["html"], pdf=data["pdf"])
    else:
        with memory_lock:
            for item in memory_reports.get(store, {}).values():
                if item.share_id == share_id:
                    return item.assets
    raise UnknownResource("Report not found.")


def make_report_asset_router(store: SimulationRuns) -> APIRouter:
    router = APIRouter()

    @router.get(f"{SHARE_PATH}/{{share_id}}", response_class=HTMLResponse)
    def shared_html(share_id: str) -> HTMLResponse:
        asset = _shared_report(store, share_id)
        return HTMLResponse(
            asset.html,
            headers={
                **HEADERS,
                "Content-Security-Policy": (
                    "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
                    "base-uri 'none'; form-action 'none'"
                ),
            },
        )

    @router.get(f"{SHARE_PATH}/{{share_id}}/pdf", response_class=Response)
    def shared_pdf(share_id: str) -> Response:
        asset = _shared_report(store, share_id)
        return Response(
            asset.pdf,
            media_type="application/pdf",
            headers={**HEADERS, "Content-Disposition": 'attachment; filename="bizsim-report.pdf"'},
        )

    return router
