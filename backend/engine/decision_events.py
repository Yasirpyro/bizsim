"""Scenario-bounded events and their deterministic effects on the engine."""

import re
from dataclasses import dataclass, replace
from random import Random
from uuid import UUID, uuid5

from pydantic import Field

from backend.engine import product, service
from backend.engine.economics import assumption, inflated
from backend.engine.errors import RuleViolation
from backend.scenarios.config import (
    PRODUCT,
    SERVICE,
    CardType,
    EventOption,
    ProductScenario,
    ServiceScenario,
)
from backend.schemas.models import (
    Action,
    AllocateCapacity,
    AssumptionItem,
    CardOption,
    Contract,
    Day,
    DecisionCard,
    DecisionPreview,
    DecisionRecord,
    LedgerLine,
    Locale,
    ProductBlueprint,
    ServiceBlueprint,
    Text,
)

BPS = 10_000
DECK_VERSION = "cards-v1"
DECK_DAYS = (3, 6, 10, 13, 17, 20, 22, 24)
CARD_TYPES = {
    "product": {card.id: card for card in PRODUCT.card_types},
    "service": {card.id: card for card in SERVICE.card_types},
}
FOLLOW_UPS = {
    ("client_late_payment", "wait"): "client_cancels_milestone",
    ("scope_creep", "absorb"): "urgent_rush_job",
    ("supplier_delay", "wait"): "stock_price_hike",
    ("cod_return_wave", "continue"): "rider_strike",
}
MONEY = re.compile(
    r"\d|[$€£₹]|(?:\b(?:pkr|rupees?|dollars?|thousand|lakh|crore)\b)|(?:روپ|ہزار|لاکھ|کروڑ)",
    re.IGNORECASE,
)
URDU = re.compile(r"[\u0600-\u06ff]")


class DeckEvent(Contract):
    day: Day
    kind: Text
    strength: int = Field(strict=True, ge=1)
    dialogue: str = Field(min_length=1, max_length=240)


class DeckProposal(Contract):
    events: list[DeckEvent] = Field(min_length=len(DECK_DAYS), max_length=len(DECK_DAYS))


def scripted_deck(model: str, seed: int, locale: Locale) -> list[DeckEvent]:
    random = Random(seed)
    types = list(CARD_TYPES[model].values())
    random.shuffle(types)
    return [
        DeckEvent(
            day=day,
            kind=card.id,
            strength=random.randint(card.min_strength, card.max_strength),
            dialogue=getattr(card.dialogue, locale),
        )
        for day, card in zip(DECK_DAYS, types, strict=True)
    ]


def validate_deck(proposal: DeckProposal, model: str, locale: Locale) -> None:
    types = CARD_TYPES[model]
    if tuple(event.day for event in proposal.events) != DECK_DAYS:
        raise ValueError("Use the eight scheduled days in order with no duplicates.")
    uses: dict[str, int] = {}
    adverse = 0
    for event in proposal.events:
        info = types.get(event.kind)
        if info is None or not info.min_strength <= event.strength <= info.max_strength:
            raise ValueError("Use a listed event type and a strength within its stated bounds.")
        uses[event.kind] = uses.get(event.kind, 0) + 1
        if uses[event.kind] > 2:
            raise ValueError("Use an event type no more than twice.")
        adverse += info.adverse
        if MONEY.search(event.dialogue) or not event.dialogue.strip():
            raise ValueError("Character dialogue must omit money and digits.")
        if bool(URDU.search(event.dialogue)) != (locale == "ur"):
            raise ValueError("Use the user's language for character dialogue.")
    if adverse * 10 < len(proposal.events) * 3:
        raise ValueError("Include at least three adverse events.")


def card_id(run_id: UUID, event: DeckEvent) -> UUID:
    return uuid5(run_id, f"card:{event.day}:{event.kind}")


def event_id(run_id: UUID, event: DeckEvent) -> UUID:
    return uuid5(run_id, f"event:{event.day}:{event.kind}")


def adaptive_event(
    model: str,
    event: DeckEvent,
    cards: list[DecisionCard],
    decisions: list[DecisionRecord],
    deck: list[DeckEvent],
) -> DeckEvent:
    kind_by_day = {item.day: item.kind for item in deck}
    chosen = {record.card_id: record.option_id for record in decisions}
    escalation = sum(
        FOLLOW_UPS.get((kind_by_day[card.day], chosen.get(card.id, ""))) == event.kind
        for card in cards
        if card.day < event.day
    )
    maximum = CARD_TYPES[model][event.kind].max_strength
    return event.model_copy(update={"strength": min(maximum, event.strength + escalation)})


