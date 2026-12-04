"""Measure the deployed report, its replay, and its anonymous share links."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import AdvanceResult, DecisionRequest, ReportJob, ReportV2, RunState
from scripts.hosted_agent_probe import HostedProbe


async def verify_report(
    probe: HostedProbe, model: str, seed: int, locale: str, decisions: list[DecisionRequest]
) -> dict[str, object]:
    scenario = PRODUCT if model == "product" else SERVICE
    saved = await asyncio.to_thread(
        probe.request, "/blueprints", scenario.blueprint.model_dump(mode="json")
    )
    created = RunState.model_validate(
        await asyncio.to_thread(
            probe.request, "/runs", {"blueprint_id": saved["id"], "seed": seed, "locale": locale}
        )
    )
    path = f"/runs/{created.id}"
    async with probe.listen(path):
        for day in range(30):
            for decision in decisions:
                if decision.day == day + 1:
                    await asyncio.to_thread(
                        probe.request, path + "/decisions", decision.model_dump(mode="json")
                    )
            advanced = AdvanceResult.model_validate(
                await asyncio.to_thread(
                    probe.request,
                    path + "/advance",
                    {"expected_day": day, "auto_default": True},
                )
            )
            assert advanced.run.day == day + 1
        started = perf_counter()
        pending_job: ReportJob | None = None
        for _ in range(130):
            data = await asyncio.to_thread(probe.request, path + "/report", {})
            if "job_id" not in data:
                report = ReportV2.model_validate(data)
                break
            job = ReportJob.model_validate(data)
            assert pending_job is None or pending_job.job_id == job.job_id
            pending_job = job
            await asyncio.sleep(1)
        else:
            raise TimeoutError("The hosted report did not finish.")
        job_ms = round((perf_counter() - started) * 1000)
        started = perf_counter()
        cached = ReportV2.model_validate(
            await asyncio.to_thread(probe.request, path + "/report", {})
        )
        cached_ms = round((perf_counter() - started) * 1000)
        assert report == cached and cached_ms < 3000
        events = await asyncio.to_thread(probe.request, path + "/log")
        assert any(event["type"] == "report_progress" for event in events)

    assert report.hosted_url and report.pdf_url
    assert report.best_decisions and report.worst_decisions and report.narrative
    assert len(report.assumptions_used) > 0 and len(report.sensitivity) > 0
    assert report.stress.runs == sum(bar.count for bar in report.stress.histogram)
    started = perf_counter()
    with urlopen(report.hosted_url, timeout=10) as response:
        assert response.headers["Content-Type"].startswith("text/html")
        html = response.read()
    share_ms = round((perf_counter() - started) * 1000)
    assert len(html) > 1000 and share_ms < 3000
    with urlopen(report.pdf_url, timeout=10) as response:
        assert response.headers["Content-Type"].startswith("application/pdf")
        assert response.headers["Content-Disposition"].startswith("attachment;")
        pdf = response.read()
        assert pdf.startswith(b"%PDF-")
    alternative = report.top_improvements[0]
    change = alternative.params["change_key"]
    branch = await asyncio.to_thread(probe.request, path + "/report/replay", {"change_key": change})
    assert branch["branch"]["day"] == 30
    assert branch["branch"]["viability_score"] == alternative.params["score"]
    branch_id = branch["branch"]["id"]
    compared = await asyncio.to_thread(probe.request, path + f"/compare?branch_id={branch_id}")
    assert compared["alternative"]["id"] == branch_id and compared["original"]["day"] == 30
    return {
        "run_id": str(created.id),
        "model": model,
        "locale": locale,
        "seed": seed,
        "score": report.score,
        "verdict": report.verdict,
        "top_change": change,
        "top_change_metrics": alternative.params,
        "replay_score": branch["branch"].get("viability_score"),
        "job_ms": job_ms,
        "cached_ms": cached_ms,
        "share_ms": share_ms,
        "pdf_bytes": len(pdf),
        "hosted_url": report.hosted_url,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--proxy-env", default=".bizsim-local/cloud-release/vercel.env")
    parser.add_argument("--product-seed", type=int, default=2026)
    parser.add_argument("--service-seed", type=int, default=2026)
    parser.add_argument("--paths", type=Path)
    parser.add_argument("--output", default=".bizsim-local/report-acceptance.json")
    args = parser.parse_args()
    paths = json.loads(args.paths.read_text(encoding="utf-8")) if args.paths else {}
    probe = HostedProbe(args.origin, args.proxy_env)
    results = []
    for model, seed, locale in (
        ("product", args.product_seed, "en"),
        ("service", args.service_seed, "ur"),
    ):
        plan = paths.get(model, {})
        result = await verify_report(
            probe,
            model,
            plan.get("seed", seed),
            plan.get("locale", locale),
            [DecisionRequest.model_validate(item) for item in plan.get("decisions", [])],
        )
        print(json.dumps(result, ensure_ascii=False), flush=True)
        results.append(result)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
