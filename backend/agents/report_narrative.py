"""Write report advice from exact simulation evidence."""

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictInt

from backend.agents.background import BufferedEvents
from backend.agents.coach_claims import validate_claim
from backend.agents.coach_review import format_pkr
from backend.agents.controller import AgentCall
from backend.app.product_runs import SimulationRun, SimulationRuns, StaleDay
from backend.schemas.models import Claim, ClaimMetric, DayCitation, Locale, ReportV2

PROMPT = Path(__file__).with_name("prompts").joinpath("report_narrative.md")
VERDICTS_UR = {
    "viable": "قابل عمل",
    "viable_with_conditions": "شرائط کے ساتھ قابل عمل",
    "risky": "خطرے والا",
    "not_viable": "قابل عمل نہیں",
}
CHANGES_UR = {
    "price_up": "قیمت میں اضافہ",
    "price_down": "قیمت میں کمی",
    "marketing_up": "اشتہاری بجٹ میں اضافہ",
    "marketing_down": "اشتہاری بجٹ میں کمی",
    "capacity_or_supplier": "کام کی گنجائش یا سپلائر کی شرائط بدلنا",
    "advance_or_prepaid": "پیشگی ادائیگی بڑھانا",
    "fixed_cost_down": "مقررہ اخراجات کم کرنا",
    "allocation": "کام یا اسٹاک کی تقسیم بدلنا",
}


class RankedEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rank: Literal[1, 2, 3]
    first_value: StrictInt
    second_value: StrictInt


class NarrativeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    improvement: RankedEvidence
    sensitivity: RankedEvidence | None


def report_evidence(report: ReportV2) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    verdict = {
        "viability_score": report.score,
        "profit_chance_bps": report.stress.profit_chance_bps,
        "ruin_chance_bps": report.stress.ruin_chance_bps,
    }
    alternatives: dict[str, int] = {}
    for rank, item in enumerate(report.top_improvements, 1):
        alternatives[f"replay_{rank}_profit_pkr"] = item.delta_net_profit
        alternatives[f"replay_{rank}_chance_bps"] = item.delta_profit_chance_bps
        alternatives[f"replay_{rank}_minimum_cash_pkr"] = item.delta_min_cash
    sensitivity: dict[str, int] = {}
    for rank, result in enumerate(report.sensitivity[:3], 1):
        sensitivity[f"sensitivity_{rank}_lower_pkr"] = result.delta_net_profit_low
        sensitivity[f"sensitivity_{rank}_higher_pkr"] = result.delta_net_profit_high
    return verdict, alternatives, sensitivity


def validate_narrative(
    proposal: NarrativeProposal, replay: dict[str, int], sensitivity: dict[str, int]
) -> None:
    rank = proposal.improvement.rank
    if (
        proposal.improvement.first_value != replay[f"replay_{rank}_profit_pkr"]
        or proposal.improvement.second_value != replay[f"replay_{rank}_chance_bps"]
    ):
        raise ValueError("The selected replay values must match the returned replay evidence.")
    if proposal.sensitivity is None:
        if sensitivity:
            raise ValueError("Select a sensitivity result when evidence is available.")
        return
    rank = proposal.sensitivity.rank
    if proposal.sensitivity.first_value != sensitivity.get(
        f"sensitivity_{rank}_lower_pkr"
    ) or proposal.sensitivity.second_value != sensitivity.get(f"sensitivity_{rank}_higher_pkr"):
        raise ValueError("The selected sensitivity values must match the returned evidence.")


def fallback_proposal(replay: dict[str, int], sensitivity: dict[str, int]) -> NarrativeProposal:
    return NarrativeProposal(
        improvement=RankedEvidence(
            rank=1,
            first_value=replay["replay_1_profit_pkr"],
            second_value=replay["replay_1_chance_bps"],
        ),
        sensitivity=(
            RankedEvidence(
                rank=1,
                first_value=sensitivity["sensitivity_1_lower_pkr"],
                second_value=sensitivity["sensitivity_1_higher_pkr"],
            )
            if sensitivity
            else None
        ),
    )


