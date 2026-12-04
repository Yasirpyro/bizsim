"""Bound, apply, and verify the assumptions of the current custom idea flow."""

from dataclasses import dataclass

from backend.engine.errors import RuleViolation
from backend.scenarios.config import PRODUCT, SERVICE
from backend.scenarios.idea_profiles import PROFILES, IdeaProfile
from backend.schemas.models import AssumptionItem, Blueprint, ProductBlueprint

PROFILE_FIELD = "business_profile"
OPERATING_COSTS = ("tools_software", "internet_power", "studio")
DAILY_COSTS = (*OPERATING_COSTS, "marketing_cost_pkr")
PROFILE_RANGES = {
    "price_pkr",
    "leads_per_week",
    "organic_visits",
    "hours_per_unit",
    "unit_cost_pkr",
}


@dataclass(frozen=True)
class AssumptionBound:
    low: int
    high: int
    rationale: str


COMMON_FIELDS = {
    "price_pkr": AssumptionBound(1, 1_000_000, "Starting price per offer."),
    "unit_cost_pkr": AssumptionBound(0, 1_000_000, "Direct cost per completed sale."),
    "owner_draw_pkr": AssumptionBound(0, 200_000, "Amount the owner takes out each month."),
    "marketing_cost_pkr": AssumptionBound(0, 50_000, "Daily budget to acquire customers."),
    "tools_software": AssumptionBound(0, 10_000, "Daily spend on software and equipment."),
    "internet_power": AssumptionBound(0, 10_000, "Daily internet and power costs."),
    "studio": AssumptionBound(0, 10_000, "Daily space and facility costs."),
}

PRODUCT_FIELDS = {
    "starting_capital_pkr": AssumptionBound(
        PRODUCT.capital_min_pkr, PRODUCT.capital_max_pkr, "Cash available before buying stock."
    ),
    "organic_visits": AssumptionBound(0, 10_000, "Daily visitors before paid advertising."),
    "initial_stock": AssumptionBound(0, 10_000, "Units available at the start of the run."),
    "delivery_cost_pkr": AssumptionBound(0, 10_000, "Charge for shipping each order."),
    "cod_share_bps": AssumptionBound(0, 10_000, "Share of customers that pay on delivery."),
    "courier_delay_days": AssumptionBound(1, 30, "Days until the courier pays out cash collected."),
    "cost_per_paid_visit_pkr": AssumptionBound(1, 1000, "Average cost to bring one paid visitor."),
    "conversion_bps": AssumptionBound(0, 10_000, "Share of visitors likely to place an order."),
    "packaging_cost_pkr": AssumptionBound(0, 1000, "Packing materials per order."),
    "cod_return_bps": AssumptionBound(
        0, 10_000, "Expected return rate for cash-on-delivery orders."
    ),
    "prepaid_return_bps": AssumptionBound(0, 10_000, "Expected return rate for prepaid orders."),
}

SERVICE_FIELDS = {
    "starting_capital_pkr": AssumptionBound(
        SERVICE.capital_min_pkr, SERVICE.capital_max_pkr, "Cash available before the first project."
    ),
    "leads_per_week": AssumptionBound(0, 50, "Weekly enquiries before paid advertising."),
    "hours_per_unit": AssumptionBound(1, 480, "Work hours needed to complete one project."),
    "daily_capacity_hours": AssumptionBound(1, 24, "Owner work hours available per day."),
    "advance_share_bps": AssumptionBound(0, 10_000, "Share of the fee paid before work begins."),
    "balance_delay_days": AssumptionBound(0, 60, "Days clients have to pay the remaining balance."),
    "platform_fee_bps": AssumptionBound(0, 2000, "Share of revenue paid to the sales platform."),
    "cost_per_paid_lead_pkr": AssumptionBound(
        100, 20_000, "Average cost to bring one paid enquiry."
    ),
    "proposal_bps": AssumptionBound(0, 10_000, "Share of enquiries that receive a proposal."),
    "win_bps": AssumptionBound(0, 10_000, "Share of proposals that become projects."),
    "client_default_bps": AssumptionBound(0, 2500, "Share of clients expected to leave a balance."),
    "sales_cycle_min_days": AssumptionBound(
        1, 30, "Shortest time from first contact to a decision."
    ),
    "sales_cycle_max_days": AssumptionBound(
        1, 30, "Longest time from first contact to a decision."
    ),
    "project_min_days": AssumptionBound(1, 30, "Shortest time from booking to delivery."),
    "project_max_days": AssumptionBound(1, 30, "Longest time from booking to delivery."),
    "contractor_cost_per_hour_pkr": AssumptionBound(0, 10_000, "Hourly charge for contract work."),
}


