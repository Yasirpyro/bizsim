"""Measure agent reliability and engine latency across three complete runs."""

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv

from backend.agents.background import BackgroundAgents
from backend.agents.transport import client_pool
from backend.app.product_runs import SimulationRuns
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import Blueprint, RunRequest
from backend.schemas.stream import StreamEvent, ValidationResult
from scripts.gemini_latency_probe import percentile
from scripts.hosted_agent_probe import HostedProbe


async def run_local(
    blueprint: Blueprint, seed: int, interval: float
) -> tuple[list[StreamEvent], list[int]]:
    store = SimulationRuns()
    saved = store.save_blueprint(blueprint)
    state = store.create(RunRequest(blueprint_id=saved.id, seed=seed))
    manager = BackgroundAgents()
    manager.start(store, store.capture(state.id))
    advance_ms = []
    for day in range(30):
        await asyncio.sleep(interval)
        started = perf_counter()
        with store.reserve(state.id, day):
            result = store.advance(state.id, day, manager.demand(state.id, day + 1))
        manager.after_advance(store, store.capture(state.id), decision=False)
        advance_ms.append(round((perf_counter() - started) * 1000))
        assert result.run.day == day + 1
    await manager.drain()
    return store.events(state.id, 0), advance_ms


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--day-interval", type=float, default=3)
    parser.add_argument("--output", default=".bizsim-local/agent-run-probe.json")
    parser.add_argument("--hosted-origin")
    parser.add_argument("--hosted-env", default=".bizsim-local/cloud-release/vercel.env")
    args = parser.parse_args()
    load_dotenv(".env.local")
    probe = HostedProbe(args.hosted_origin, args.hosted_env) if args.hosted_origin else None
    metrics: list[dict[str, object]] = []
    latencies: list[int] = []
    timeouts = 0
    totals = {agent: {"calls": 0, "live": 0} for agent in ("world", "coach")}
    engine_only_max_ms = 0
    blueprints: tuple[Blueprint, ...] = (
        SERVICE.blueprint,
        PRODUCT.blueprint,
        SERVICE.blueprint,
    )
    for number, blueprint in enumerate(blueprints):
        run = probe.run if probe else run_local
        events, advance_ms = await run(blueprint, 2026 + number, args.day_interval)
        validations = [
            event
            for event in events
            if isinstance(event, ValidationResult)
            and (not event.passed or event.http_status == 200)
        ]
        run_timeouts = sum(entry.failure_reason == "timeout" for entry in validations)
        latencies.extend(entry.latency_ms for entry in validations)
        timeouts += run_timeouts
        engine_only_max_ms = max(
            engine_only_max_ms,
            *(
                value
                for day, value in enumerate(advance_ms, 1)
                if day not in {1, 5, 10, 15, 20, 25, 30}
            ),
        )
        row: dict[str, object] = {
            "run": number + 1,
            "model": blueprint.model,
            "days": 30,
            "engine_p95_ms": percentile(advance_ms, 0.95),
            "engine_max_ms": max(advance_ms),
            "latency_p95_ms": percentile([entry.latency_ms for entry in validations], 0.95),
            "attempts": len(validations),
            "timeouts": run_timeouts,
            "statuses": dict(Counter(str(entry.http_status) for entry in validations)),
        }
        for agent in ("world", "coach"):
            records = [event for event in events if getattr(event, "agent", None) == agent]
            call_ids = {event.call_id for event in records}  # type: ignore[union-attr]
            live_ids = {
                event.call_id
                for event in records
                if isinstance(event, ValidationResult) and event.passed and event.http_status == 200
            }
            fallbacks = sum(event.type == "fallback_used" for event in records)
            row[agent] = {
                "calls": len(call_ids),
                "live": len(live_ids),
                "fallbacks": fallbacks,
                "live_rate": len(live_ids) / len(call_ids) if call_ids else None,
            }
            totals[agent]["calls"] += len(call_ids)
            totals[agent]["live"] += len(live_ids)
        metrics.append(row)
        print(json.dumps(row), flush=True)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    latency_p95 = percentile(latencies, 0.95)
    timeout_rate = timeouts / len(latencies) if latencies else None
    live_rates = {
        agent: counts["live"] / counts["calls"] if counts["calls"] else None
        for agent, counts in totals.items()
    }
    passed = (
        latency_p95 is not None
        and latency_p95 < 5000
        and timeout_rate is not None
        and timeout_rate < 0.05
        and all(rate is not None and rate >= 0.9 for rate in live_rates.values())
        and all(counts["calls"] >= 21 for counts in totals.values())
        and engine_only_max_ms < 2000
    )
    summary = {
        "passed": passed,
        "latency_p95_ms": latency_p95,
        "attempts": len(latencies),
        "timeouts": timeouts,
        "timeout_rate": timeout_rate,
        "agents": totals,
        "live_rates": live_rates,
        "engine_only_max_ms": engine_only_max_ms,
    }
    output.with_suffix(".summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary), flush=True)
    if not passed:
        raise SystemExit("The three-run agent acceptance checks failed.")


if __name__ == "__main__":

    async def run() -> None:
        async with client_pool():
            await main()

    asyncio.run(run())
