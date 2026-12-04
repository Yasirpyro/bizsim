import json
from collections import OrderedDict
from dataclasses import dataclass, replace
from hashlib import sha256
from random import Random
from threading import Lock

from backend.app.product_runs import SimulationRun
from backend.engine import product, service
from backend.engine.decision_events import (
    SelectedEvent,
    advance_product,
    advance_service,
    selected_event,
)
from backend.engine.idea_assumptions import idea_profile
from backend.engine.product import RuleViolation
from backend.engine.risk import component, histogram, percentile, runway, sustained_payback
from backend.scenarios.config import PRODUCT, SERVICE, ProductScenario, ServiceScenario
from backend.schemas.models import (
    CitedClaim,
    DayCitation,
    DecisionSaved,
    LedgerCitation,
    LedgerLine,
    ProductBlueprint,
    Report,
    ScoreComponent,
    StressResult,
    StressResultV2,
)

SCORE_FORMULA = (
    "Weighted sum of return on capital (25%), fixed-cost runway (20%), sustained payback "
    "(15%), cash stability (15%), collection risk (10%), and stress resilience (15%). "
    "Return maps −50% to +100%. Runway maps 0 to 90 days. Payback maps day 1 to day 30 "
    "from 100 to 20 points. Each component is limited to 0–100."
)


def _runway(run: SimulationRun) -> int:
    return runway(run.current.position.cash_pkr, run.blueprint)


def _break_even(run: SimulationRun) -> int | None:
    return sustained_payback([item.position.net_profit_pkr for item in run.snapshots[1:]])


