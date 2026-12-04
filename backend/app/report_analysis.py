"""Deterministic assessment of a completed simulation and recorded alternatives."""

from dataclasses import replace
from statistics import median
from typing import Literal
from uuid import uuid4, uuid5

from backend.app import assessment
from backend.app.alternatives import simulate_alternative
from backend.app.product_runs import SimulationRun, calculate_card_day, initial
from backend.engine.decision_events import selected_event
from backend.engine.economics import assumption
from backend.engine.errors import RuleViolation
from backend.engine.idea_assumptions import idea_profile
from backend.engine.risk import runway
from backend.scenarios.config import PRODUCT
from backend.schemas.models import (
    Action,
    AllocateCapacity,
    AlternativeResult,
    AssumptionItem,
    Blueprint,
    DecisionImpact,
    DecisionSaved,
    Marketing,
    PriceUpdate,
    ProductBlueprint,
    ReportV2,
    SensitivityResult,
    StockPurchase,
    TermsUpdate,
)

Verdict = Literal["viable", "viable_with_conditions", "risky", "not_viable"]
CHANGE_KEYS = (
    "price_up",
    "price_down",
    "marketing_up",
    "marketing_down",
    "capacity_or_supplier",
    "advance_or_prepaid",
    "fixed_cost_down",
    "allocation",
)


def verdict(score: int, profit_chance: int, ruin_chance: int) -> Verdict:
    if ruin_chance > 4_000 or score < 30:
        return "not_viable"
    if score >= 70 and profit_chance >= 7_000 and ruin_chance <= 1_000:
        return "viable"
    if score >= 50 or profit_chance >= 5_000:
        return "viable_with_conditions"
    return "risky"


def set_assumption(blueprint: Blueprint, key: str, value: int) -> Blueprint:
    items = [
        item.model_copy(
            update={"value": value, "low": min(item.low, value), "high": max(item.high, value)}
        )
        if item.key == key
        else item
        for item in blueprint.assumption_items
    ]
    if not any(item.key == key for item in items):
        items.append(
            AssumptionItem(
                key=key,
                low=value,
                high=value,
                value=value,
                source="assumption",
                rationale="A value tested by the simulator.",
            )
        )
    updates: dict[str, object] = {"assumption_items": items}
    if key in blueprint.operating_costs_pkr:
        updates["operating_costs_pkr"] = {**blueprint.operating_costs_pkr, key: value}
    elif key in type(blueprint).model_fields and key != "initial_stock":
        updates[key] = value
    elif isinstance(blueprint, ProductBlueprint):
        first = blueprint.products[0]
        if key == "initial_stock":
            updates[key] = {**blueprint.initial_stock, first.id: value}
        if key in {"price_pkr", "unit_cost_pkr"}:
            updates["products"] = [first.model_copy(update={key: value}), *blueprint.products[1:]]
    elif key in {"price_pkr", "unit_cost_pkr", "hours_per_unit"}:
        first_service = blueprint.services[0]
        updates["services"] = [
            first_service.model_copy(update={key: value}),
            *blueprint.services[1:],
        ]
    return blueprint.model_copy(update=updates)


def _replay(
    source: SimulationRun, blueprint: Blueprint, decisions: list[DecisionSaved], key: str
) -> SimulationRun:
    branch = replace(
        source,
        id=uuid4(),
        blueprint=blueprint,
        snapshots=[initial(blueprint)],
        decisions=[],
        ledger=[],
        events=[],
        event_count=0,
        lease_id=None,
        lease_until=0,
        demand_bps=10_000,
        demand_history=[],
        original_id=source.id,
        divergence_day=1,
        recorded_replay=True,
        pending_card=None,
        pending_answer=None,
    )
    options = {record.day: record.option_id for record in source.card_decisions}
    recorded = {event.day: event for event in source.applied_events}
    for day, demand in enumerate(source.demand_history, 1):
        actions = [decision for decision in decisions if decision.day == day]
        event = (
            selected_event(blueprint.model, recorded[day], options[day])
            if day in recorded
            else None
        )
        snapshot, lines, retained = calculate_card_day(
            branch, actions, demand, event=event, namespace=source.original_id or source.id
        )
        branch.snapshots.append(snapshot)
        branch.ledger.extend(lines)
        branch.decisions.extend(retained)
        branch.demand_history.append(demand)
        branch.demand_bps = demand
    if key in CHANGE_KEYS and branch.current.day != source.current.day:
        raise RuntimeError("The saved market history is incomplete.")
    return branch


