from pathlib import Path
from typing import Literal

from pydantic import Field, NonNegativeInt, PositiveInt, model_validator

from backend.schemas.models import (
    BasisPoints,
    Contract,
    Day,
    Pkr,
    ProductBlueprint,
    ServiceBlueprint,
    Text,
)


class ScriptedEvent(Contract):
    day: Day
    title: Text
    demand_bps: NonNegativeInt = 10_000
    courier_delay_days: NonNegativeInt = 0


class CardText(Contract):
    en: Text
    ur: Text


class CardEffect(Contract):
    demand_bps: int = 0
    expense_bps: NonNegativeInt = 0
    unit_cost_bps: NonNegativeInt = 0
    receivable_delay: NonNegativeInt = 0
    owner_hours_lost: NonNegativeInt = 0
    marketing_cost_bps: NonNegativeInt = 0
    cod_return_bps: NonNegativeInt = 0
    take_job: bool = False
    cancellation: bool = False


class EventOption(Contract):
    id: Text
    label: CardText
    effect: CardEffect


class CardType(Contract):
    id: Text
    adverse: bool
    character: Literal["supplier", "client", "customer", "landlord"]
    dialogue: CardText
    min_strength: PositiveInt = 1
    max_strength: PositiveInt = 3
    default_option_id: Text
    options: list[EventOption] = Field(min_length=2, max_length=3)

    @model_validator(mode="after")
    def check_options(self) -> "CardType":
        ids = {option.id for option in self.options}
        if len(ids) != len(self.options) or self.default_option_id not in ids:
            raise ValueError("An event needs unique options and a listed default.")
        if self.min_strength > self.max_strength:
            raise ValueError("Event strength limits are reversed.")
        return self


class ProductScenario(Contract):
    blueprint: ProductBlueprint
    capital_min_pkr: Pkr
    capital_max_pkr: Pkr
    organic_visits: NonNegativeInt
    cost_per_paid_visit_pkr: PositiveInt
    conversion_bps: BasisPoints
    demand_noise_bps: BasisPoints
    cod_share_bps: BasisPoints
    prepaid_return_bps: BasisPoints
    cod_return_bps: BasisPoints
    courier_delay_days: PositiveInt
    supplier_id: Text
    supplier_credit_days: PositiveInt
    rider_id: Text
    packaging_cost_pkr: Pkr = 45  # TUNE. Simulated assumption.
    quality_bps: BasisPoints = 10_000  # TUNE. Simulated assumption.
    extra_payment_delay_days: NonNegativeInt = 0
    cost_inflation_bps: NonNegativeInt = 0
    price_realization_bps: NonNegativeInt = 10_000
    events: list[ScriptedEvent]
    card_types: list[CardType] = Field(min_length=8)
    sources: dict[Text, Text] = Field(min_length=1)


PRODUCT = ProductScenario.model_validate_json(Path(__file__).with_name("product.json").read_bytes())


class ServiceScenario(Contract):
    blueprint: ServiceBlueprint
    capital_min_pkr: Pkr
    capital_max_pkr: Pkr
    organic_leads: NonNegativeInt
    cost_per_paid_lead_pkr: PositiveInt
    win_bps: BasisPoints
    contractor_cost_per_hour_pkr: Pkr
    milestone_delay_days: PositiveInt
    weekly_leads: NonNegativeInt = 3  # TUNE. Simulated assumption.
    proposal_bps: BasisPoints = 5000  # TUNE. Simulated assumption.
    sales_cycle_min_days: PositiveInt = 3  # TUNE. Simulated assumption.
    sales_cycle_max_days: PositiveInt = 10  # TUNE. Simulated assumption.
    project_min_days: PositiveInt = 5  # TUNE. Simulated assumption.
    project_max_days: PositiveInt = 10  # TUNE. Simulated assumption.
    advance_share_bps: BasisPoints = 3000  # TUNE. Simulated assumption.
    balance_delay_days: PositiveInt = 15  # TUNE. Simulated assumption.
    client_default_bps: BasisPoints = 800  # TUNE. Simulated assumption.
    late_payment_bps: BasisPoints = 2000  # TUNE. Simulated assumption.
    late_payment_days: NonNegativeInt = 10  # TUNE. Simulated assumption.
    quality_bps: BasisPoints = 10_000  # TUNE. Simulated assumption.
    extra_payment_delay_days: NonNegativeInt = 0
    cost_inflation_bps: NonNegativeInt = 0
    price_realization_bps: NonNegativeInt = 10_000
    events: list[ScriptedEvent]
    card_types: list[CardType] = Field(min_length=8)
    sources: dict[str, str]


SERVICE = ServiceScenario.model_validate_json(Path(__file__).with_name("service.json").read_bytes())
