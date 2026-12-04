from collections.abc import Sequence
from math import floor

from backend.engine.economics import assumption
from backend.schemas.models import Blueprint, CashBin, ScoreComponent


def percentile(values: Sequence[int], percent: int) -> int:
    ordered = sorted(values)
    return ordered[floor((len(ordered) - 1) * percent / 100)]


def histogram(values: Sequence[int]) -> list[CashBin]:
    low, high = min(values), max(values)
    width = max(1, (high - low + 10) // 10)
    counts = [0] * 10
    for value in values:
        counts[min(9, (value - low) // width)] += 1
    return [
        CashBin(low=low + index * width, high=low + (index + 1) * width - 1, count=count)
        for index, count in enumerate(counts)
    ]


def sustained_payback(profits: Sequence[int]) -> int | None:
    if not profits or profits[-1] < 0:
        return None
    last_negative = max((index for index, value in enumerate(profits) if value < 0), default=-1)
    # Positive starting cash does not count as earned profit.
    first = last_negative + 1
    return first + 1 if first < len(profits) and any(profits) else None


def fixed_burn(blueprint: Blueprint) -> float:
    draw = assumption(blueprint, "owner_draw_pkr", blueprint.owner_draw_pkr)
    operating = sum(
        assumption(blueprint, name, cost)
        for name, cost in blueprint.operating_costs_pkr.items()
        if cost
    )
    return operating + draw / 30


def runway(cash: int, blueprint: Blueprint) -> int:
    burn = fixed_burn(blueprint)
    return max(0, int(cash / burn)) if burn else (90 if cash > 0 else 0)


def component(key: str, label: str, weight: int, value: float, detail: str) -> ScoreComponent:
    return ScoreComponent(
        key=key,
        label=label,
        weight_bps=weight,
        value=round(max(0.0, min(100.0, value)), 2),
        detail=detail,
    )
