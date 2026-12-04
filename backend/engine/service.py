from dataclasses import dataclass, replace
from random import Random
from uuid import UUID

from backend.engine.economics import assumption, inflated, owner_draw
from backend.engine.errors import RuleViolation
from backend.engine.opportunities import SERVICE_ISSUES, ServiceIssue, pause_ads, scenario_id
from backend.engine.product import BPS, DayLedger, Settlement, settle
from backend.scenarios.config import ServiceScenario
from backend.schemas.models import (
    Action,
    AllocateCapacity,
    ClientWork,
    EventResponse,
    LedgerLine,
    Marketing,
    PaymentTerms,
    PriceUpdate,
    ServiceBlueprint,
    ServiceOffer,
    ServicePosition,
    TermsUpdate,
)


@dataclass(frozen=True)
class Booking:
    due_day: int
    hours: int
    revenue_pkr: int
    cost_pkr: int
    terms: PaymentTerms
    remaining_hours: int | None = None
    advance_paid_pkr: int = 0
    defaulted: bool = False
    late_days: int = 0


@dataclass(frozen=True)
class Proposal:
    due_day: int
    service_id: str


def client_offer(blueprint: ServiceBlueprint, day: int) -> ServiceOffer | None:
    if (day - 1) % 3:
        return None
    return blueprint.services[((day - 1) // 3) % len(blueprint.services)]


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
    bookings: tuple[Booking, ...] = ()
    reputation_bps: int = BPS
    client_events: bool = False
    realistic_economics: bool = False
    pipeline: tuple[Proposal, ...] = ()


def outstanding_issue(previous: ServiceSnapshot) -> ServiceIssue | None:
    if not previous.client_events:
        return None
    day = previous.day + 1
    if day in {9, 17, 23} and any(item.due_day <= day for item in previous.receivables):
        return "late_payment"
    if day in {5, 12, 20, 28} and previous.position.revenue_pkr > 0:
        return "revision"
    return None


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
        bookings=tuple(
            Booking(
                scenario.project_min_days,
                offer.hours_per_unit,
                offer.price_pkr
                if offer.pricing == "fixed"
                else offer.price_pkr * offer.hours_per_unit,
                offer.unit_cost_pkr,
                "milestone",
                remaining_hours=offer.hours_per_unit,
            )
            for index in range(assumption(blueprint, "active_clients", 0, 0, 20))
            for offer in [blueprint.services[index % len(blueprint.services)]]
        ),
        client_events=True,
        realistic_economics=True,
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
    record_ids: bool = True,
) -> tuple[ServiceSnapshot, list[LedgerLine]]:
    if previous.day >= 30:
        raise RuleViolation("This run already finished.")
    if not previous.realistic_economics:
        scenario = scenario.model_copy(update={"cost_per_paid_lead_pkr": 500, "win_bps": 3600})
    day = previous.day + 1
    ledger = DayLedger(run_id, day, previous.position, record_ids=record_ids)
    invoices = list(previous.receivables)
    issue = outstanding_issue(previous)
    response = next(
        (
            action
            for action in actions
            if isinstance(action, EventResponse)
            and issue is not None
            and action.event_id == scenario_id("service", issue, day)
        ),
        None,
    )
    revision_hours = 0
    reputation = previous.reputation_bps
    if issue and response and response.option_id not in SERVICE_ISSUES[issue][1]:
        raise RuleViolation("Select a listed client event response.")
    if issue == "late_payment":
        invoice = next(index for index, item in enumerate(invoices) if item.due_day <= day)
        if response and response.option_id == "follow_up":
            if ledger.cash < 250:
                raise RuleViolation("Available cash does not cover the payment follow-up fee.")
            ledger.record("Client payment followed up", cash=-250, opex=250)
        else:
            invoices[invoice] = replace(invoices[invoice], due_day=day + 3)
            ledger.record("Client payment deferred by three days")
    if issue == "revision" and response:
        revision_hours = 2 if response.option_id == "accept_revision" else 1
        if revision_hours == 1:
            reputation = max(7000, reputation - 500)
    receivables = settle(
        tuple(invoices), ledger, incoming=True, incoming_label="Client payment received"
    )
    prices = previous.prices.copy()
    budget, terms = previous.budget, previous.terms
    owner, contractor = previous.owner_hours, previous.contractor_hours
    rate = scenario.contractor_cost_per_hour_pkr
    if previous.realistic_economics:
        rate = inflated(
            assumption(blueprint, "contractor_cost_per_hour_pkr", rate), scenario.cost_inflation_bps
        )
    bookings = list(previous.bookings)
    offer = client_offer(blueprint, day)
    pause = False
    responded = False
    issue_handled = False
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
        elif isinstance(action, ClientWork):
            if offer is None or action.opportunity_id != scenario_id("service", "client", day):
                raise RuleViolation("Select the current client opportunity.")
            booked = book_client(action, offer, prices[offer.id], terms, day, ledger)
            if booked:
                bookings.append(booked)
            offer = None
        elif isinstance(action, EventResponse):
            if response and action.event_id == response.event_id:
                if issue_handled:
                    raise RuleViolation("This client event already has a response.")
                issue_handled = True
                continue
            if responded:
                raise RuleViolation("This market event already has a response.")
            pause = pause_ads(
                action, "service", day, any(event.day == day for event in scenario.events)
            )
            responded = True
            ledger.record(
                "Paused advertising for market event"
                if pause
                else "Kept advertising during market event"
            )
        else:
            raise RuleViolation("This action is not supported by the service scenario.")

    hired = min(contractor, max(0, ledger.cash) // rate) if rate else contractor
    if hired * rate:
        ledger.record("Contractor booking", cash=-hired * rate, opex=hired * rate)
    spending = 0 if pause else min(budget, max(0, ledger.cash))
    if spending:
        ledger.record("Marketing spend", cash=-spending, opex=spending)
    for expense, cost in blueprint.operating_costs_pkr.items():
        if cost:
            if previous.realistic_economics:
                cost = inflated(assumption(blueprint, expense, cost), scenario.cost_inflation_bps)
            ledger.record(f"Operating cost: {expense}", cash=-cost, opex=cost)
    if previous.realistic_economics:
        draw = owner_draw(blueprint, day)
        if draw:
            ledger.record("Owner living cost", cash=-draw, opex=draw)

    random = Random((seed << 8) | day)
    for event in scenario.events:
        if event.day == day:
            demand_bps = demand_bps * event.demand_bps // BPS
            ledger.record(event.title)
    demand_bps = demand_bps * reputation // BPS
    leads = (
        (scenario.organic_leads + spending // scenario.cost_per_paid_lead_pkr) * demand_bps // BPS
    )
    available = owner + hired
    if revision_hours:
        if revision_hours > available:
            raise RuleViolation("Available hours do not cover the revision.")
        available -= revision_hours
        ledger.record(
            "Client revision completed" if revision_hours == 2 else "Limited client revision"
        )
    outstanding: list[Booking] = []
    for booking in bookings:
        if booking.remaining_hours is not None:
            worked = min(booking.remaining_hours, available)
            available -= worked
            booking = replace(booking, remaining_hours=booking.remaining_hours - worked)
            if booking.due_day > day or booking.remaining_hours:
                outstanding.append(booking)
                if booking.due_day <= day:
                    reputation = max(5000, reputation - 200)
                    ledger.record("Client project delayed by capacity")
                continue
            deliver_project(ledger, blueprint, scenario, booking, receivables)
            continue
        if booking.due_day > day or booking.hours > available:
            outstanding.append(booking)
            if booking.due_day <= day:
                ledger.record("Booked client work delayed by capacity")
            continue
        available -= booking.hours
        deliver(ledger, blueprint, scenario, booking, receivables, "Booked client work delivered")
    pipeline = list(previous.pipeline)
    if previous.realistic_economics:
        pipeline, won = sales_pipeline(
            previous, blueprint, scenario, random, ledger, prices, terms, spending, demand_bps
        )
        outstanding.extend(won)
        leads = 0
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
        booking = Booking(day, offer.hours_per_unit, revenue, offer.unit_cost_pkr, terms)
        deliver(ledger, blueprint, scenario, booking, receivables, "Design project delivered")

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
            day,
            position,
            prices,
            budget,
            terms,
            owner,
            contractor,
            tuple(receivables),
            tuple(outstanding),
            reputation,
            previous.client_events,
            previous.realistic_economics,
            tuple(pipeline),
        ),
        ledger.lines,
    )


def book_client(
    action: ClientWork,
    offer: ServiceOffer,
    price: int,
    terms: PaymentTerms,
    day: int,
    ledger: DayLedger,
) -> Booking | None:
    if action.response == "decline":
        ledger.record("Declined client work")
        return None
    due_day = action.proposed_deadline or day
    if due_day < day:
        raise RuleViolation("Select a deadline on or after this simulation day.")
    if action.response == "accept" and action.proposed_scope is not None:
        raise RuleViolation("Use negotiate to change the client scope.")
    if action.response == "negotiate" and action.proposed_scope not in {"standard", "reduced"}:
        raise RuleViolation("Select standard or reduced client scope.")
    hours = (
        (offer.hours_per_unit + 1) // 2
        if action.proposed_scope == "reduced"
        else offer.hours_per_unit
    )
    quote = price * hours if offer.pricing == "hourly" else price * hours // offer.hours_per_unit
    cost = offer.unit_cost_pkr * hours // offer.hours_per_unit
    ledger.record(
        "Negotiated client scope and deadline"
        if action.response == "negotiate"
        else "Accepted client work"
    )
    return Booking(due_day, hours, quote, cost, terms)


def deliver(
    ledger: DayLedger,
    blueprint: ServiceBlueprint,
    scenario: ServiceScenario,
    booking: Booking,
    receivables: list[Settlement],
    title: str,
) -> None:
    paid, delay = payment(booking.revenue_pkr, booking.terms, scenario.milestone_delay_days)
    if booking.revenue_pkr > paid:
        receivables.append(Settlement(ledger.day + delay, booking.revenue_pkr - paid))
    fee = booking.revenue_pkr * blueprint.platform_fee_bps // BPS
    ledger.record(title, cash=paid, revenue=booking.revenue_pkr, cogs=booking.cost_pkr)
    if fee or booking.cost_pkr:
        ledger.record("Project costs and platform fee", cash=-fee - booking.cost_pkr, opex=fee)


def payment(revenue: int, terms: PaymentTerms, milestone: int) -> tuple[int, int]:
    if terms == "advance":
        return revenue, 0
    if terms == "milestone":
        return revenue // 2, milestone
    return 0, 15 if terms == "net_15" else 30


def sales_pipeline(
    previous: ServiceSnapshot,
    blueprint: ServiceBlueprint,
    scenario: ServiceScenario,
    random: Random,
    ledger: DayLedger,
    prices: dict[str, int],
    terms: PaymentTerms,
    spending: int,
    demand_bps: int,
) -> tuple[list[Proposal], list[Booking]]:
    day = ledger.day
    offers = {offer.id: offer for offer in blueprint.services}
    proposals: list[Proposal] = []
    won: list[Booking] = []
    win = assumption(blueprint, "win_bps", scenario.win_bps, 0, BPS)
    quality = assumption(blueprint, "quality_bps", scenario.quality_bps, 0, BPS)
    default = assumption(blueprint, "client_default_bps", scenario.client_default_bps, 0, BPS)
    duration = assumption(blueprint, "project_duration_days", 0, 0, 30)
    for proposal in previous.pipeline:
        if proposal.due_day > day:
            proposals.append(proposal)
            continue
        offer = offers[proposal.service_id]
        price = prices[offer.id]
        price_effect = min(15_000, (offer.price_pkr + 1) * BPS // (price + 1))
        threshold = min(BPS, win * quality * price_effect // BPS**2)
        if random.randrange(BPS) >= threshold:
            ledger.record("Client proposal declined")
            continue
        amount = price if offer.pricing == "fixed" else price * offer.hours_per_unit
        amount = amount * scenario.price_realization_bps // BPS
        advance_bps = assumption(blueprint, "advance_share_bps", scenario.advance_share_bps, 0, BPS)
        if terms == "advance":
            advance_bps = BPS
        if terms in {"net_15", "net_30"}:
            advance_bps = 0
        paid = amount * advance_bps // BPS
        if paid:
            ledger.record("Client advance received", cash=paid)
        project_low = assumption(blueprint, "project_min_days", scenario.project_min_days, 1, 30)
        project_high = assumption(
            blueprint, "project_max_days", scenario.project_max_days, project_low, 30
        )
        elapsed = duration or random.randint(project_low, project_high)
        late = (
            scenario.late_payment_days if random.randrange(BPS) < scenario.late_payment_bps else 0
        )
        won.append(
            Booking(
                day + elapsed,
                offer.hours_per_unit,
                amount,
                inflated(offer.unit_cost_pkr, scenario.cost_inflation_bps),
                terms,
                remaining_hours=offer.hours_per_unit,
                advance_paid_pkr=paid,
                defaulted=random.randrange(BPS) < default,
                late_days=late,
            )
        )
        ledger.record("Client proposal won and project scheduled")
    weekly = assumption(
        blueprint, "leads_per_week", assumption(blueprint, "weekly_leads", scenario.weekly_leads)
    )
    paid_cost = assumption(blueprint, "cost_per_paid_lead_pkr", scenario.cost_per_paid_lead_pkr, 1)
    expected_bps = (weekly * BPS // 7 + spending * BPS // paid_cost) * demand_bps // BPS
    lead_count, fraction = divmod(expected_bps, BPS)
    lead_count += int(random.randrange(BPS) < fraction)
    proposal_bps = assumption(blueprint, "proposal_bps", scenario.proposal_bps, 0, BPS)
    cycle_low = assumption(blueprint, "sales_cycle_min_days", scenario.sales_cycle_min_days, 1, 30)
    cycle_high = assumption(
        blueprint, "sales_cycle_max_days", scenario.sales_cycle_max_days, cycle_low, 30
    )
    for _ in range(lead_count):
        ledger.record("Sales lead received")
        if random.randrange(BPS) < proposal_bps:
            offer = random.choice(blueprint.services)
            proposals.append(
                Proposal(
                    day + random.randint(cycle_low, cycle_high),
                    offer.id,
                )
            )
            ledger.record("Client proposal sent")
    return proposals, won


def deliver_project(
    ledger: DayLedger,
    blueprint: ServiceBlueprint,
    scenario: ServiceScenario,
    booking: Booking,
    receivables: list[Settlement],
) -> None:
    balance = booking.revenue_pkr - booking.advance_paid_pkr
    delay = 30 if booking.terms == "net_30" else scenario.balance_delay_days
    delay = assumption(blueprint, "balance_delay_days", delay, 0, 90)
    if balance:
        receivables.append(
            Settlement(
                ledger.day + delay + booking.late_days + scenario.extra_payment_delay_days,
                balance,
            )
        )
    fee_bps = assumption(blueprint, "platform_fee_bps", blueprint.platform_fee_bps, 0, 2000)
    fee = booking.revenue_pkr * fee_bps // BPS
    ledger.record("Client project delivered", revenue=booking.revenue_pkr, cogs=booking.cost_pkr)
    if fee or booking.cost_pkr:
        ledger.record("Project costs and platform fee", cash=-fee - booking.cost_pkr, opex=fee)
    if booking.defaulted and balance:
        receivables.pop()
        ledger.record("Client invoice written off", opex=balance)
