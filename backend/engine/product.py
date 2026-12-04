from dataclasses import dataclass, replace
from random import Random
from uuid import UUID, uuid5

from backend.engine.economics import assumption, inflated, owner_draw
from backend.engine.errors import RuleViolation as RuleViolation
from backend.engine.opportunities import pause_ads, scenario_id
from backend.scenarios.config import ProductScenario
from backend.schemas.models import (
    Action,
    Delivery,
    EventResponse,
    Finance,
    LedgerLine,
    Marketing,
    PriceUpdate,
    ProductBlueprint,
    ProductPosition,
    ReturnResponse,
    StockPurchase,
)

BPS = 10_000


@dataclass(frozen=True)
class Settlement:
    due_day: int
    amount_pkr: int


@dataclass(frozen=True)
class ReturnCase:
    product_id: str
    price_pkr: int
    cod: bool


@dataclass(frozen=True)
class Snapshot:
    day: int
    position: ProductPosition
    prices: dict[str, int]
    marketing: dict[str, int]
    cod_share_bps: int
    receivables: tuple[Settlement, ...] = ()
    payables: tuple[Settlement, ...] = ()
    return_case: ReturnCase | None = None
    return_cases_enabled: bool = False
    realistic_economics: bool = False


def start(blueprint: ProductBlueprint, scenario: ProductScenario) -> Snapshot:
    capital = blueprint.starting_capital_pkr
    if not scenario.capital_min_pkr <= capital <= scenario.capital_max_pkr:
        raise RuleViolation("Starting capital is outside the product scenario limits.")
    products = {offer.id: offer for offer in blueprint.products}
    if len(products) != len(blueprint.products):
        raise RuleViolation("Product IDs must be unique.")
    if not blueprint.initial_stock.keys() <= products.keys():
        raise RuleViolation("Initial stock must use a listed product ID.")
    stock = {sku: blueprint.initial_stock.get(sku, 0) for sku in products}
    opening_cost = sum(products[sku].unit_cost_pkr * count for sku, count in stock.items())
    if opening_cost > capital:
        raise RuleViolation("Starting capital does not cover the opening stock.")
    position = ProductPosition(
        model="product",
        cash_pkr=capital - opening_cost,
        revenue_pkr=0,
        cogs_pkr=0,
        opex_pkr=0,
        net_profit_pkr=0,
        receivables_pkr=0,
        payables_pkr=0,
        debt_pkr=0,
        stock=stock,
    )
    return Snapshot(
        day=0,
        position=position,
        prices={sku: offer.price_pkr for sku, offer in products.items()},
        marketing={"paid_ads": blueprint.marketing_cost_pkr},
        cod_share_bps=assumption(blueprint, "cod_share_bps", scenario.cod_share_bps, 0, BPS),
        return_cases_enabled=True,
        realistic_economics=True,
    )


class DayLedger:
    def __init__(
        self, run_id: UUID, day: int, position: Finance, *, record_ids: bool = True
    ) -> None:
        self.run_id = run_id
        self.day = day
        self.cash = position.cash_pkr
        self.lines: list[LedgerLine] = []
        self.record_ids = record_ids

    def record(
        self, description: str, *, cash: int = 0, revenue: int = 0, cogs: int = 0, opex: int = 0
    ) -> None:
        self.cash += cash
        self.lines.append(
            LedgerLine(
                id=(
                    uuid5(self.run_id, f"{self.day}:{len(self.lines)}")
                    if self.record_ids
                    else UUID(int=(self.day << 32) + len(self.lines))
                ),
                day=self.day,
                description=description,
                cash_change_pkr=cash,
                revenue_change_pkr=revenue,
                cogs_change_pkr=cogs,
                opex_change_pkr=opex,
            )
        )


def settle(
    entries: tuple[Settlement, ...],
    ledger: DayLedger,
    *,
    incoming: bool,
    incoming_label: str = "Courier remittance received",
) -> list[Settlement]:
    outstanding: list[Settlement] = []
    for entry in entries:
        if entry.due_day > ledger.day:
            outstanding.append(entry)
        elif incoming:
            ledger.record(incoming_label, cash=entry.amount_pkr)
        else:
            ledger.record("Supplier credit payment", cash=-entry.amount_pkr)
    return outstanding


