from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from backend.engine.errors import RuleViolation
from backend.schemas.models import EventResponse

ServiceIssue = Literal["late_payment", "revision"]
SERVICE_ISSUES: dict[ServiceIssue, tuple[str, dict[str, str]]] = {
    "late_payment": (
        "Late client payment",
        {
            "follow_up": "Follow up on payment (PKR 250)",
            "wait": "Wait three days",
        },
    ),
    "revision": (
        "Client revision request",
        {
            "accept_revision": "Accept revision (2 hours)",
            "limit_revision": "Limit revision (1 hour)",
        },
    ),
}


def scenario_id(model: str, action: str, day: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"bizsim:{model}:{action}:{day}")


def pause_ads(action: EventResponse, model: str, day: int, has_event: bool) -> bool:
    if not has_event or action.event_id != scenario_id(model, "market", day):
        raise RuleViolation("Select a scheduled event for this day.")
    if action.option_id not in {"continue", "pause_ads"}:
        raise RuleViolation("Select a listed event response.")
    return action.option_id == "pause_ads"