@dataclass(frozen=True)
class SelectedEvent:
    draft: DeckEvent
    spec: CardType
    option_id: str

    @property
    def option_label(self) -> str:
        return self.option.label.en

    @property
    def option(self) -> EventOption:
        return next(option for option in self.spec.options if option.id == self.option_id)

    def demand(self, baseline: int) -> int:
        change = self.option.effect.demand_bps * self.draft.strength
        return baseline * max(0, BPS + change) // BPS


def decision_card(
    model: str, identifier: UUID, event: DeckEvent, locale: Locale, previews: dict[str, int]
) -> DecisionCard:
    spec = CARD_TYPES[model][event.kind]
    return DecisionCard(
        id=card_id(identifier, event),
        day=event.day,
        event_id=event_id(identifier, event),
        character=spec.character,
        dialogue=event.dialogue,
        options=[
            CardOption(
                id=option.id,
                label=getattr(option.label, locale),
                preview=DecisionPreview(cash_impact_pkr=previews[option.id]),
            )
            for option in spec.options
        ],
        default_option_id=spec.default_option_id,
        deadline_day=event.day,
    )


def _delay_balance(
    receivables: tuple[product.Settlement, ...], day: int, delay: int
) -> tuple[product.Settlement, ...]:
    if delay == 0 or not receivables:
        return receivables
    index = min(range(len(receivables)), key=lambda index: receivables[index].due_day)
    changed = list(receivables)
    changed[index] = replace(changed[index], due_day=max(day, changed[index].due_day) + delay)
    return tuple(changed)


def _expense(position: ProductBlueprint | ServiceBlueprint, event: SelectedEvent) -> int:
    if isinstance(position, ProductBlueprint):
        price = position.products[0].price_pkr
    else:
        offer = position.services[0]
        price = (
            offer.price_pkr * offer.hours_per_unit if offer.pricing == "hourly" else offer.price_pkr
        )
    return price * event.option.effect.expense_bps * event.draft.strength // BPS


def _entry(
    lines: list[LedgerLine], identifier: UUID, event: SelectedEvent, *, expense: int, refund: int
) -> LedgerLine:
    return LedgerLine(
        id=uuid5(identifier, f"{event.draft.day}:{len(lines)}"),
        day=event.draft.day,
        description=f"Decision: {event.option_label}",
        cash_change_pkr=-expense - refund,
        revenue_change_pkr=0,
        cogs_change_pkr=0,
        opex_change_pkr=expense,
    )


def _product_card_blueprint(blueprint: ProductBlueprint, event: SelectedEvent) -> ProductBlueprint:
    effect = event.option.effect
    strength = event.draft.strength
    if effect.unit_cost_bps:
        return blueprint.model_copy(
            update={
                "products": [
                    offer.model_copy(
                        update={
                            "unit_cost_pkr": inflated(
                                offer.unit_cost_pkr, effect.unit_cost_bps * strength
                            )
                        }
                    )
                    for offer in blueprint.products
                ]
            }
        )
    if effect.marketing_cost_bps:
        key = "cost_per_paid_visit_pkr"
        baseline = assumption(blueprint, key, PRODUCT.cost_per_paid_visit_pkr, 1)
        value = inflated(baseline, effect.marketing_cost_bps * strength)
    elif effect.cod_return_bps:
        key = "cod_return_bps"
        baseline = assumption(blueprint, key, PRODUCT.cod_return_bps, 0, BPS)
        value = min(BPS, baseline + effect.cod_return_bps * strength)
    else:
        return blueprint
    return blueprint.model_copy(
        update={
            "assumption_items": [
                *[item for item in blueprint.assumption_items if item.key != key],
                AssumptionItem(
                    key=key,
                    low=value,
                    high=value,
                    value=value,
                    source="assumption",
                    rationale="Temporary decision-card effect.",
                    confirmed=True,
                ),
            ]
        }
    )