def _median(values: list[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) // 2


@dataclass(frozen=True)
class StressTrials:
    result: StressResultV2
    profits: tuple[int, ...]
    revenues: tuple[int, ...]
    cash: tuple[int, ...]
    minimum_cash: tuple[int, ...]
    runways: tuple[int, ...]


_cache: OrderedDict[str, StressTrials] = OrderedDict()
_cache_lock = Lock()
_CACHE_SIZE = 64


def assumptions_hash(source: SimulationRun) -> str:
    state = {
        "id": str(source.id),
        "seed": source.seed,
        "blueprint": source.blueprint.model_dump(mode="json"),
        "decisions": [item.model_dump(mode="json") for item in source.decisions],
        "initial": repr(source.snapshots[0]),
    }
    return sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _trial_day(
    run: SimulationRun,
    scenario: ProductScenario | ServiceScenario,
    decisions: list[DecisionSaved],
    demand_bps: int,
    event: SelectedEvent | None = None,
) -> tuple[product.Snapshot | service.ServiceSnapshot, list[LedgerLine]]:
    current = run.current
    namespace = (run.original_id or run.id) if run.recorded_replay else run.id
    if isinstance(run.blueprint, ProductBlueprint) and isinstance(current, product.Snapshot):
        assert isinstance(scenario, ProductScenario)
        if event is not None:
            return advance_product(
                current,
                run.blueprint,
                event,
                identifier=namespace,
                seed=run.seed,
                actions=[item.action for item in decisions],
                demand=demand_bps,
                scenario=scenario,
                record_ids=False,
            )
        return product.advance(
            current,
            run.blueprint,
            scenario,
            seed=run.seed,
            run_id=namespace,
            actions=[item.action for item in decisions],
            demand_bps=demand_bps,
            record_ids=False,
        )
    assert isinstance(current, service.ServiceSnapshot) and isinstance(scenario, ServiceScenario)
    assert not isinstance(run.blueprint, ProductBlueprint)
    if event is not None:
        return advance_service(
            current,
            run.blueprint,
            event,
            identifier=namespace,
            seed=run.seed,
            actions=[item.action for item in decisions],
            demand=demand_bps,
            scenario=scenario,
            record_ids=False,
        )
    return service.advance(
        current,
        run.blueprint,
        scenario,
        seed=run.seed,
        run_id=namespace,
        actions=[item.action for item in decisions],
        demand_bps=demand_bps,
        record_ids=False,
    )


def _trial(
    source: SimulationRun,
    seed: int,
    random: Random,
    decisions: dict[int, list[DecisionSaved]],
    recorded: dict[int, SelectedEvent] | None,
) -> SimulationRun:
    demand = round(random.lognormvariate(0, 0.31) * 10_000)
    default_bps = random.randint(0, 2500)
    scenario = (PRODUCT if source.blueprint.model == "product" else SERVICE).model_copy(
        update={
            "price_realization_bps": random.randint(8500, 10500),
            "extra_payment_delay_days": random.randint(0, 20),
            "client_default_bps": default_bps,
            "cost_inflation_bps": random.randint(0, 2000),
        }
    )
    adverse_days = set(random.sample(range(3, 29), random.randint(2, 5)))
    blueprint = source.blueprint.model_copy(
        update={
            "assumption_items": [
                item.model_copy(update={"value": default_bps})
                if item.key == "client_default_bps"
                else item
                for item in source.blueprint.assumption_items
            ]
        }
    )
    run = replace(
        source, blueprint=blueprint, seed=seed, snapshots=source.snapshots[:1], ledger=[], events=[]
    )
    for day in range(1, 31):
        day_demand = (
            demand * (random.randint(4500, 8000) if day in adverse_days else 10_000) // 10_000
        )
        event = None
        if recorded is not None:
            day_demand = day_demand * source.demand_history[day - 1] // 10_000
            event = recorded.get(day)
        try:
            snapshot, lines = _trial_day(run, scenario, decisions[day], day_demand, event)
        except RuleViolation:
            accepted: list[DecisionSaved] = []
            snapshot, lines = _trial_day(run, scenario, accepted, day_demand, event)
            for decision in decisions[day]:
                try:
                    snapshot, lines = _trial_day(
                        run, scenario, [*accepted, decision], day_demand, event
                    )
                except RuleViolation:
                    continue
                accepted.append(decision)
        run.snapshots.append(snapshot)
        run.ledger.extend(lines)
    return run


def stress_trials(source: SimulationRun, *, record_market: bool = False) -> StressTrials:
    if source.current.day != 30:
        raise RuleViolation("Complete day 30 before running the stress test.")
    key = assumptions_hash(source)
    recorded: dict[int, SelectedEvent] | None = None
    if record_market:
        options = {record.day: record.option_id for record in source.card_decisions}
        recorded = {
            event.day: selected_event(source.blueprint.model, event, options[event.day])
            for event in source.applied_events
        }
        archive = [
            source.demand_history,
            [event.model_dump(mode="json") for event in source.applied_events],
            options,
        ]
        key += sha256(json.dumps(archive, sort_keys=True).encode()).hexdigest()
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
            return cached
    rng = Random(source.seed ^ 0x4D37)
    seed_candidates = rng.sample(range(2**32), 201)
    seeds = [seed for seed in seed_candidates if seed != source.seed][:200]
    cash: list[int] = []
    runways: list[int] = []
    payback: list[int] = []
    profits: list[int] = []
    revenues: list[int] = []
    minimum_cash: list[int] = []
    by_day = {
        day: [decision for decision in source.decisions if decision.day == day]
        for day in range(1, 31)
    }
    for seed in seeds:
        run = _trial(source, seed, rng, by_day, recorded)
        position = run.current.position
        cash.append(position.cash_pkr)
        profits.append(position.net_profit_pkr)
        revenues.append(position.revenue_pkr)
        minimum_cash.append(min(item.position.cash_pkr for item in run.snapshots))
        runways.append(_runway(run))
        reached = _break_even(run)
        if reached is not None:
            payback.append(reached)
    result = StressResultV2(
        runs=200,
        profit_chance_bps=sum(value > 0 for value in profits) * 50,
        ruin_chance_bps=sum(value <= 0 for value in minimum_cash) * 50,
        cash_p10=percentile(cash, 10),
        cash_p50=percentile(cash, 50),
        cash_p90=percentile(cash, 90),
        runway_p10=percentile(runways, 10),
        runway_p50=percentile(runways, 50),
        payback_day_p50=percentile(payback, 50) if len(payback) >= 100 else None,
        histogram=histogram(cash),
        varied_factors=[
            "Demand (lognormal)",
            "Realized prices (85–105%)",
            "Payment delay (0–20 days)",
            "Client default (0–25%)",
            "Cost inflation (0–20%)",
            "Seeded adverse events",
        ],
    )
    trials = StressTrials(
        result, tuple(profits), tuple(revenues), tuple(cash), tuple(minimum_cash), tuple(runways)
    )
    with _cache_lock:
        _cache[key] = trials
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return trials


def stress_v2(source: SimulationRun) -> StressResultV2:
    return stress_trials(source).result.model_copy(deep=True)


def stress(source: SimulationRun) -> StressResult:
    trials = stress_trials(source)
    return StressResult(
        runs=200,
        profit_chance_bps=trials.result.profit_chance_bps,
        median_cash_pkr=trials.result.cash_p50,
        worst_cash_pkr=min(trials.cash),
        median_runway_days=min(30, trials.result.runway_p50),
        median_break_even_day=trials.result.payback_day_p50,
    )


def _bounded(value: float) -> float:
    return max(0, min(100, value))


def score_components(source: SimulationRun, tested: StressResultV2) -> list[ScoreComponent]:
    capital = max(1, source.blueprint.starting_capital_pkr)
    position = source.current.position
    roi = position.net_profit_pkr / capital
    payback = _break_even(source)
    cash_values = [item.position.cash_pkr for item in source.snapshots[1:]]
    stable = sum(value >= capital / 5 for value in cash_values) / max(1, len(cash_values))
    minimum = min(cash_values, default=position.cash_pkr)
    overdue = sum(
        item.amount_pkr for item in source.current.receivables if item.due_day <= source.current.day
    )
    overdue_share = overdue / max(1, position.receivables_pkr)
    project_revenue = [
        line.revenue_change_pkr for line in source.ledger if line.revenue_change_pkr > 0
    ]
    concentration = max(project_revenue, default=0) / max(1, position.revenue_pkr)
    return [
        component(
            "return_on_capital",
            "Return on capital",
            2500,
            (roi + 0.5) / 1.5 * 100,
            "Net profit after owner draw divided by initial capital. −50% to +100% maps to 0–100.",
        ),
        component(
            "runway",
            "Fixed-cost runway",
            2000,
            _runway(source) / 90 * 100,
            "Ending cash divided by daily fixed costs and owner draw. 0 to 90 days maps to 0–100.",
        ),
        component(
            "payback",
            "Sustained payback",
            1500,
            0 if payback is None else 100 - (payback - 1) * 80 / 29,
            "First day cumulative profit reaches zero and stays non-negative. "
            "Never reached earns zero.",
        ),
        component(
            "cash_stability",
            "Cash stability",
            1500,
            stable * 60 + _bounded(minimum / capital * 100) * 0.4,
            "60% uses days above 20% of initial capital. "
            "40% uses the minimum cash-to-capital ratio.",
        ),
        component(
            "collection_risk",
            "Collection risk",
            1000,
            100 * (1 - (overdue_share + concentration) / 2),
            "Uses overdue receivables and the largest recognized project "
            "as a client-concentration proxy.",
        ),
        component(
            "stress_resilience",
            "Stress resilience",
            1500,
            tested.profit_chance_bps / 100 * 0.6 + _bounded(tested.cash_p10 / capital * 100) * 0.4,
            "60% uses stress profit chance. 40% uses p10 ending cash relative to initial capital.",
        ),
    ]


def score(source: SimulationRun, tested: StressResultV2 | None = None) -> int:
    components = score_components(source, tested or stress_v2(source))
    return round(sum(item.value * item.weight_bps / 10_000 for item in components))


def _day(text: str, day: int) -> CitedClaim:
    return CitedClaim(text=text, citations=[DayCitation(kind="day", day=day)])


def report(source: SimulationRun) -> Report:
    tested = stress(source)
    position = source.current.position
    margin = (
        position.net_profit_pkr * 10_000 // position.revenue_pkr if position.revenue_pkr else None
    )
    capital = source.blueprint.starting_capital_pkr
    viability_score = score(source)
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
        run=source.state().model_copy(update={"viability_score": viability_score}),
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
        assumptions_used=source.blueprint.assumption_items
        if idea_profile(source.blueprint)
        else [],
    )
