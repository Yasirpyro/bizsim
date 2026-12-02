from pathlib import Path

from pydantic import Field, NonNegativeInt, PositiveInt

from backend.schemas.models import BasisPoints, Contract, Day, Pkr, ProductBlueprint, Text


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
    events: list[ScriptedEvent]
    sources: dict[Text, Text] = Field(min_length=1)


PRODUCT = ProductScenario.model_validate_json(Path(__file__).with_name("product.json").read_bytes())
