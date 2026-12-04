"""Validate Coach claims against an exact tool result from the current turn."""

import re
from collections.abc import Mapping, Sequence
from unicodedata import normalize

from backend.schemas.models import Citation, Claim

MetricResults = Mapping[str, Mapping[str, int | float]]


def normalized(text: str) -> str:
    return " ".join(re.findall(r"\w+", normalize("NFKC", text).casefold()))


def validate_claim(
    claim: Claim,
    results: MetricResults,
    allowed_citations: Sequence[Citation],
    ledger_descriptions: Sequence[str] = (),
) -> None:
    if not claim.metrics:
        raise ValueError("A Coach claim needs evidence.")
    seen: set[tuple[str, str]] = set()
    for metric in claim.metrics:
        identity = metric.tool_call_id, metric.name
        evidence = results.get(metric.tool_call_id, {})
        if identity in seen or metric.name not in evidence or metric.value != evidence[metric.name]:
            raise ValueError("A Coach metric must match one exact value from this turn.")
        seen.add(identity)
    if not claim.citations or any(
        citation not in allowed_citations for citation in claim.citations
    ):
        raise ValueError("A Coach claim must cite evidence from this turn.")
    text = normalized(claim.text)
    wrappers = (
        "the ledger records ",
        "the ledger shows ",
        "the transaction records ",
        "the entry shows ",
    )
    for wrapper in wrappers:
        text = text.removeprefix(wrapper)
    for description in ledger_descriptions:
        entry = normalized(description)
        if text == entry:
            raise ValueError("A Coach claim must do more than repeat a ledger entry.")
        if text.startswith(entry + " "):
            suffix = text.removeprefix(entry).strip()
            restatement = all(
                word.isdecimal()
                or word
                in {
                    "was",
                    "cost",
                    "paid",
                    "earned",
                    "totaled",
                    "of",
                    "by",
                    "in",
                    "cash",
                    "pkr",
                    "rs",
                }
                for word in suffix.split()
            )
            if restatement or suffix in {"increased available cash", "reduced available cash"}:
                raise ValueError("A Coach claim must do more than repeat a ledger entry.")