def advance_product(
    previous: product.Snapshot,
    blueprint: ProductBlueprint,
    event: SelectedEvent,
    *,
    identifier: UUID,
    seed: int,
    actions: list[Action],
    demand: int,
    scenario: ProductScenario = PRODUCT,
    record_ids: bool = True,
) -> tuple[product.Snapshot, list[LedgerLine]]:
    delay = event.option.effect.receivable_delay * event.draft.strength
    scenario = scenario.model_copy(
        update={"extra_payment_delay_days": scenario.extra_payment_delay_days + delay}
    )
    opening = replace(
        previous, receivables=_delay_balance(previous.receivables, event.draft.day, delay)
    )
    snapshot, lines = product.advance(
        opening,
        _product_card_blueprint(blueprint, event),
        scenario,
        seed=seed,
        run_id=identifier,
        actions=actions,
        demand_bps=event.demand(demand),
        record_ids=record_ids,
    )
    expense = _expense(blueprint, event)
    lines.append(_entry(lines, identifier, event, expense=expense, refund=0))
    position = snapshot.position.model_copy(
        update={
            "cash_pkr": snapshot.position.cash_pkr - expense,
            "opex_pkr": snapshot.position.opex_pkr + expense,
            "net_profit_pkr": snapshot.position.net_profit_pkr - expense,
        }
    )
    return replace(snapshot, position=position), lines


def advance_service(
    previous: service.ServiceSnapshot,
    blueprint: ServiceBlueprint,
    event: SelectedEvent,
    *,
    identifier: UUID,
    seed: int,
    actions: list[Action],
    demand: int,
    scenario: ServiceScenario = SERVICE,
    record_ids: bool = True,
) -> tuple[service.ServiceSnapshot, list[LedgerLine]]:
    effect = event.option.effect
    strength = event.draft.strength
    delay = effect.receivable_delay * strength
    scenario = scenario.model_copy(
        update={"extra_payment_delay_days": scenario.extra_payment_delay_days + delay}
    )
    bookings = list(previous.bookings)
    refund = 0
    if effect.cancellation and bookings:
        refund = bookings.pop(0).advance_paid_pkr
    if effect.take_job:
        offer = blueprint.services[0]
        hours = max(1, (offer.hours_per_unit + 1) // 2)
        price = previous.prices[offer.id]
        bookings.append(
            service.Booking(
                due_day=event.draft.day + 1,
                hours=hours,
                revenue_pkr=price * hours
                if offer.pricing == "hourly"
                else price * hours // offer.hours_per_unit,
                cost_pkr=offer.unit_cost_pkr * hours // offer.hours_per_unit,
                terms=previous.terms,
                remaining_hours=hours,
            )
        )
    lost_hours = effect.owner_hours_lost * strength
    opening = replace(
        previous,
        bookings=tuple(bookings),
        owner_hours=max(0, previous.owner_hours - lost_hours),
        receivables=_delay_balance(previous.receivables, event.draft.day, delay),
    )
    capacity_action = next(
        (action for action in reversed(actions) if isinstance(action, AllocateCapacity)), None
    )
    if capacity_action and lost_hours:
        actions = [
            action.model_copy(update={"owner_hours": max(0, action.owner_hours - lost_hours)})
            if isinstance(action, AllocateCapacity)
            else action
            for action in actions
        ]
    snapshot, lines = service.advance(
        opening,
        blueprint,
        scenario,
        seed=seed,
        run_id=identifier,
        actions=actions,
        demand_bps=event.demand(demand),
        record_ids=record_ids,
    )
    expense = _expense(blueprint, event)
    lines.append(_entry(lines, identifier, event, expense=expense, refund=refund))
    position = snapshot.position.model_copy(
        update={
            "cash_pkr": snapshot.position.cash_pkr - expense - refund,
            "opex_pkr": snapshot.position.opex_pkr + expense,
            "net_profit_pkr": snapshot.position.net_profit_pkr - expense,
        }
    )
    owner_hours = capacity_action.owner_hours if capacity_action else previous.owner_hours
    return replace(snapshot, position=position, owner_hours=owner_hours), lines


def selected_event(model: str, draft: DeckEvent, option_id: str) -> SelectedEvent:
    spec = CARD_TYPES[model][draft.kind]
    if not any(option.id == option_id for option in spec.options):
        raise RuleViolation("Select a listed card option.")
    return SelectedEvent(draft, spec, option_id)
