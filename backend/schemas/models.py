from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, StringConstraints

Day = Annotated[int, Field(strict=True, ge=1, le=30)]
SnapshotDay = Annotated[int, Field(strict=True, ge=0, le=30)]
Pkr = Annotated[int, Field(strict=True, ge=0)]
BasisPoints = Annotated[int, Field(strict=True, ge=0, le=10_000)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Locale = Literal["en", "ur"]
PaymentTerms = Literal["advance", "milestone", "net_15", "net_30"]
Agent = Literal["world", "coach"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IdeaRequest(Contract):
    idea: Annotated[Text, Field(max_length=4000)]
    locale: Locale = "en"


class ClarifyRequest(IdeaRequest):
    answers: dict[Text, Text]


class Assumption(Contract):
    field: Text
    source_type: Literal["assumption", "interview", "research"]
    source: Text
    label: Literal["Simulated assumption"] = "Simulated assumption"


class Offer(Contract):
    id: Text
    name: Text
    price_pkr: Pkr
    unit_cost_pkr: Pkr


class BlueprintFields(Contract):
    name: Text
    description: Text
    location: Text
    target_customers: Text
    starting_capital_pkr: Pkr
    operating_costs_pkr: dict[str, Pkr]
    marketing_cost_pkr: Pkr
    assumptions: list[Assumption]
    constraints: list[Text]


class ProductBlueprint(BlueprintFields):
    model: Literal["product"]
    products: Annotated[list[Offer], Field(min_length=1)]
    initial_stock: dict[str, NonNegativeInt]
    delivery_cost_pkr: Pkr


class ServiceOffer(Offer):
    pricing: Literal["hourly", "fixed"]
    hours_per_unit: Annotated[int, Field(strict=True, gt=0)]


class ServiceBlueprint(BlueprintFields):
    model: Literal["service"]
    services: Annotated[list[ServiceOffer], Field(min_length=1)]
    daily_capacity_hours: NonNegativeInt
    platform_fee_bps: BasisPoints


Blueprint = Annotated[ProductBlueprint | ServiceBlueprint, Field(discriminator="model")]


class BlueprintSaved(Contract):
    id: UUID
    blueprint: Blueprint


class IdeaReady(Contract):
    status: Literal["ready"]
    blueprint: Blueprint


class IdeaClarification(Contract):
    status: Literal["clarify"]
    model: Literal["product", "service"]
    questions: dict[Text, Text]


class IdeaUnsupported(Contract):
    status: Literal["unsupported"]
    reason: Text


IdeaResult = Annotated[
    IdeaReady | IdeaClarification | IdeaUnsupported, Field(discriminator="status")
]


class RunRequest(Contract):
    blueprint_id: UUID
    locale: Locale = "en"
    seed: Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)] | None = None


class StockPurchase(Contract):
    kind: Literal["buy_stock"]
    product_id: Text
    supplier_id: Text
    quantity: Annotated[int, Field(strict=True, gt=0)]
    payment: Literal["cash", "credit"]


class PriceUpdate(Contract):
    kind: Literal["set_price"]
    offer_id: Text
    price_pkr: Pkr
    discount_bps: BasisPoints = 0


class Marketing(Contract):
    kind: Literal["set_marketing"]
    channel: Literal["organic", "paid_ads", "influencer", "platform"]
    spend_pkr: Pkr


class Delivery(Contract):
    kind: Literal["set_delivery"]
    cod_bps: BasisPoints
    rider_id: Text


class ReturnResponse(Contract):
    kind: Literal["handle_return"]
    event_id: UUID
    response: Literal["refund", "replace", "retry_delivery"]


class TermsUpdate(Contract):
    kind: Literal["set_payment_terms"]
    terms: PaymentTerms


class AllocateCapacity(Contract):
    kind: Literal["allocate_capacity"]
    owner_hours: NonNegativeInt
    contractor_hours: NonNegativeInt