def report_claims(
    proposal: NarrativeProposal, report: ReportV2, locale: Locale, turn: str
) -> list[Claim]:
    verdict, replay, sensitivity = report_evidence(report)
    validate_narrative(proposal, replay, sensitivity)
    evidence = verdict | replay | sensitivity
    citation = DayCitation(kind="day", day=30)

    def claim(text: str, names: tuple[str, ...]) -> Claim:
        result = Claim(
            text=text,
            metrics=[
                ClaimMetric(name=name, value=evidence[name], tool_call_id=turn) for name in names
            ],
            citations=[citation],
        )
        validate_claim(result, {turn: evidence}, [citation])
        return result

    chance, ruin = verdict["profit_chance_bps"] / 100, verdict["ruin_chance_bps"] / 100
    rank = proposal.improvement.rank
    alternative = report.top_improvements[rank - 1]
    profit = format_pkr(proposal.improvement.first_value)
    chance_change = proposal.improvement.second_value / 100
    if locale == "ur":
        label = CHANGES_UR.get(str(alternative.params.get("change_key")), alternative.change_label)
        verdict_text = (
            f"سمولیشن کا نتیجہ «{VERDICTS_UR[report.verdict]}» ہے، اسکور {report.score}/100 ہے۔ "
            f"آزمائشوں میں منافع کا امکان {chance:g}% اور کاروباری ناکامی کا امکان {ruin:g}% تھا۔"
        )
        replay_text = (
            f"«{label}» دوبارہ آزمائیں۔ اس تبدیلی سے درمیانی خالص منافع میں "
            f"{profit} اور منافع کے امکان میں {chance_change:+g} فیصد پوائنٹس کا فرق آیا۔"
        )
    else:
        label = alternative.change_label
        verdict_text = (
            f"The simulation rates this plan {report.verdict.replace('_', ' ')} "
            f"at {report.score}/100. In the stress trials, {chance:g}% turned a profit "
            f"and {ruin:g}% ran into financial ruin."
        )
        replay_text = (
            f"Replay “{label}” to compare it with your plan. The change shifted "
            f"median net profit by {profit} and the profit chance by "
            f"{chance_change:+g} percentage points."
        )
    claims = [
        claim(verdict_text, tuple(verdict)),
        claim(replay_text, (f"replay_{rank}_profit_pkr", f"replay_{rank}_chance_bps")),
    ]
    if item := proposal.sensitivity:
        row = report.sensitivity[item.rank - 1]
        low, high = format_pkr(item.first_value), format_pkr(item.second_value)
        text = (
            f"«{row.label}» کو کم کرنے سے خالص منافع میں {low} اور بڑھانے سے {high} کا فرق آیا۔ "
            "فیصلے سے پہلے اس مفروضے کی تصدیق کریں۔"
            if locale == "ur"
            else f"Check “{row.label}” before committing. The lower estimate changed net profit "
            f"by {low} and the higher estimate changed it by {high}."
        )
        claims.append(
            claim(
                text,
                (f"sensitivity_{item.rank}_lower_pkr", f"sensitivity_{item.rank}_higher_pkr"),
            )
        )
    return claims


async def enrich_report(store: SimulationRuns, source: SimulationRun, report: ReportV2) -> ReportV2:
    if report.run.id != source.id or report.run.day != 30 or source.current.day != 30:
        raise ValueError("Report advice requires the completed source run.")
    buffer = BufferedEvents()
    call = AgentCall(buffer, report.run, 30, "coach")
    verdict, replay, sensitivity = report_evidence(report)
    call.tool_event("get_report_verdict", verdict, arguments=f"verdict={report.verdict}")
    call.tool_event("get_report_improvements", replay, arguments="ranks=1–3")
    if sensitivity:
        call.tool_event("get_report_sensitivity", sensitivity, arguments="ranks=1–3")
    result = await call.ask(
        NarrativeProposal,
        "get_report_verdict",
        {
            "verdict": report.verdict,
            "stress": verdict,
            "improvements": replay,
            "sensitivity": sensitivity,
        },
        lambda proposal: validate_narrative(proposal, replay, sensitivity),
        record_tool=False,
        system_instruction=PROMPT.read_text(encoding="utf-8"),
        output_token_limit=240,
    )
    proposal = result or fallback_proposal(replay, sensitivity)
    claims = report_claims(proposal, report, source.locale, str(call.call_id))
    call.message(
        "رپورٹ کا جائزہ تیار ہے۔" if source.locale == "ur" else "Report review ready.", claims
    )
    for attempt in range(20):
        try:
            await asyncio.to_thread(store.emit_buffered, source.id, buffer.events)
        except StaleDay:
            if attempt == 19:
                raise
            await asyncio.sleep(0.1)
        else:
            break
    return report.model_copy(update={"narrative": claims})
