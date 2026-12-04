from pathlib import Path

from pydantic import Field, NonNegativeInt, PositiveInt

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
    sources: dict[str, str]


SERVICE = ServiceScenario.model_validate_json(Path(__file__).with_name("service.json").read_bytes())
