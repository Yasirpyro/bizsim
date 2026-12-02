from dataclasses import replace
from random import Random

from backend.app.product_runs import SimulationRun
from backend.app.replay import try_day
from backend.engine.product import RuleViolation
from backend.schemas.models import CitedClaim, DayCitation, LedgerCitation, Report, StressResult

SCORE_FORMULA = (
    "Average of five equally weighted values: profit margin scaled from −20% to 20%, "
    "days before cash runs out divided by 30, share of days with non-negative cash flow, "
    "one minus unpaid obligations divided by starting capital, and stress-test profit chance. "
    "Each value is limited to 0–100."
)


def _runway(run: SimulationRun) -> int:
    return next((snapshot.day for snapshot in run.snapshots if snapshot.position.cash_pkr <= 0), 30)


def _break_even(run: SimulationRun) -> int | None:
    return next(
        (
            snapshot.day
            for snapshot in run.snapshots[1:]
            if snapshot.position.revenue_pkr > 0 and snapshot.position.net_profit_pkr >= 0
        ),
        None,
    )


def _median(values: list[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) // 2


def stress(source: SimulationRun) -> StressResult:
    if source.current.day != 30:
        raise RuleViolation("Complete day 30 before running the stress test.")
    rng = Random(source.seed ^ 0x4D37)
    seed_candidates = rng.sample(range(2**32), 201)
    seeds = [seed for seed in seed_candidates if seed != source.seed][:200]
    cash: list[int] = []
    runways: list[int] = []
    break_even: list[int] = []
    profits = 0
    by_day = {
        day: [decision for decision in source.decisions if decision.day == day]
        for day in range(1, 31)
    }
    for seed in seeds:
        run = replace(source, seed=seed, snapshots=source.snapshots[:1])
        for day in range(1, 31):
            snapshot, _, _ = try_day(run, by_day[day], 10_000)
            run.snapshots.append(snapshot)
        position = run.current.position
        cash.append(position.cash_pkr)
        profits += int(position.net_profit_pkr > 0)
        runways.append(_runway(run))
        reached = _break_even(run)
        if reached is not None:
            break_even.append(reached)
    return StressResult(
        runs=200,
        profit_chance_bps=profits * 50,
        median_cash_pkr=_median(cash),
        worst_cash_pkr=min(cash),
        median_runway_days=_median(runways),
        median_break_even_day=_median(break_even) if break_even else None,
    )


def _bounded(value: float) -> float:
    return max(0, min(100, value))


def _day(text: str, day: int) -> CitedClaim:
    return CitedClaim(text=text, citations=[DayCitation(kind="day", day=day)])


def report(source: SimulationRun) -> Report:
    tested = stress(source)
    position = source.current.position
    margin = (
        position.net_profit_pkr * 10_000 // position.revenue_pkr if position.revenue_pkr else None
    )
    capital = source.blueprint.starting_capital_pkr
    positive_days = sum(
        after.position.cash_pkr >= before.position.cash_pkr
        for before, after in zip(source.snapshots, source.snapshots[1:])
    )
    score = round(
        sum(
            _bounded(value)
            for value in (
                (margin + 2000) / 40 if margin is not None else 0,
                _runway(source) * 100 / 30,
                positive_days * 100 / 30,
                100 - (position.payables_pkr + position.debt_pkr) * 100 / capital,
                tested.profit_chance_bps / 100,
            )
        )
        / 5
    )
    outcome = (
        "The business ended with a profit and cash available under the modeled assumptions."
        if position.net_profit_pkr > 0 and position.cash_pkr > 0
        else "The business missed a positive profit or cash balance under the modeled assumptions."
    )
    risks = []
    if position.receivables_pkr:
        risks.append(_day("Some sales are still outstanding at the end of the run.", 30))
    if position.payables_pkr or position.debt_pkr:
        risks.append(_day("Unpaid obligations reduce the cash available for future costs.", 30))
    low_cash = min(source.snapshots[1:], key=lambda snapshot: snapshot.position.cash_pkr)
    risks.append(_day("Cash reached its lowest observed balance on this day.", low_cash.day))
    lessons: list[CitedClaim] = []
    if source.ledger:
        line = min(source.ledger, key=lambda entry: entry.cash_change_pkr)
        text = f"The largest cash outflow was recorded as {line.description.lower()}."
        if line.cash_change_pkr < 0:
            lessons.append(
                CitedClaim(text=text, citations=[LedgerCitation(kind="ledger", entry_id=line.id)])
            )
    alternatives = [
        _day("Test a lower spending decision and compare cash and net profit.", low_cash.day)
    ]
    decision_days = sorted(
        {decision.day for decision in source.decisions if decision.day <= source.current.day}
    )
    daily_profit = {
        day: source.snapshots[day].position.net_profit_pkr
        - source.snapshots[day - 1].position.net_profit_pkr
        for day in decision_days
    }
    best, worst = [], []
    if len(daily_profit) > 1:
        best_day = max(daily_profit, key=daily_profit.__getitem__)
        worst_day = min(daily_profit, key=daily_profit.__getitem__)
        best.append(
            _day("This decision day had the highest daily profit among decision days.", best_day)
        )
        worst.append(
            _day("This decision day had the lowest daily profit among decision days.", worst_day)
        )
    return Report(
        run=source.state().model_copy(update={"viability_score": score}),
        initial_capital_pkr=capital,
        margin_bps=margin,
        score_formula=SCORE_FORMULA,
        assessment=[_day(outcome, 30)],
        risks=risks,
        best_decisions=best,
        worst_decisions=worst,
        alternatives=alternatives,
        lessons=lessons,
        stress=tested,
    )
