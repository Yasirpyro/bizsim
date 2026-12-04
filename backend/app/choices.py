from typing import Literal

from backend.app.product_runs import SimulationRun
from backend.engine import product, service
from backend.engine.errors import RuleViolation
from backend.engine.opportunities import SERVICE_ISSUES, scenario_id
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    ClientWork,
    DecisionOffer,
    DecisionOption,
    EventResponse,
    ReturnResponse,
    RunChoices,
    ServiceBlueprint,
)


def choices(run: SimulationRun) -> RunChoices:
    day = run.current.day + 1
    if day > 30:
        raise RuleViolation("This run already finished.")
    model = run.blueprint.model
    offers: list[DecisionOffer] = []
    selected = [decision.action for decision in run.decisions if decision.day == day]
    upcoming = next(
        (
            event
            for event in (PRODUCT if model == "product" else SERVICE).events
            if event.day == day
        ),
        None,
    )
    selected_events = {action.event_id for action in selected if isinstance(action, EventResponse)}
    identifier = scenario_id(model, "market", day)
    if upcoming and identifier not in selected_events:
        offers.append(
            DecisionOffer(
                id=identifier,
                title=upcoming.title,
                options=[
                    DecisionOption(
                        label="Keep advertising",
                        action=EventResponse(
                            kind="respond_to_event", event_id=identifier, option_id="continue"
                        ),
                    ),
                    DecisionOption(
                        label="Pause advertising today",
                        action=EventResponse(
                            kind="respond_to_event", event_id=identifier, option_id="pause_ads"
                        ),
                    ),
                ],
            )
        )

    if (
        isinstance(run.current, product.Snapshot)
        and run.current.return_case is not None
        and not any(isinstance(action, ReturnResponse) for action in selected)
    ):
        identifier = scenario_id(model, "return", day - 1)
        responses: tuple[tuple[str, Literal["refund", "replace", "retry_delivery"]], ...] = (
            ("Close return", "refund"),
            ("Send replacement", "replace"),
            ("Retry delivery", "retry_delivery"),
        )
        offers.append(
            DecisionOffer(
                id=identifier,
                title="Returned order",
                options=[
                    DecisionOption(
                        label=label,
                        action=ReturnResponse(
                            kind="handle_return", event_id=identifier, response=response
                        ),
                    )
                    for label, response in responses
                ],
            )
        )

    if isinstance(run.current, service.ServiceSnapshot):
        issue = service.outstanding_issue(run.current)
        if issue:
            issue_id = scenario_id(model, issue, day)
            if issue_id not in selected_events:
                title, options = SERVICE_ISSUES[issue]
                offers.append(
                    DecisionOffer(
                        id=issue_id,
                        title=title,
                        options=[
                            DecisionOption(
                                label=label,
                                action=EventResponse(
                                    kind="respond_to_event",
                                    event_id=issue_id,
                                    option_id=option,
                                ),
                            )
                            for option, label in options.items()
                        ],
                    )
                )

    if isinstance(run.blueprint, ServiceBlueprint) and not any(
        isinstance(action, ClientWork) for action in selected
    ):
        offer = service.client_offer(run.blueprint, day)
        if offer:
            identifier = scenario_id(model, "client", day)
            offers.append(
                DecisionOffer(
                    id=identifier,
                    title=f"Client enquiry: {offer.name}",
                    options=[
                        DecisionOption(
                            label="Accept work",
                            action=ClientWork(
                                kind="client_work", opportunity_id=identifier, response="accept"
                            ),
                        ),
                        DecisionOption(
                            label="Negotiate scope and deadline",
                            action=ClientWork(
                                kind="client_work",
                                opportunity_id=identifier,
                                response="negotiate",
                                proposed_scope="reduced",
                                proposed_deadline=day,
                            ),
                        ),
                        DecisionOption(
                            label="Decline work",
                            action=ClientWork(
                                kind="client_work", opportunity_id=identifier, response="decline"
                            ),
                        ),
                    ],
                )
            )
    return RunChoices(
        day=day,
        offers=offers,
        supplier_id=PRODUCT.supplier_id if model == "product" else None,
        rider_id=PRODUCT.rider_id if model == "product" else None,
        pending_card=run.outstanding_card,
    )
