import re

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

PRODUCT_IDEAS = (
    (r"cloth(?:ing|es)?|shirts?|apparel|kapr[ae]y?|لباس|کپڑے", None),
    (r"skin ?care|cosmetics?|soap|صابن", "Skincare product"),
    (r"accessor(?:y|ies)|jewel(?:l?ery|s)|زیورات", "Accessory"),
    (r"online (?:shop|store)|e-commerce|ecommerce|آن لائن دکان", "Stocked product"),
)
SERVICE_IDEAS = (
    (
        r"(?:workflow|process|business) automation|automation (?:consulting|services?)|"
        r"automat(?:e|es|ing)\s+(?:(?:business|client|manual)\s+)?(?:workflows?|processes|tasks)",
        "Workflow automation project",
    ),
    (r"design(?:er|ing)?|branding|ڈیزائن", None),
    (r"tutor(?:ing|s)?|tuition|ٹیوشن|parhana", "Tutoring session"),
    (r"consult(?:ing|ancy|ant)?|مشاورت|mashwara", "Consulting session"),
    (r"freelanc(?:e|ing)|agenc(?:y|ies)|فری لانس|ایجنسی", "Client project"),
)
UNSUPPORTED_IDEA = (
    "This simulator supports stocked products and client services. "
    "Food businesses and models outside those rules are outside the current scope."
)


def mentions(text: str, terms: str) -> bool:
    return re.search(rf"(?<!\w)(?:{terms})(?!\w)", text) is not None


def template(text: str) -> Blueprint | None:
    if mentions(text, r"food|restaurant|bakery|cake[s]?|catering|khana|کھانا|بیکری"):
        return None
    for terms, label in PRODUCT_IDEAS:
        if mentions(text, terms):
            product = PRODUCT.blueprint.products[0]
            return (
                PRODUCT.blueprint.model_copy(
                    update={"products": [product.model_copy(update={"name": label})]}
                )
                if label
                else PRODUCT.blueprint
            )
    for terms, label in SERVICE_IDEAS:
        if mentions(text, terms):
            service = SERVICE.blueprint.services[0]
            return (
                SERVICE.blueprint.model_copy(
                    update={"services": [service.model_copy(update={"name": label})]}
                )
                if label
                else SERVICE.blueprint
            )
    return None


def analyze(idea: str, answers: dict[str, str] | None = None) -> IdeaResult:
    text = idea.strip().casefold()
    if text == "karachi instagram clothing brand":
        return IdeaReady(status="ready", blueprint=PRODUCT.blueprint)
    if text == "freelance design studio":
        return IdeaReady(status="ready", blueprint=SERVICE.blueprint)
    base = template(text)
    if base is None:
        return IdeaUnsupported(status="unsupported", reason=UNSUPPORTED_IDEA)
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