def idea_profile(blueprint: Blueprint) -> IdeaProfile | None:
    marker = next((item for item in blueprint.assumptions if item.field == PROFILE_FIELD), None)
    if marker is None:
        return None
    profile = PROFILES.get(marker.source)
    if not profile or profile.model != blueprint.model:
        raise RuleViolation("The idea profile does not match the business model.")
    return profile


def profile_items(profile: IdeaProfile) -> list[AssumptionItem]:
    scenario = PRODUCT if profile.model == "product" else SERVICE
    base = scenario.blueprint
    fields = PRODUCT_FIELDS if profile.model == "product" else SERVICE_FIELDS
    values = {item.key: int(item.value) for item in base.assumption_items}
    values.update(
        {
            "starting_capital_pkr": base.starting_capital_pkr,
            **base.operating_costs_pkr,
        }
    )
    if isinstance(base, ProductBlueprint):
        offer = base.products[0]
        values.update(
            unit_cost_pkr=offer.unit_cost_pkr,
            initial_stock=base.initial_stock[offer.id],
            delivery_cost_pkr=base.delivery_cost_pkr,
            cod_share_bps=PRODUCT.cod_share_bps,
            courier_delay_days=PRODUCT.courier_delay_days,
        )
    else:
        offer = base.services[0]
        values.update(
            unit_cost_pkr=offer.unit_cost_pkr,
            hours_per_unit=base.services[0].hours_per_unit,
            daily_capacity_hours=base.daily_capacity_hours,
        )
    values.update(profile.values)
    items = []
    for key, bound in {**COMMON_FIELDS, **fields}.items():
        value = max(bound.low, min(bound.high, values[key]))
        low, high = bound.low, bound.high
        if key in PROFILE_RANGES:
            low = max(low, value // 2)
            high = min(high, max(value + 1, value * 2))
        items.append(
            AssumptionItem(
                key=key,
                value=value,
                low=low,
                high=high,
                source="assumption",
                rationale=bound.rationale,
            )
        )
    return items


def normalize_idea_blueprint(blueprint: Blueprint) -> Blueprint:
    profile = idea_profile(blueprint)
    if profile is None:
        return blueprint

    submitted = {item.key: item for item in blueprint.assumption_items}
    if len(submitted) != len(blueprint.assumption_items):
        raise RuleViolation("An assumption can only be entered once.")
    items = []
    values = {}
    for estimate in profile_items(profile):
        item = submitted.get(estimate.key, estimate)
        value = max(int(estimate.low), min(int(estimate.high), round(item.value)))
        items.append(
            estimate.model_copy(
                update={
                    "value": value,
                    "source": item.source,
                    "confirmed": item.confirmed and value == item.value,
                }
            )
        )
        values[estimate.key] = value

    offer_fields = {"price_pkr": values["price_pkr"], "unit_cost_pkr": values["unit_cost_pkr"]}
    updates = {
        "assumption_items": items,
        "starting_capital_pkr": values["starting_capital_pkr"],
        "owner_draw_pkr": values["owner_draw_pkr"],
        "marketing_cost_pkr": values["marketing_cost_pkr"],
        "operating_costs_pkr": {key: values[key] for key in OPERATING_COSTS},
    }
    if isinstance(blueprint, ProductBlueprint):
        offer = blueprint.products[0]
        return blueprint.model_copy(
            update={
                **updates,
                "products": [offer.model_copy(update=offer_fields), *blueprint.products[1:]],
                "initial_stock": {**blueprint.initial_stock, offer.id: values["initial_stock"]},
                "delivery_cost_pkr": values["delivery_cost_pkr"],
            }
        )
    service = blueprint.services[0].model_copy(
        update={**offer_fields, "hours_per_unit": values["hours_per_unit"]}
    )
    return blueprint.model_copy(
        update={
            **updates,
            "services": [service, *blueprint.services[1:]],
            "daily_capacity_hours": values["daily_capacity_hours"],
            "platform_fee_bps": values["platform_fee_bps"],
        }
    )


def validate_run_assumptions(blueprint: Blueprint) -> None:
    if idea_profile(blueprint) is None:
        return
    items = {item.key: item for item in blueprint.assumption_items}
    costs = [(items[key].value * 30, key) for key in DAILY_COSTS if key in items]
    if owner_draw := items.get("owner_draw_pkr"):
        costs.append((owner_draw.value, owner_draw.key))
    cost_keys = sorted(costs, key=lambda cost: (-cost[0], cost[1]))[:3]
    volume = "organic_visits" if blueprint.model == "product" else "leads_per_week"
    required = {"price_pkr", volume, *(key for _, key in cost_keys)}
    if len(cost_keys) < 3 or any(key not in items or not items[key].confirmed for key in required):
        raise RuleViolation("Confirm your price, expected volume, and three highest costs first.")
