from dataclasses import dataclass
from random import Random
from uuid import UUID

from backend.engine.product import BPS, DayLedger, RuleViolation, Settlement, settle
from backend.scenarios.config import ServiceScenario
from backend.schemas.models import (
    Action,
    AllocateCapacity,
    LedgerLine,
    Marketing,
    PaymentTerms,
    PriceUpdate,
    ServiceBlueprint,
    ServicePosition,
    TermsUpdate,
)


@dataclass(frozen=True)
class ServiceSnapshot:
    day: int
    position: ServicePosition
    prices: dict[str, int]
    budget: int
    terms: PaymentTerms
    owner_hours: int
    contractor_hours: int = 0
    receivables: tuple[Settlement, ...] = ()


def start(blueprint: ServiceBlueprint, scenario: ServiceScenario) -> ServiceSnapshot:
    capital = blueprint.starting_capital_pkr
    if not scenario.capital_min_pkr <= capital <= scenario.capital_max_pkr:
        raise RuleViolation("Starting capital is outside the service scenario limits.")
    prices = {offer.id: offer.price_pkr for offer in blueprint.services}
    if len(prices) != len(blueprint.services):
        raise RuleViolation("Service IDs must be unique.")
    position = ServicePosition(
        model="service",
        cash_pkr=capital,
        revenue_pkr=0,
        cogs_pkr=0,
        opex_pkr=0,
        net_profit_pkr=0,
        receivables_pkr=0,
        payables_pkr=0,
        debt_pkr=0,
        capacity_hours=blueprint.daily_capacity_hours,
    )
    return ServiceSnapshot(
        0,
        position,
        prices,
        blueprint.marketing_cost_pkr,
        "milestone",
        blueprint.daily_capacity_hours,
    )


def advance(
    previous: ServiceSnapshot,
    blueprint: ServiceBlueprint,
    scenario: ServiceScenario,
    *,
    seed: int,
    run_id: UUID,
    actions: list[Action],
    demand_bps: int = BPS,
) -> tuple[ServiceSnapshot, list[LedgerLine]]:
    if previous.day >= 30:
        raise RuleViolation("This run already finished.")
    day = previous.day + 1
    ledger = DayLedger(run_id, day, previous.position)
    receivables = settle(
        previous.receivables, ledger, incoming=True, incoming_label="Client payment received"
    )
    prices = previous.prices.copy()
    budget, terms = previous.budget, previous.terms
    owner, contractor = previous.owner_hours, previous.contractor_hours
    rate = scenario.contractor_cost_per_hour_pkr
    for action in actions:
        if isinstance(action, PriceUpdate):
            if action.offer_id not in prices:
                raise RuleViolation("Select a listed service.")
            prices[action.offer_id] = action.price_pkr * (BPS - action.discount_bps) // BPS
        elif isinstance(action, Marketing):
            if action.spend_pkr > max(0, ledger.cash):
                raise RuleViolation("Available cash does not cover the daily marketing budget.")
            budget = action.spend_pkr
        elif isinstance(action, TermsUpdate):
            terms = action.terms
        elif isinstance(action, AllocateCapacity):
            if action.owner_hours > blueprint.daily_capacity_hours:
                raise RuleViolation("Owner hours exceed the blueprint capacity.")
            if action.contractor_hours * rate > max(0, ledger.cash):
                raise RuleViolation("Available cash does not cover contractor hours.")
            owner, contractor = action.owner_hours, action.contractor_hours
        else:
            raise RuleViolation("This action is not supported by the service scenario.")

    hired = min(contractor, max(0, ledger.cash) // rate) if rate else contractor
    if hired * rate:
        ledger.record("Contractor booking", cash=-hired * rate, opex=hired * rate)
    spending = min(budget, max(0, ledger.cash))
    if spending:
        ledger.record("Marketing spend", cash=-spending, opex=spending)
    for expense, cost in blueprint.operating_costs_pkr.items():
        if cost:
            ledger.record(f"Operating cost: {expense}", cash=-cost, opex=cost)

    random = Random((seed << 8) | day)
    for event in scenario.events:
        if event.day == day:
            demand_bps = demand_bps * event.demand_bps // BPS
            ledger.record(event.title)
    leads = (
        (scenario.organic_leads + spending // scenario.cost_per_paid_lead_pkr) * demand_bps // BPS
    )
    available = owner + hired
    min_hours = min(offer.hours_per_unit for offer in blueprint.services)
    for _ in range(leads):
        if available < min_hours:
            break
        offer = random.choice(blueprint.services)
        price = prices[offer.id]
        threshold = min(BPS, scenario.win_bps * (offer.price_pkr + 1) // (price + 1))
        if random.randrange(BPS) >= threshold or offer.hours_per_unit > available:
            continue
        available -= offer.hours_per_unit
        revenue = price if offer.pricing == "fixed" else price * offer.hours_per_unit
        paid, delay = payment(revenue, terms, scenario.milestone_delay_days)
        if revenue > paid:
            receivables.append(Settlement(day + delay, revenue - paid))
        fee = revenue * blueprint.platform_fee_bps // BPS
        ledger.record(
            "Design project delivered", cash=paid, revenue=revenue, cogs=offer.unit_cost_pkr
        )
        if fee or offer.unit_cost_pkr:
            ledger.record(
                "Project costs and platform fee", cash=-fee - offer.unit_cost_pkr, opex=fee
            )

    revenue = previous.position.revenue_pkr + sum(line.revenue_change_pkr for line in ledger.lines)
    cogs = previous.position.cogs_pkr + sum(line.cogs_change_pkr for line in ledger.lines)
    opex = previous.position.opex_pkr + sum(line.opex_change_pkr for line in ledger.lines)
    position = ServicePosition(
        model="service",
        cash_pkr=ledger.cash,
        revenue_pkr=revenue,
        cogs_pkr=cogs,
        opex_pkr=opex,
        net_profit_pkr=revenue - cogs - opex,
        receivables_pkr=sum(item.amount_pkr for item in receivables),
        payables_pkr=0,
        debt_pkr=0,
        capacity_hours=available,
    )
    return (
        ServiceSnapshot(
            day, position, prices, budget, terms, owner, contractor, tuple(receivables)
        ),
        ledger.lines,
    )


def payment(revenue: int, terms: PaymentTerms, milestone: int) -> tuple[int, int]:
    if terms == "advance":
        return revenue, 0
    if terms == "milestone":
        return revenue // 2, milestone
    return 0, 15 if terms == "net_15" else 30