def _scaled(value: int, percentage: int) -> int:
    return (value * percentage + 50) // 100


def _change(source: SimulationRun, key: str) -> tuple[str, Blueprint, list[DecisionSaved]]:
    blueprint = source.blueprint
    decisions = source.decisions.copy()
    primary = (
        blueprint.products[0] if isinstance(blueprint, ProductBlueprint) else blueprint.services[0]
    )

    def add(day: int, action: Action) -> None:
        decisions.insert(
            0,
            DecisionSaved(id=uuid5(source.id, f"{key}:{day}"), day=day, action=action),
        )

    if key in {"price_up", "price_down"}:
        direction = 115 if key == "price_up" else 85
        blueprint = set_assumption(blueprint, "price_pkr", _scaled(primary.price_pkr, direction))
        decisions = [
            decision.model_copy(
                update={
                    "action": action.model_copy(
                        update={"price_pkr": _scaled(action.price_pkr, direction)}
                    )
                }
            )
            if isinstance(action := decision.action, PriceUpdate) and action.offer_id == primary.id
            else decision
            for decision in decisions
        ]
        label = (
            "Raise the main offer price 15%" if direction == 115 else "Cut the main offer price 15%"
        )
    elif key in {"marketing_up", "marketing_down"}:
        direction = 130 if key == "marketing_up" else 70
        blueprint = set_assumption(
            blueprint, "marketing_cost_pkr", _scaled(blueprint.marketing_cost_pkr, direction)
        )
        decisions = [
            decision.model_copy(
                update={
                    "action": action.model_copy(
                        update={"spend_pkr": _scaled(action.spend_pkr, direction)}
                    )
                }
            )
            if isinstance(action := decision.action, Marketing)
            else decision
            for decision in decisions
        ]
        label = "Raise the ad budget 30%" if direction == 130 else "Cut the ad budget 30%"
    elif key == "fixed_cost_down":
        for expense, cost in blueprint.operating_costs_pkr.items():
            blueprint = set_assumption(blueprint, expense, _scaled(cost, 80))
        owner_draw = assumption(blueprint, "owner_draw_pkr", blueprint.owner_draw_pkr)
        blueprint = set_assumption(blueprint, "owner_draw_pkr", _scaled(owner_draw, 80))
        label = "Cut fixed costs and owner draw 20%"
    elif key == "advance_or_prepaid":
        if isinstance(blueprint, ProductBlueprint):
            share = assumption(blueprint, "cod_share_bps", PRODUCT.cod_share_bps)
            blueprint = set_assumption(blueprint, "cod_share_bps", min(share, 2500))
            label = "Shift toward prepaid orders"
        else:
            blueprint = set_assumption(blueprint, "advance_share_bps", 5000)
            decisions = [
                decision for decision in decisions if not isinstance(decision.action, TermsUpdate)
            ]
            label = "Take a 50% advance on projects"
    elif key == "capacity_or_supplier":
        if isinstance(blueprint, ProductBlueprint):
            has_purchase = any(isinstance(decision.action, StockPurchase) for decision in decisions)
            decisions = [
                decision.model_copy(
                    update={"action": action.model_copy(update={"payment": "credit"})}
                )
                if isinstance(action := decision.action, StockPurchase)
                else decision
                for decision in decisions
            ]
            if not has_purchase:
                add(
                    5,
                    StockPurchase(
                        kind="buy_stock",
                        quantity=max(1, blueprint.initial_stock.get(primary.id, 1) // 5),
                        payment="credit",
                        product_id=primary.id,
                        supplier_id=PRODUCT.supplier_id,
                    ),
                )
            label = "Restock with supplier credit"
        else:
            add(
                1,
                AllocateCapacity(
                    kind="allocate_capacity",
                    owner_hours=blueprint.daily_capacity_hours,
                    contractor_hours=2,
                ),
            )
            label = "Add two contractor hours per day"
    elif key == "allocation":
        if isinstance(blueprint, ProductBlueprint):
            stock = blueprint.initial_stock.get(primary.id, 0)
            free_cash = initial(blueprint).position.cash_pkr
            extra = max(0, free_cash // max(1, primary.unit_cost_pkr))
            blueprint = set_assumption(
                blueprint, "initial_stock", max(1, min(_scaled(stock, 120), stock + extra))
            )
            label = "Open with a larger stock buffer"
        else:
            blueprint = set_assumption(
                blueprint, "daily_capacity_hours", min(24, blueprint.daily_capacity_hours + 2)
            )
            label = "Allocate two more owner hours per day"
    else:
        raise RuleViolation("Select a listed report improvement.")
    return label, blueprint, decisions


def replay_report_change(source: SimulationRun, key: str) -> SimulationRun:
    if source.current.day != 30:
        raise RuleViolation("Complete day 30 before testing a report improvement.")
    _, blueprint, decisions = _change(source, key)
    return _replay(source, blueprint, decisions, key)


def auto_alternatives(
    source: SimulationRun, baseline: assessment.StressTrials | None = None
) -> list[AlternativeResult]:
    baseline = baseline or assessment.stress_trials(source, record_market=True)
    base_score = assessment.score(source, baseline.result)
    options = []
    for key in CHANGE_KEYS:
        label, blueprint, decisions = _change(source, key)
        branch = _replay(source, blueprint, decisions, key)
        trials = assessment.stress_trials(branch, record_market=True)
        score = assessment.score(branch, trials.result)
        options.append(
            AlternativeResult(
                change_label=label,
                params={"change_key": key, "score": score, "delta_score": score - base_score},
                delta_net_profit=round(median(trials.profits) - median(baseline.profits)),
                delta_profit_chance_bps=trials.result.profit_chance_bps
                - baseline.result.profit_chance_bps,
                delta_min_cash=round(median(trials.minimum_cash) - median(baseline.minimum_cash)),
                delta_runway_days=trials.result.runway_p50 - baseline.result.runway_p50,
            )
        )
    return sorted(
        options,
        key=lambda option: (option.delta_net_profit, option.delta_profit_chance_bps),
        reverse=True,
    )[:3]


def report_assumptions(blueprint: Blueprint) -> list[AssumptionItem]:
    offer = (
        blueprint.products[0] if isinstance(blueprint, ProductBlueprint) else blueprint.services[0]
    )
    inputs = {
        "starting_capital_pkr": blueprint.starting_capital_pkr,
        "price_pkr": offer.price_pkr,
        "unit_cost_pkr": offer.unit_cost_pkr,
        "marketing_cost_pkr": blueprint.marketing_cost_pkr,
        "owner_draw_pkr": blueprint.owner_draw_pkr,
        **blueprint.operating_costs_pkr,
    }
    if isinstance(blueprint, ProductBlueprint):
        inputs.update(
            initial_stock=blueprint.initial_stock[offer.id],
            delivery_cost_pkr=blueprint.delivery_cost_pkr,
            organic_visits=PRODUCT.organic_visits,
        )
    else:
        inputs.update(
            daily_capacity_hours=blueprint.daily_capacity_hours,
            hours_per_unit=blueprint.services[0].hours_per_unit,
            platform_fee_bps=blueprint.platform_fee_bps,
        )
    is_custom = idea_profile(blueprint) is not None
    existing = {
        item.key: item.model_copy(update={"confirmed": False})
        if not is_custom and item.source == "assumption"
        else item
        for item in blueprint.assumption_items
    }
    return [
        *existing.values(),
        *[
            AssumptionItem(
                key=key,
                value=value,
                low=0,
                high=max(1, _scaled(value, 120)),
                source="assumption",
                rationale="Starting blueprint estimate.",
            )
            for key, value in inputs.items()
            if key not in existing
        ],
    ]


def _sensitivity(
    source: SimulationRun, assumptions: list[AssumptionItem]
) -> list[SensitivityResult]:
    profit = source.current.position.net_profit_pkr
    results = []
    for item in assumptions:
        values = [
            max(round(item.low), min(round(item.high), _scaled(round(item.value), n)))
            for n in (80, 120)
        ]
        deltas: list[int] = []
        for value in values:
            try:
                blueprint = set_assumption(source.blueprint, item.key, value)
                branch = _replay(source, blueprint, source.decisions, item.key)
            except RuleViolation:
                deltas.append(0)
            else:
                deltas.append(branch.current.position.net_profit_pkr - profit)
        results.append(
            SensitivityResult(
                key=item.key,
                label=item.key.replace("_", " ").capitalize(),
                delta_net_profit_low=deltas[0],
                delta_net_profit_high=deltas[1],
            )
        )
    return sorted(
        results,
        key=lambda item: max(abs(item.delta_net_profit_low), abs(item.delta_net_profit_high)),
        reverse=True,
    )


def _decision_impacts(source: SimulationRun) -> list[DecisionImpact]:
    saved = {record.card_id: record for record in source.card_decisions}
    results = []
    for card in source.decision_cards:
        record = saved[card.id]
        option = next(option for option in card.options if option.id == record.option_id)
        alternative = max(
            (
                simulate_alternative(source, card.id, other.id)
                for other in card.options
                if other.id != option.id
            ),
            key=lambda change: (change.delta_net_profit, change.delta_min_cash),
        )
        results.append(
            DecisionImpact(
                decision_id=card.id,
                day=card.day,
                choice_label=option.label,
                alternative=alternative,
            )
        )
    original = source.current.position
    for decision in source.decisions:
        branch = _replay(
            source,
            source.blueprint,
            [item for item in source.decisions if item.id != decision.id],
            "skip_decision",
        )
        alternate_position = branch.current.position
        baseline_cash = min(
            snapshot.position.cash_pkr for snapshot in source.snapshots[decision.day :]
        )
        branch_cash = min(
            snapshot.position.cash_pkr for snapshot in branch.snapshots[decision.day :]
        )
        choice = decision.action.kind.replace("_", " ").capitalize()
        results.append(
            DecisionImpact(
                decision_id=decision.id,
                day=decision.day,
                choice_label=choice,
                alternative=AlternativeResult(
                    change_label=f"Skip: {choice}",
                    params={"decision_id": str(decision.id), "day": decision.day},
                    delta_net_profit=alternate_position.net_profit_pkr - original.net_profit_pkr,
                    delta_profit_chance_bps=10_000
                    * (
                        int(alternate_position.net_profit_pkr > 0)
                        - int(original.net_profit_pkr > 0)
                    ),
                    delta_min_cash=branch_cash - baseline_cash,
                    delta_runway_days=runway(alternate_position.cash_pkr, source.blueprint)
                    - runway(original.cash_pkr, source.blueprint),
                ),
            )
        )
    return sorted(
        results,
        key=lambda item: (
            item.alternative.delta_net_profit,
            item.alternative.delta_min_cash,
        ),
    )


def build_report(source: SimulationRun) -> ReportV2:
    trials = assessment.stress_trials(source, record_market=True)
    score = assessment.score(source, trials.result)
    position = source.current.position
    assumptions = report_assumptions(source.blueprint)
    impacts = _decision_impacts(source)
    return ReportV2(
        run=source.state().model_copy(update={"viability_score": score}),
        initial_capital_pkr=source.blueprint.starting_capital_pkr,
        margin_bps=round(position.net_profit_pkr * 10_000 / position.revenue_pkr)
        if position.revenue_pkr
        else None,
        score_formula=assessment.SCORE_FORMULA,
        verdict=verdict(score, trials.result.profit_chance_bps, trials.result.ruin_chance_bps),
        score=score,
        score_components=assessment.score_components(source, trials.result),
        stress=trials.result,
        top_improvements=auto_alternatives(source, trials),
        sensitivity=_sensitivity(source, assumptions),
        best_decisions=impacts[:3],
        worst_decisions=list(reversed(impacts[-3:])),
        assumptions_used=assumptions,
        narrative=[],
    )