@dataclass
class Operations:
    stock: dict[str, int]
    prices: dict[str, int]
    costs: dict[str, int]
    marketing: dict[str, int]
    cod_share_bps: int
    payables: list[Settlement]

    def apply(self, action: Action, ledger: DayLedger, scenario: ProductScenario) -> None:
        if isinstance(action, StockPurchase):
            if action.product_id not in self.stock or action.supplier_id != scenario.supplier_id:
                raise RuleViolation("Select a listed product and supplier.")
            cost = self.costs[action.product_id] * action.quantity
            if action.payment == "cash":
                if cost > max(0, ledger.cash):
                    raise RuleViolation("Available cash does not cover the stock purchase.")
                ledger.record("Stock purchase", cash=-cost)
            else:
                self.payables.append(Settlement(ledger.day + scenario.supplier_credit_days, cost))
                ledger.record("Stock purchased on supplier credit")
            self.stock[action.product_id] += action.quantity
        elif isinstance(action, PriceUpdate):
            if action.offer_id not in self.prices:
                raise RuleViolation("Select a listed product.")
            self.prices[action.offer_id] = action.price_pkr * (BPS - action.discount_bps) // BPS
        elif isinstance(action, Marketing):
            if action.channel == "platform":
                raise RuleViolation("Platform fees belong to the service scenario.")
            self.marketing[action.channel] = action.spend_pkr
            if sum(self.marketing.values()) > max(0, ledger.cash):
                raise RuleViolation("Available cash does not cover the daily marketing budget.")
        elif isinstance(action, Delivery):
            if action.rider_id != scenario.rider_id:
                raise RuleViolation("Select a listed rider.")
            self.cod_share_bps = action.cod_bps
        else:
            raise RuleViolation("This action is not supported in the Phase 1 product demo.")


def advance(
    previous: Snapshot,
    blueprint: ProductBlueprint,
    scenario: ProductScenario,
    *,
    seed: int,
    run_id: UUID,
    actions: list[Action],
    demand_bps: int = BPS,
    record_ids: bool = True,
) -> tuple[Snapshot, list[LedgerLine]]:
    if previous.day >= 30:
        raise RuleViolation("This run already finished.")
    if not previous.realistic_economics:
        scenario = scenario.model_copy(update={"courier_delay_days": 3, "packaging_cost_pkr": 0})
    day = previous.day + 1
    ledger = DayLedger(run_id, day, previous.position, record_ids=record_ids)
    receivables = settle(previous.receivables, ledger, incoming=True)
    payables = settle(previous.payables, ledger, incoming=False)
    operations = Operations(
        stock=previous.position.stock.copy(),
        prices=previous.prices.copy(),
        costs={
            offer.id: inflated(offer.unit_cost_pkr, scenario.cost_inflation_bps)
            if previous.realistic_economics
            else offer.unit_cost_pkr
            for offer in blueprint.products
        },
        marketing=previous.marketing.copy(),
        cod_share_bps=previous.cod_share_bps,
        payables=payables,
    )
    returned = previous.return_case
    pause = False
    responded = False
    for action in actions:
        if isinstance(action, ReturnResponse):
            if returned is None or action.event_id != scenario_id(
                "product", "return", previous.day
            ):
                raise RuleViolation("Select the outstanding returned order.")
            resolve_return(action, returned, operations, blueprint, scenario, ledger, receivables)
            returned = None
        elif isinstance(action, EventResponse):
            if responded:
                raise RuleViolation("This market event already has a response.")
            pause = pause_ads(
                action, "product", day, any(event.day == day for event in scenario.events)
            )
            responded = True
            ledger.record(
                "Paused advertising for market event"
                if pause
                else "Kept advertising during market event"
            )
        else:
            operations.apply(action, ledger, scenario)
    marketing = 0 if pause else min(sum(operations.marketing.values()), max(0, ledger.cash))
    if marketing:
        ledger.record("Marketing spend", cash=-marketing, opex=marketing)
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
    return_case = sell(
        operations, blueprint, scenario, ledger, random, marketing, receivables, demand_bps
    )
    revenue = previous.position.revenue_pkr + sum(line.revenue_change_pkr for line in ledger.lines)
    cogs = previous.position.cogs_pkr + sum(line.cogs_change_pkr for line in ledger.lines)
    opex = previous.position.opex_pkr + sum(line.opex_change_pkr for line in ledger.lines)
    position = ProductPosition(
        model="product",
        cash_pkr=ledger.cash,
        revenue_pkr=revenue,
        cogs_pkr=cogs,
        opex_pkr=opex,
        net_profit_pkr=revenue - cogs - opex,
        receivables_pkr=sum(entry.amount_pkr for entry in receivables),
        payables_pkr=sum(entry.amount_pkr for entry in payables),
        debt_pkr=0,
        stock=operations.stock,
    )
    return replace(
        previous,
        day=day,
        position=position,
        prices=operations.prices,
        marketing=operations.marketing,
        cod_share_bps=operations.cod_share_bps,
        receivables=tuple(receivables),
        payables=tuple(payables),
        return_case=return_case if previous.return_cases_enabled else None,
    ), ledger.lines


