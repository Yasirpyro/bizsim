"""Convert a grounded focus chosen by the Coach into a cited user review."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from backend.agents.coach_claims import validate_claim
from backend.agents.coach_tools import Review
from backend.schemas.models import Claim, ClaimMetric, DayCitation, LedgerLine, Locale


class ProposedMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    value: StrictInt


class ProposedReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    focus: str
    metrics: Annotated[list[ProposedMetric], Field(min_length=2, max_length=2)]


def validate_review(proposal: ProposedReview, review: Review) -> None:
    allowed = review.focuses.get(proposal.focus)
    supplied = {metric.name: metric.value for metric in proposal.metrics}
    values = review.metrics
    if allowed is None or supplied != {key: values[key] for key in allowed}:
        raise ValueError("Use the exact two metrics returned for the selected focus.")


def format_pkr(value: int) -> str:
    return f"{'−' if value < 0 else ''}PKR {abs(value):,}"


def format_review(proposal: ProposedReview, review: Review, day: int) -> str:
    values = {metric.name: metric.value for metric in proposal.metrics}
    if proposal.focus == "decision_profit":
        result = format_pkr(values["chosen_profit_change_pkr"])
        change = values["alternative_profit_difference_pkr"]
        direction = "up" if change >= 0 else "down"
        action = (
            "try it in replay"
            if change > 0
            else "keep your choice"
            if change < 0
            else "compare cash before switching"
        )
        return (
            f"You chose “{review.selected}” and net profit changed by {result} that day. "
            f"“{review.alternative}” would move net profit {direction} by "
            f"{format_pkr(abs(change))} in the same run, so {action}."
        )
    if proposal.focus == "decision_cash":
        result = format_pkr(values["chosen_profit_change_pkr"])
        change = values["alternative_min_cash_difference_pkr"]
        direction = "up" if change >= 0 else "down"
        action = (
            "replay it if cash is tight"
            if change > 0
            else "keep your choice to protect cash"
            if change < 0
            else "compare profit before switching"
        )
        return (
            f"You chose “{review.selected}” and net profit changed by {result} that day. "
            f"“{review.alternative}” would move the lowest cash balance {direction} by "
            f"{format_pkr(abs(change))} in the same run, so {action}."
        )
    period = "The final period" if day == 30 else "This week"
    if proposal.focus == "liquidity":
        cash_label, runway = format_pkr(values["cash_pkr"]), values["runway_days"]
        response = (
            "Delay new spending until cash covers at least two weeks of fixed costs."
            if runway < 14
            else "Use that buffer to test one change and track daily cash."
        )
        return (
            f"{cash_label} in cash covers {runway} days of fixed costs at the current rate. "
            f"{response}"
        )
    if proposal.focus == "collections":
        cash, due = values["cash_pkr"], values["receivables_pkr"]
        response = (
            "Follow up on unpaid balances before you commit to new costs."
            if due > max(0, cash // 2)
            else "Keep current payment terms and check that customers pay on time."
        )
        return f"{format_pkr(due)} is due from customers and cash is {format_pkr(cash)}. {response}"
    revenue, profit = values["period_revenue_pkr"], values["period_net_profit_pkr"]
    response = (
        "Earned sales did not cover costs, so test one price or cost change in replay."
        if profit < 0 and revenue > 0
        else "Costs ran ahead of sales, so confirm demand before adding spend."
        if profit < 0
        else "Check that the result repeats before increasing fixed costs."
    )
    return (
        f"{period} brought in {format_pkr(revenue)} in sales and "
        f"{format_pkr(profit)} in net profit. {response}"
    )


def format_urdu_review(proposal: ProposedReview, review: Review, day: int) -> str:
    values = {metric.name: metric.value for metric in proposal.metrics}
    if proposal.focus == "decision_profit":
        actual = format_pkr(values["chosen_profit_change_pkr"])
        change = values["alternative_profit_difference_pkr"]
        advice = "اسے دوبارہ چلا کر دیکھیں" if change > 0 else "فی الحال اپنا انتخاب برقرار رکھیں"
        return (
            f"آپ نے «{review.selected}» چنا اور اس دن خالص منافع میں {actual} کی تبدیلی ہوئی۔ "
            f"انہی حالات میں «{review.alternative}» کا خالص منافع سے فرق {format_pkr(change)} ہے، "
            f"اس لیے {advice}۔"
        )
    if proposal.focus == "decision_cash":
        actual = format_pkr(values["chosen_profit_change_pkr"])
        change = values["alternative_min_cash_difference_pkr"]
        advice = "نقدی کم ہو تو اسے دوبارہ آزمائیں" if change > 0 else "اپنا انتخاب برقرار رکھیں"
        return (
            f"آپ نے «{review.selected}» چنا اور اس دن خالص منافع میں {actual} کی تبدیلی ہوئی۔ "
            f"انہی حالات میں «{review.alternative}» سے کم ترین نقدی میں "
            f"{format_pkr(change)} کا فرق آتا، "
            f"اس لیے {advice}۔"
        )
    if proposal.focus == "liquidity":
        cash_label, runway = format_pkr(values["cash_pkr"]), values["runway_days"]
        advice = (
            "کم از کم دو ہفتوں کے مقررہ اخراجات کے لیے رقم جمع ہونے تک نئے خرچ مؤخر کریں۔"
            if runway < 14
            else "اس رقم سے ایک تبدیلی آزمائیں اور روزانہ نقدی کی صورت حال دیکھیں۔"
        )
        return (
            f"{cash_label} کی نقدی موجودہ شرح پر {runway} دن کے مقررہ اخراجات کے لیے کافی ہے۔ "
            f"{advice}"
        )
    if proposal.focus == "collections":
        cash, due = values["cash_pkr"], values["receivables_pkr"]
        advice = (
            "نئے خرچ سے پہلے بقایا رقم کی وصولی پر توجہ دیں۔"
            if due > max(0, cash // 2)
            else "ادائیگی کی موجودہ شرائط برقرار رکھیں اور وقت پر وصولی کی تصدیق کریں۔"
        )
        return (
            f"گاہکوں پر {format_pkr(due)} واجب الادا ہیں اور آپ کے پاس {format_pkr(cash)} نقد ہے۔ "
            f"{advice}"
        )
    period = "آخری مدت" if day == 30 else "اس ہفتے"
    revenue, profit = values["period_revenue_pkr"], values["period_net_profit_pkr"]
    advice = (
        "اخراجات پورے نہیں ہوئے، اس لیے قیمت یا لاگت میں ایک تبدیلی دوبارہ آزما کر دیکھیں۔"
        if profit < 0 and revenue > 0
        else "خرچ بڑھانے سے پہلے طلب کی تصدیق کریں۔"
        if profit < 0
        else "مقررہ اخراجات بڑھانے سے پہلے یہ نتیجہ دوبارہ حاصل کرنے کی کوشش کریں۔"
    )
    return (
        f"{period} میں {format_pkr(revenue)} کی فروخت اور {format_pkr(profit)} خالص منافع ہوا۔ "
        f"{advice}"
    )


def fallback_review(review: Review) -> ProposedReview:
    values = review.metrics
    return ProposedReview(
        focus=review.preferred_focus,
        metrics=[
            ProposedMetric(name=name, value=values[name])
            for name in review.focuses[review.preferred_focus]
        ],
    )


def make_claim(
    proposal: ProposedReview,
    review: Review,
    day: int,
    tool_call_id: str,
    ledger: list[LedgerLine],
    locale: Locale = "en",
) -> Claim:
    validate_review(proposal, review)
    citation = DayCitation(kind="day", day=day)
    claim = Claim(
        text=(
            format_urdu_review(proposal, review, day)
            if locale == "ur"
            else format_review(proposal, review, day)
        ),
        metrics=[
            ClaimMetric(name=item.name, value=item.value, tool_call_id=tool_call_id)
            for item in proposal.metrics
        ],
        citations=[citation],
    )
    validate_claim(
        claim, {tool_call_id: review.metrics}, [citation], [line.description for line in ledger]
    )
    return claim