class ClientWork(Contract):
    kind: Literal["client_work"]
    opportunity_id: UUID
    response: Literal["accept", "negotiate", "decline"]
    proposed_scope: Text | None = None
    proposed_deadline: Day | None = None


class EventResponse(Contract):
    kind: Literal["respond_to_event"]
    event_id: UUID
    option_id: Text


Action = Annotated[
    StockPurchase
    | PriceUpdate
    | Marketing
    | Delivery
    | ReturnResponse
    | TermsUpdate
    | AllocateCapacity
    | ClientWork
    | EventResponse,
    Field(discriminator="kind"),
]


class DecisionRequest(Contract):
    day: Day
    action: Action


class DecisionSaved(DecisionRequest):
    id: UUID


class AdvanceRequest(Contract):
    expected_day: SnapshotDay


class Finance(Contract):
    cash_pkr: int
    revenue_pkr: Pkr
    cogs_pkr: Pkr
    opex_pkr: Pkr
    net_profit_pkr: int
    receivables_pkr: Pkr
    payables_pkr: Pkr
    debt_pkr: Pkr


class ProductPosition(Finance):
    model: Literal["product"]
    stock: dict[str, NonNegativeInt]


class ServicePosition(Finance):
    model: Literal["service"]
    capacity_hours: NonNegativeInt


Position = Annotated[ProductPosition | ServicePosition, Field(discriminator="model")]


class LedgerLine(Contract):
    id: UUID
    day: Day
    description: Text
    cash_change_pkr: int
    revenue_change_pkr: int
    cogs_change_pkr: int
    opex_change_pkr: int


class RunState(Contract):
    id: UUID
    blueprint_id: UUID
    seed: Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]
    day: SnapshotDay
    position: Position
    viability_score: Annotated[int, Field(ge=0, le=100)] | None = None


class AdvanceResult(Contract):
    run: RunState
    ledger: list[LedgerLine]
    decisions: list[DecisionSaved]


class RunSession(Contract):
    blueprint: Blueprint
    days: list[AdvanceResult]
    pending_decisions: list[DecisionSaved]


class DecisionOption(Contract):
    label: Text
    action: Action


class DecisionOffer(Contract):
    id: UUID
    title: Text
    options: list[DecisionOption]


class RunChoices(Contract):
    day: Day
    supplier_id: Text | None = None
    rider_id: Text | None = None
    offers: list[DecisionOffer]


class ReplayRequest(Contract):
    decision_id: UUID
    alternative: Action | None = None


class ReplayResult(Contract):
    original_run_id: UUID
    branch: RunState
    branch_day: Day


class SimulatedEvent(Contract):
    id: UUID
    day: Day
    kind: Text
    summary: Text
    origin: Literal["recorded", "generated"]


class CompareResult(Contract):
    original: RunState
    alternative: RunState
    original_events: list[SimulatedEvent]
    alternative_events: list[SimulatedEvent]


class DayCitation(Contract):
    kind: Literal["day"]
    day: Day


class LedgerCitation(Contract):
    kind: Literal["ledger"]
    entry_id: UUID


Citation = Annotated[DayCitation | LedgerCitation, Field(discriminator="kind")]


class CitedClaim(Contract):
    text: Text
    citations: Annotated[list[Citation], Field(min_length=1)]


class StressResult(Contract):
    runs: Literal[200]
    profit_chance_bps: BasisPoints
    median_cash_pkr: int
    worst_cash_pkr: int
    median_runway_days: SnapshotDay
    median_break_even_day: Day | None
    label: Literal["Simulated, not a prediction."] = "Simulated, not a prediction."


class Report(Contract):
    run: RunState
    initial_capital_pkr: Pkr
    margin_bps: int | None
    score_formula: Text
    assessment: list[CitedClaim]
    risks: list[CitedClaim]
    best_decisions: list[CitedClaim]
    worst_decisions: list[CitedClaim]
    alternatives: list[CitedClaim]
    lessons: list[CitedClaim]
    stress: StressResult


class ApiError(Contract):
    code: Text
    message: Text