def sell(
    operations: Operations,
    blueprint: ProductBlueprint,
    scenario: ProductScenario,
    ledger: DayLedger,
    random: Random,
    marketing: int,
    receivables: list[Settlement],
    demand_bps: int,
) -> ReturnCase | None:
    demand = demand_bps
    baseline_delay = assumption(blueprint, "courier_delay_days", scenario.courier_delay_days, 1, 30)
    delay = baseline_delay + scenario.extra_payment_delay_days
    for event in scenario.events:
        if event.day == ledger.day:
            demand = demand * event.demand_bps // BPS
            delay += event.courier_delay_days
            ledger.record(event.title)

    organic = (
        assumption(blueprint, "organic_visits", scenario.organic_visits)
        if scenario.organic_visits
        else 0
    )
    visit_cost = assumption(
        blueprint, "cost_per_paid_visit_pkr", scenario.cost_per_paid_visit_pkr, 1
    )
    traffic = organic + marketing // visit_cost
    noise = BPS + random.randint(-scenario.demand_noise_bps, scenario.demand_noise_bps)
    eligible = sorted(sku for sku, stock in operations.stock.items() if stock)
    if not eligible:
        return None
    base_prices = {offer.id: offer.price_pkr for offer in blueprint.products}
    total_price = sum(operations.prices[sku] for sku in eligible)
    base_price = sum(base_prices[sku] for sku in eligible)
    price_effect = min(15_000, BPS * (base_price + 1) // (total_price + 1))
    conversion = assumption(blueprint, "conversion_bps", scenario.conversion_bps, 0, BPS)
    quality = assumption(blueprint, "quality_bps", scenario.quality_bps, 0, BPS)
    attempted = traffic * conversion * demand * noise * price_effect * quality // BPS**5
    dispatches = min(attempted, sum(operations.stock.values()))
    prepaid_revenue = cod_revenue = cogs = returned = 0
    return_case = None
    available = operations.stock.copy()
    cod_return_bps = assumption(blueprint, "cod_return_bps", scenario.cod_return_bps, 0, BPS)
    prepaid_return_bps = assumption(
        blueprint, "prepaid_return_bps", scenario.prepaid_return_bps, 0, BPS
    )
    for _ in range(dispatches):
        sku = random.choice([item for item in eligible if available[item]])
        available[sku] -= 1
        cod = random.randrange(BPS) < operations.cod_share_bps
        return_chance = cod_return_bps if cod else prepaid_return_bps
        if random.randrange(BPS) < return_chance:
            returned += 1
            if return_case is None:
                return_case = ReturnCase(sku, operations.prices[sku], cod)
            continue
        operations.stock[sku] -= 1
        cogs += operations.costs[sku]
        if cod:
            cod_revenue += operations.prices[sku] * scenario.price_realization_bps // BPS
        else:
            prepaid_revenue += operations.prices[sku] * scenario.price_realization_bps // BPS

    if dispatches:
        delivery = dispatches * blueprint.delivery_cost_pkr
        ledger.record("Courier dispatch fees", cash=-delivery, opex=delivery)
        packaging = dispatches * inflated(
            assumption(blueprint, "packaging_cost_pkr", scenario.packaging_cost_pkr),
            scenario.cost_inflation_bps,
        )
        if packaging:
            ledger.record("Order packaging", cash=-packaging, opex=packaging)
    if dispatches > returned:
        ledger.record(
            "Orders fulfilled",
            cash=prepaid_revenue,
            revenue=prepaid_revenue + cod_revenue,
            cogs=cogs,
        )
    if cod_revenue:
        receivables.append(Settlement(ledger.day + delay, cod_revenue))
        ledger.record("Cash on delivery pending courier remittance")
    if returned:
        ledger.record("Returned orders put back in stock")
    return return_case


def resolve_return(
    action: ReturnResponse,
    returned: ReturnCase,
    operations: Operations,
    blueprint: ProductBlueprint,
    scenario: ProductScenario,
    ledger: DayLedger,
    receivables: list[Settlement],
) -> None:
    if action.response == "refund":
        ledger.record("Return closed and payment released")
        return
    sku = returned.product_id
    fee = blueprint.delivery_cost_pkr
    if operations.stock[sku] < 1:
        raise RuleViolation("Buy stock before sending this order again.")
    if fee > max(0, ledger.cash):
        raise RuleViolation("Available cash does not cover the new courier fee.")
    operations.stock[sku] -= 1
    title = "Replacement delivered" if action.response == "replace" else "Delivery retry completed"
    cash = 0 if returned.cod else returned.price_pkr
    ledger.record(
        title, cash=cash - fee, revenue=returned.price_pkr, cogs=operations.costs[sku], opex=fee
    )
    if returned.cod and returned.price_pkr:
        delay = assumption(blueprint, "courier_delay_days", scenario.courier_delay_days, 1, 30)
        receivables.append(Settlement(ledger.day + delay, returned.price_pkr))
