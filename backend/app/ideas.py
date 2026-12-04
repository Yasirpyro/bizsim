import re

from backend.engine.idea_assumptions import PROFILE_FIELD, normalize_idea_blueprint, profile_items
from backend.scenarios.config import PRODUCT, SERVICE
from backend.scenarios.idea_profiles import PROFILES
from backend.schemas.models import (
    Assumption,
    Blueprint,
    IdeaClarification,
    IdeaReady,
    IdeaResult,
    IdeaUnsupported,
    ProductBlueprint,
)

QUESTIONS = {
    "name": "What is the business name?",
    "location": "Where will it operate?",
    "customers": "Who will buy from you?",
}

PRODUCT_IDEAS = (
    (r"cloth(?:ing|es)?|shirts?|apparel|kapr[ae]y?|لباس|کپڑے", "clothing"),
    (r"skin ?care|cosmetics?|soap|صابن", "beauty_products"),
    (r"accessor(?:y|ies)|jewel(?:l?ery|s)|زیورات", "accessories"),
    (
        r"(?:fitness|sports|dietary|nutrition)\s+supplements?|supplements?\s+(?:shop|store)",
        "stocked_product",
    ),
    (r"online (?:shop|store)|e-commerce|ecommerce|retail|آن لائن دکان", "stocked_product"),
)
SERVICE_IDEAS = (
    (
        r"(?:workflow|process|business) automation|automation (?:consulting|services?)|"
        r"automat(?:e|es|ing)\s+(?:(?:business|client|manual|healthcare)\s+){0,3}"
        r"(?:workflows?|processes|tasks)|ورک فلو آٹومیشن",
        "workflow_automation",
    ),
    (
        r"(?:ai|artificial intelligence|machine learning|data)\s+"
        r"(?:consult(?:ing|ancy|ant)?|strategy|services?|agenc(?:y|ies))",
        "technical_consulting",
    ),
    (r"design(?:er|ing)?|branding|ڈیزائن", "design"),
    (r"tutor(?:ing|s)?|tuition|ٹیوشن|parhana", "tutoring"),
    (r"consult(?:ing|ancy|ant)?|مشاورت|mashwara", "consulting"),
    (r"freelanc(?:e|ing)|agenc(?:y|ies)|client services?|فری لانس|ایجنسی", "client_project"),
)
UNSUPPORTED_IDEA = (
    "This simulator supports stocked products and client services. "
    "Food businesses and models outside those rules are outside the current scope."
)


def mentions(text: str, terms: str) -> bool:
    return re.search(rf"(?<!\w)(?:{terms})(?!\w)", text) is not None


def match_profile(text: str) -> str | None:
    if mentions(text, r"food|restaurant|bakery|cake[s]?|catering|khana|کھانا|بیکری"):
        return None
    return next(
        (key for terms, key in (*PRODUCT_IDEAS, *SERVICE_IDEAS) if mentions(text, terms)), None
    )


def idea_blueprint(profile_key: str, idea: str, answers: dict[str, str]) -> Blueprint:
    profile = PROFILES[profile_key]
    base = PRODUCT.blueprint if profile.model == "product" else SERVICE.blueprint
    values = {
        "name": answers["name"],
        "location": answers["location"],
        "target_customers": answers["customers"],
        "description": idea,
        "assumptions": [
            Assumption(field=PROFILE_FIELD, source_type="assumption", source=profile_key),
        ],
        "assumption_items": profile_items(profile),
    }
    if isinstance(base, ProductBlueprint):
        values["products"] = [base.products[0].model_copy(update={"name": profile.offer})]
    else:
        values["services"] = [base.services[0].model_copy(update={"name": profile.offer})]
    return normalize_idea_blueprint(base.model_copy(update=values))


def analyze(idea: str, answers: dict[str, str] | None = None) -> IdeaResult:
    text = idea.strip().casefold()
    if text == "karachi instagram clothing brand":
        return IdeaReady(status="ready", blueprint=PRODUCT.blueprint)
    if text == "freelance design studio":
        return IdeaReady(status="ready", blueprint=SERVICE.blueprint)
    profile_key = match_profile(text)
    if profile_key is None:
        return IdeaUnsupported(status="unsupported", reason=UNSUPPORTED_IDEA)
    answers = answers or {}
    remaining = {key: question for key, question in QUESTIONS.items() if not answers.get(key)}
    if remaining:
        return IdeaClarification(
            status="clarify", model=PROFILES[profile_key].model, questions=remaining
        )
    return IdeaReady(
        status="ready",
        blueprint=idea_blueprint(profile_key, idea, answers),
    )
