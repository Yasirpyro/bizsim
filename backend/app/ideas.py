from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import (
    Blueprint,
    IdeaClarification,
    IdeaReady,
    IdeaResult,
    IdeaUnsupported,
)

QUESTIONS = {
    "name": "What is the business name?",
    "location": "Where will it operate?",
    "customers": "Who will buy from you?",
}


def analyze(idea: str, answers: dict[str, str] | None = None) -> IdeaResult:
    base: Blueprint
    text = idea.casefold()
    if text == "karachi instagram clothing brand":
        return IdeaReady(status="ready", blueprint=PRODUCT.blueprint)
    if text == "freelance design studio":
        return IdeaReady(status="ready", blueprint=SERVICE.blueprint)
    if any(term in text for term in ("clothing", "shirt", "apparel", "kapray", "کپڑے")):
        base = PRODUCT.blueprint
    elif any(term in text for term in ("design", "branding", "ڈیزائن")):
        base = SERVICE.blueprint
    else:
        return IdeaUnsupported(
            status="unsupported",
            reason="This preview supports clothing products and freelance design services.",
        )
    answers = answers or {}
    remaining = {key: question for key, question in QUESTIONS.items() if not answers.get(key)}
    if remaining:
        return IdeaClarification(status="clarify", model=base.model, questions=remaining)
    return IdeaReady(
        status="ready",
        blueprint=base.model_copy(
            update={
                "name": answers["name"],
                "location": answers["location"],
                "target_customers": answers["customers"],
                "description": idea,
            }
        ),
    )
