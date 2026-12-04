"""Deterministic comparisons of a recorded decision and its alternatives."""

from uuid import UUID

from backend.app.product_runs import SimulationRun
from backend.engine import risk
from backend.engine.errors import RuleViolation
from backend.schemas.models import AlternativeResult


def simulate_alternative(
    source: SimulationRun, decision_id: UUID, option_id: str
) -> AlternativeResult:
    # Replay uses a copy and never makes model calls or writes the alternative to storage.
    from backend.app.replay import replay_card_branch

    card = next((card for card in source.decision_cards if card.id == decision_id), None)
    if card is None:
        raise RuleViolation("No saved decision card matches this alternative.")
    option = next((option for option in card.options if option.id == option_id), None)
    if option is None:
        raise RuleViolation("This option does not belong to the selected decision card.")
    branch = replay_card_branch(source, decision_id, option_id)
    current, alternative = source.current.position, branch.current.position
    original_min = min(snapshot.position.cash_pkr for snapshot in source.snapshots[card.day :])
    alternative_min = min(snapshot.position.cash_pkr for snapshot in branch.snapshots[card.day :])
    return AlternativeResult(
        change_label=option.label,
        params={"decision_id": str(decision_id), "option_id": option_id, "day": card.day},
        delta_net_profit=alternative.net_profit_pkr - current.net_profit_pkr,
        # A fixed seed has a binary profitability outcome, not a distribution forecast.
        delta_profit_chance_bps=(
            int(alternative.net_profit_pkr > 0) - int(current.net_profit_pkr > 0)
        )
        * 10_000,
        delta_min_cash=alternative_min - original_min,
        delta_runway_days=(
            risk.runway(alternative.cash_pkr, source.blueprint)
            - risk.runway(current.cash_pkr, source.blueprint)
        ),
    )
