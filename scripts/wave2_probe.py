"""Verify decision cards and Coach reviews through a hosted API."""

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import UUID

from backend.app.firestore_runs import event_schema
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    AdvanceResult,
    Claim,
    DecisionCard,
    DecisionRecord,
    ReplayResult,
    RunSession,
    RunState,
)
from backend.schemas.stream import (
    AgentMessage,
    DecisionApplied,
    DecisionRequired,
    FallbackUsed,
    ToolCalled,
    ValidationResult,
)
from scripts.gemini_latency_probe import percentile
from scripts.hosted_agent_probe import HostedProbe

WEEKLY_DAYS = {7, 14, 21, 30}


@dataclass
class Result:
    state: RunState
    cards: list[DecisionCard]
    records: list[DecisionRecord]
    advances_ms: list[int]
    coach_reviews: int
    coach_validated: int
    coach_live: int
    claims: int
    attempts: list[ValidationResult]


async def simulate(
    probe: HostedProbe, blueprint_id: str, seed: int, auto: bool, interval: float
) -> Result:
    request = {"blueprint_id": blueprint_id, "seed": seed}
    created = RunState.model_validate(await asyncio.to_thread(probe.request, "/runs", request))
    path = f"/runs/{created.id}"
    advances_ms = []
    manual_cards = []
    async with probe.listen(path):
        for day in range(1, 31):
            await asyncio.sleep(interval)
            body = {"expected_day": day - 1, "auto_default": auto}
            started = perf_counter()
            advance = AdvanceResult.model_validate(
                await asyncio.to_thread(probe.request, path + "/advance", body)
            )
            advances_ms.append(round((perf_counter() - started) * 1000))
            if not auto and advance.pending_card is not None:
                card = advance.pending_card
                assert advance.run.day == day - 1, f"Card did not pause day {day}"
                assert card.day == day
                reopened = RunSession.model_validate(
                    await asyncio.to_thread(probe.request, path + "/session")
                )
                assert reopened.pending_card == card, "Paused card did not survive reopening"
                answer = {"card_id": str(card.id), "option_id": card.default_option_id}
                record = DecisionRecord.model_validate(
                    await asyncio.to_thread(probe.request, path + "/cards/answer", answer)
                )
                assert record.card_id == card.id and record.source == "user"
                advance = AdvanceResult.model_validate(
                    await asyncio.to_thread(probe.request, path + "/advance", body)
                )
                manual_cards.append(card.id)
            assert advance.run.day == day, f"Expected day {day}, got {advance.run.day}"

        for _ in range(40):
            rows = await asyncio.to_thread(probe.request, path + "/log")
            events = [event_schema.validate_python(row) for row in rows]
            records = [event.decision for event in events if isinstance(event, DecisionApplied)]
            expected_reviews = Counter((day, "get_day_summary") for day in WEEKLY_DAYS)
            expected_reviews.update((record.day, "get_decision_result") for record in records)
            review_tools = {
                event.call_id: event.tool
                for event in events
                if isinstance(event, ToolCalled)
                and event.tool in {"get_day_summary", "get_decision_result"}
            }
            reviews = [
                event
                for event in events
                if isinstance(event, AgentMessage) and event.agent == "coach"
            ]
            completed = Counter(
                (event.day, review_tools.get(event.call_id, "")) for event in reviews
            )
            if expected_reviews == completed:
                break
            await asyncio.sleep(1)
        else:
            raise TimeoutError(
                f"Coach reviews missing by day: {dict(expected_reviews - completed)}"
            )

    cards = [event.card for event in events if isinstance(event, DecisionRequired)]
    assert len(cards) >= 8 and len(cards) == len(records)
    assert Counter(record.card_id for record in records) == Counter(card.id for card in cards)
    assert max(Counter((card.day - 1) // 7 for card in cards).values()) <= 2
    assert all(record.source == ("auto_default" if auto else "user") for record in records)
    if not auto:
        assert manual_cards == [card.id for card in cards]
    assert sum(event.type == "engine_applied" for event in events) == 30
    assert sum(event.type == "day_advanced" for event in events) == 30
    assert [event.id for event in events] == list(range(1, len(events) + 1))

    fallbacks = {event.call_id for event in events if isinstance(event, FallbackUsed)}
    verified = {
        event.call_id for event in events if isinstance(event, ValidationResult) and event.passed
    }
    live = {
        event.call_id
        for event in events
        if isinstance(event, ValidationResult) and event.passed and event.http_status == 200
    }
    evidence: dict[tuple[str, str], int] = {}
    for event in events:
        if isinstance(event, ToolCalled) and event.agent == "coach" and event.result_summary:
            metrics = json.loads(event.result_summary)
            for name, value in metrics.items():
                evidence[(str(event.call_id), name)] = value
    claim_count = 0
    for review in reviews:
        assert review.claims, f"Coach review has no claim on day {review.day}"
        for claim in review.claims:
            assert isinstance(claim, Claim) and claim.metrics
            for metric in claim.metrics:
                assert metric.tool_call_id == str(review.call_id)
                assert evidence.get((metric.tool_call_id, metric.name)) == metric.value
            claim_count += 1
    call_ids = {review.call_id for review in reviews}
    return Result(
        state=advance.run,
        cards=cards,
        records=records,
        advances_ms=advances_ms,
        coach_reviews=len(call_ids),
        coach_validated=len((call_ids & verified) - fallbacks),
        coach_live=len((call_ids & live) - fallbacks),
        claims=claim_count,
        attempts=[
            event
            for event in events
            if isinstance(event, ValidationResult)
            and (not event.passed or event.http_status == 200)
        ],
    )


async def check_replays(probe: HostedProbe, result: Result) -> int:
    by_id: dict[UUID, DecisionRecord] = {record.card_id: record for record in result.records}
    for card in result.cards:
        record = by_id[card.id]
        option = next(option for option in card.options if option.id != record.option_id)
        replay = ReplayResult.model_validate(
            await asyncio.to_thread(
                probe.request,
                f"/runs/{result.state.id}/replay",
                {"decision_id": str(card.id), "alternative_option_id": option.id},
            )
        )
        assert replay.branch_day == card.day and replay.branch.day == 30
        session = RunSession.model_validate(
            await asyncio.to_thread(probe.request, f"/runs/{replay.branch.id}/session")
        )
        replayed_day = next(item for item in session.days if item.run.day == card.day)
        assert any(decision.option_id == option.id for decision in replayed_day.decision_records), (
            f"Replay did not apply {option.id} on day {card.day}"
        )
    return len(result.cards)


def selections(result: Result) -> list[tuple[int, str]]:
    return [(record.day, record.option_id) for record in result.records]


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--proxy-env", default=".bizsim-local/cloud-release/vercel.env")
    parser.add_argument("--output", default=".bizsim-local/wave2-acceptance.json")
    parser.add_argument("--day-interval", type=float, default=2.4)
    parser.add_argument("--seed", type=int, default=2028)
    args = parser.parse_args()
    probe = HostedProbe(args.origin, args.proxy_env)
    service = await asyncio.to_thread(
        probe.request, "/blueprints", SERVICE.blueprint.model_dump(mode="json")
    )
    product = await asyncio.to_thread(
        probe.request, "/blueprints", PRODUCT.blueprint.model_dump(mode="json")
    )
    cases = [
        (service["id"], args.seed, False),
        (service["id"], args.seed, True),
        (product["id"], args.seed + 1, True),
    ]
    results: list[Result] = []
    rows = []
    for blueprint_id, seed, auto in cases:
        result = await simulate(probe, blueprint_id, seed, auto, args.day_interval)
        results.append(result)
        row = {
            "model": result.state.position.model,
            "defaults": auto,
            "cards": len(result.cards),
            "coach_reviews": result.coach_reviews,
            "coach_validated": result.coach_validated,
            "coach_live": result.coach_live,
            "metrics_bearing_claims": result.claims,
            "advance_max_ms": max(result.advances_ms),
        }
        rows.append(row)
        print(json.dumps(row), flush=True)
    manual, automatic, _ = results
    assert manual.state.position == automatic.state.position
    assert selections(manual) == selections(automatic)
    replayed = await check_replays(probe, manual)
    total = sum(result.coach_reviews for result in results)
    rate = sum(result.coach_validated for result in results) / total
    attempts = [attempt for result in results for attempt in result.attempts]
    latency = percentile([attempt.latency_ms for attempt in attempts], 0.95)
    timeouts = sum(attempt.failure_reason == "timeout" for attempt in attempts)
    summary = {
        "runs": rows,
        "replayed_cards": replayed,
        "coach_validated_rate": rate,
        "gemini_attempts": len(attempts),
        "gemini_p95_ms": latency,
        "gemini_timeouts": timeouts,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)
    if rate < 0.90:
        raise SystemExit("The Coach missed the 90% validation target.")


if __name__ == "__main__":
    asyncio.run(main())
