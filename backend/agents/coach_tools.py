"""Collect evidence in one turn before asking the Coach for a review."""

from dataclasses import dataclass

from backend.app.alternatives import simulate_alternative
from backend.app.product_runs import SimulationRun
from backend.app.replay import compare as compare_runs
from backend.engine import risk
from backend.schemas.models import DecisionRecord, LedgerLine


@dataclass(frozen=True)
class ToolResult:
    name: str
    arguments: str
    metrics: dict[str, int]


@dataclass(frozen=True)
class Review:
    tools: tuple[ToolResult, ...]
    focuses: dict[str, tuple[str, str]]
    preferred_focus: str
    selected: str = ""
    alternative: str = ""

    @property
    def metrics(self) -> dict[str, int]:
        return {name: value for tool in self.tools for name, value in tool.metrics.items()}


def get_ledger(run: SimulationRun, start: int, end: int) -> list[LedgerLine]:
    return [line for line in run.ledger if start <= line.day <= end]


def get_day_summary(run: SimulationRun, start: int, day: int) -> ToolResult:
    before, after = run.snapshots[start - 1].position, run.snapshots[day].position
    return ToolResult(
        "get_day_summary",
        f"days={start}–{day}",
        {
            "period_net_profit_pkr": after.net_profit_pkr - before.net_profit_pkr,
            "period_revenue_pkr": after.revenue_pkr - before.revenue_pkr,
            "cash_pkr": after.cash_pkr,
            "receivables_pkr": after.receivables_pkr,
        },
    )


def get_risk_metrics(run: SimulationRun, day: int) -> ToolResult:
    cash = run.snapshots[day].position.cash_pkr
    return ToolResult(
        "get_risk_metrics",
        f"day={day}",
        {"runway_days": risk.runway(cash, run.blueprint)},
    )


def weekly_review(run: SimulationRun) -> Review:
    day = run.current.day
    start = 22 if day == 30 else max(1, day - 6)
    summary = get_day_summary(run, start, day)
    liquidity = get_risk_metrics(run, day)
    focuses = {
        "liquidity": ("cash_pkr", "runway_days"),
        "margin": ("period_revenue_pkr", "period_net_profit_pkr"),
        "collections": ("receivables_pkr", "cash_pkr"),
    }
    preferred = "margin"
    if liquidity.metrics["runway_days"] < 14:
        preferred = "liquidity"
    elif summary.metrics["receivables_pkr"] > max(0, summary.metrics["cash_pkr"] // 2):
        preferred = "collections"
    return Review((summary, liquidity), focuses, preferred)


def decision_review(run: SimulationRun, record: DecisionRecord) -> Review:
    card = next(card for card in run.decision_cards if card.id == record.card_id)
    selected = next(option.label for option in card.options if option.id == record.option_id)
    choices = [
        simulate_alternative(run, record.card_id, option.id)
        for option in card.options
        if option.id != record.option_id
    ]
    best = max(choices, key=lambda result: (result.delta_net_profit, result.delta_min_cash))
    before = run.snapshots[record.day - 1].position
    after = run.snapshots[record.day].position
    evidence = ToolResult(
        "get_decision_result",
        f"decision_id={record.card_id}, option_id={record.option_id}",
        {"chosen_profit_change_pkr": after.net_profit_pkr - before.net_profit_pkr},
    )
    counterfactual = ToolResult(
        "simulate_alternative",
        f"decision_id={record.card_id}, option_id={best.params['option_id']}",
        {
            "alternative_profit_difference_pkr": best.delta_net_profit,
            "alternative_min_cash_difference_pkr": best.delta_min_cash,
            "alternative_runway_difference_days": best.delta_runway_days,
            "alternative_profit_chance_difference_bps": best.delta_profit_chance_bps,
        },
    )
    focuses = {
        "decision_profit": ("chosen_profit_change_pkr", "alternative_profit_difference_pkr"),
        "decision_cash": ("chosen_profit_change_pkr", "alternative_min_cash_difference_pkr"),
    }
    return Review(
        (evidence, counterfactual), focuses, "decision_profit", selected, best.change_label
    )


__all__ = [
    "compare_runs",
    "decision_review",
    "get_day_summary",
    "get_ledger",
    "get_risk_metrics",
    "weekly_review",
]
