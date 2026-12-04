"""Render a read-only, self-contained viability report and print edition."""

from dataclasses import dataclass
from html import escape
from io import BytesIO
from os import environ
from pathlib import Path
from re import search
from threading import Lock

from arabic_reshaper import reshape  # type: ignore[import-untyped]
from bidi.algorithm import get_display  # type: ignore[import-untyped]
from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.enums import TA_LEFT, TA_RIGHT  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle  # type: ignore[import-untyped]
from reportlab.pdfbase import pdfmetrics  # type: ignore[import-untyped]
from reportlab.pdfbase.ttfonts import TTFont  # type: ignore[import-untyped]
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    Flowable,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    TableStyle,
)

from backend.schemas.models import Claim, Locale, ReportV2

LANGUAGE = {
    "Viability report": "کاروباری امکانات کی رپورٹ",
    "Simulated, not a prediction.": "یہ ایک سمولیشن ہے، پیش گوئی نہیں۔",
    "Download PDF": "پی ڈی ایف ڈاؤن لوڈ کریں",
    "Viable": "قابلِ عمل",
    "Viable with conditions": "شرائط کے ساتھ قابلِ عمل",
    "Risky": "خطرے والا",
    "Not viable": "ناقابلِ عمل",
    "Score components": "اسکور کے اجزا",
    "Key numbers": "اہم اعداد",
    "Stress test": "دباؤ کا ٹیسٹ",
    "Ending cash distribution": "اختتامی نقدی کی تقسیم",
    "Top improvements": "بہترین بہتریاں",
    "Sensitivity": "مفروضوں کا اثر",
    "Best decisions": "بہترین فیصلے",
    "Worst decisions": "کمزور ترین فیصلے",
    "Assumptions used": "استعمال کیے گئے مفروضے",
    "Coach review": "کوچ کا جائزہ",
    "Metric": "پیمانہ",
    "Value": "قدر",
    "Component": "جزو",
    "Score": "اسکور",
    "Profit chance": "منافع کا امکان",
    "Ruin chance": "نقدی ختم ہونے کا امکان",
    "Starting capital": "ابتدائی سرمایہ",
    "Revenue": "آمدنی",
    "Net profit": "خالص منافع",
    "Ending cash": "اختتامی نقدی",
    "Cash range": "نقدی کی حد",
    "Trials": "مشاہدات",
    "Change": "تبدیلی",
    "Median profit change": "درمیانی منافع میں تبدیلی",
    "Profit chance change": "منافع کے امکان میں تبدیلی",
    "Assumption": "مفروضہ",
    "Low estimate": "کم تخمینہ",
    "High estimate": "زیادہ تخمینہ",
    "Decision": "فیصلہ",
    "Alternative": "متبادل",
    "Profit difference": "منافع کا فرق",
    "Source": "ذریعہ",
    "Default estimate": "طے شدہ تخمینہ",
    "Confirmed estimate": "تصدیق شدہ تخمینہ",
    "Your input": "آپ کی فراہم کردہ قدر",
    "Benchmark": "معیاری موازنہ",
    "Review": "جائزہ",
    "Day": "دن",
}

STYLE = """
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#101921;color:#f8efe2}
body{margin:0}main{max-width:900px;margin:auto;padding:clamp(20px,5vw,64px)}
header{border-bottom:1px solid #55616b;padding-block-end:24px;margin-block-end:32px}
.brand{letter-spacing:.1em;color:#e9bd90;font-weight:750}h1{margin:.25em 0;font-size:2.4rem}
h2{font-size:1.25rem;margin-block-end:14px}.notice{color:#c9c2b7}
a{display:inline-block;padding:9px 14px;border:1px solid #e9bd90;border-radius:5px;color:#e9bd90}
a:focus-visible{outline:2px solid #fff;outline-offset:3px}
table{width:100%;border-collapse:collapse;text-align:start;font-variant-numeric:tabular-nums}
thead{background:#233242;color:#f8efe2}
td,th{border-bottom:1px solid #55616b;padding:9px;text-align:start;overflow-wrap:anywhere}
section{margin:24px 0 38px}.score{font-size:1.3rem;font-weight:700;color:#e9bd90}
.histogram{display:flex;align-items:end;height:108px;gap:6px;padding:8px 0;margin-block:0 16px}
.histogram span{flex:1;min-width:0;height:var(--height);background:#e9bd90}
@media(max-width:480px){h1{font-size:1.8rem}td,th{padding:7px 4px;font-size:.92rem}}
"""


@dataclass(frozen=True)
class Section:
    title: str
    headings: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def translate(text: str, locale: Locale) -> str:
    return LANGUAGE.get(text, text) if locale == "ur" else text


def pkr(amount: int) -> str:
    return f"PKR {amount:,}"


def _sections(report: ReportV2) -> list[Section]:
    position = report.run.position
    stress = report.stress
    sections = [
        Section(
            "Score components",
            ("Component", "Score"),
            tuple((item.label, f"{item.value:.1f} / 100") for item in report.score_components),
        ),
        Section(
            "Key numbers",
            ("Metric", "Value"),
            (
                ("Starting capital", pkr(report.initial_capital_pkr)),
                ("Revenue", pkr(position.revenue_pkr)),
                ("Net profit", pkr(position.net_profit_pkr)),
                ("Ending cash", pkr(position.cash_pkr)),
            ),
        ),
        Section(
            "Stress test",
            ("Metric", "Value"),
            (
                ("Trials", str(stress.runs)),
                ("Profit chance", f"{stress.profit_chance_bps / 100:g}%"),
                ("Ruin chance", f"{stress.ruin_chance_bps / 100:g}%"),
                *tuple(
                    (f"P{percentile}", pkr(amount))
                    for percentile, amount in (
                        (10, stress.cash_p10),
                        (50, stress.cash_p50),
                        (90, stress.cash_p90),
                    )
                ),
            ),
        ),
        Section(
            "Ending cash distribution",
            ("Cash range", "Trials"),
            tuple(
                (f"{pkr(item.low)} to {pkr(item.high)}", str(item.count))
                for item in stress.histogram
            ),
        ),
        Section(
            "Top improvements",
            ("Change", "Median profit change", "Profit chance change"),
            tuple(
                (
                    item.change_label,
                    pkr(item.delta_net_profit),
                    f"{item.delta_profit_chance_bps / 100:+g} pp",
                )
                for item in report.top_improvements
            ),
        ),
        Section(
            "Sensitivity",
            ("Assumption", "Low estimate", "High estimate"),
            tuple(
                (item.label, pkr(item.delta_net_profit_low), pkr(item.delta_net_profit_high))
                for item in report.sensitivity
            ),
        ),
    ]
    for title, decisions in (
        ("Best decisions", report.best_decisions),
        ("Worst decisions", report.worst_decisions),
    ):
        sections.append(
            Section(
                title,
                ("Decision", "Alternative", "Profit difference"),
                tuple(
                    (
                        f"{item.day} · {item.choice_label}",
                        item.alternative.change_label,
                        pkr(item.alternative.delta_net_profit),
                    )
                    for item in decisions
                ),
            )
        )
    sections.append(
        Section(
            "Assumptions used",
            ("Assumption", "Value", "Source"),
            tuple(
                (
                    item.key.replace("_", " "),
                    f"{item.value:,}",
                    "Default estimate"
                    if not item.confirmed
                    else {
                        "user": "Your input",
                        "benchmark": "Benchmark",
                        "assumption": "Confirmed estimate",
                    }[item.source],
                )
                for item in report.assumptions_used
            ),
        )
    )
    return [section for section in sections if section.rows]


def verdict(report: ReportV2) -> str:
    return report.verdict.replace("_", " ").capitalize()


def render_html(report: ReportV2, title: str, locale: Locale) -> str:
    def cell(text: str) -> str:
        return escape(translate(text, locale))

    sections = []
    for section in _sections(report):
        columns = "".join(f'<th scope="col">{cell(heading)}</th>' for heading in section.headings)
        rows = "".join(
            "<tr>" + "".join(f'<td dir="auto">{cell(value)}</td>' for value in row) + "</tr>"
            for row in section.rows
        )
        chart = ""
        if section.title == "Ending cash distribution":
            max_count = max(item.count for item in report.stress.histogram) or 1
            bars = "".join(
                f'<span style="--height:{100 * item.count / max_count:.3f}%"></span>'
                for item in report.stress.histogram
            )
            chart = f'<div class="histogram" aria-hidden="true">{bars}</div>'
        sections.append(
            f"<section><h2>{cell(section.title)}</h2>{chart}"
            f"<table><thead><tr>{columns}</tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )
    if report.narrative:
        sections.append(
            f"<section><h2>{cell('Coach review')}</h2><ul>"
            + "".join(
                f'<li dir="auto">{cell(claim.text)} '
                f"<small>{cell(_citations(claim, locale))}</small></li>"
                for claim in report.narrative
            )
            + "</ul></section>"
        )
    label = cell("Viability report")
    direction = "rtl" if locale == "ur" else "ltr"
    return (
        f'<!doctype html><html lang="{locale}" dir="{direction}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" '
        f'content="noindex,nofollow"><title>{escape(title)} | {label}</title><style>{STYLE}</style>'
        '</head><body><main><header><div class="brand">BizSim</div>'
        f'<h1 dir="auto">{escape(title)}</h1><p>{label}</p>'
        f'<p class="score">{cell(verdict(report))} · <bdi>{report.score} / 100</bdi></p>'
        f'<p class="notice">{cell("Simulated, not a prediction.")}</p>'
        f'<a href="{escape(report.pdf_url or "", quote=True)}">{cell("Download PDF")}</a></header>'
        + "".join(sections)
        + "</main></body></html>"
    )


font_lock = Lock()


def _font() -> str:
    with font_lock:
        if "ReportSans" not in pdfmetrics.getRegisteredFontNames():
            windows = Path(environ.get("SystemRoot", "C:/Windows")) / "Fonts" / "arial.ttf"
            paths = (
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                windows,
            )
            path = next((item for item in paths if item.is_file()), None)
            if path is None:
                raise RuntimeError("A Unicode font for report PDFs is missing.")
            pdfmetrics.registerFont(TTFont("ReportSans", str(path)))
    return "ReportSans"


def _citations(claim: Claim, locale: Locale) -> str:
    return ", ".join(
        f"{translate('Day', locale)} {item.day}" if item.kind == "day" else str(item.entry_id)[:8]
        for item in claim.citations
    )


def render_pdf(report: ReportV2, title: str, locale: Locale) -> bytes:
    target = BytesIO()
    body = SimpleDocTemplate(
        target,
        pagesize=A4,
        title=title,
        author="BizSim",
        leftMargin=44,
        rightMargin=44,
        topMargin=47,
        bottomMargin=42,
    )
    ink = colors.HexColor("#172631")
    muted = colors.HexColor("#4c5961")
    style = ParagraphStyle(
        "Report text",
        fontName=_font(),
        fontSize=9,
        leading=13,
        textColor=ink,
        alignment=TA_RIGHT if locale == "ur" else TA_LEFT,
    )

    def paragraph(text: str, **changes: object) -> Paragraph:
        content = translate(text, locale).replace("−", "-").replace("–", "-").replace("—", "-")
        if search(r"[\u0600-\u06FF]", content):
            content = get_display(reshape(content))
        local = ParagraphStyle("Report section", parent=style, **changes) if changes else style
        return Paragraph(escape(content), local)

    score = f"{report.score} / 100"
    if locale == "ur":
        score = "\u202a" + score + "\u202c"
    blocks: list[Flowable] = [
        paragraph(
            "BizSim  /  " + translate("Viability report", locale), textColor=muted, spaceAfter=8
        ),
        paragraph(title, fontSize=23, leading=29, spaceAfter=8),
        paragraph(
            f"{translate(verdict(report), locale)} · {score}",
            fontSize=13,
            leading=19,
            spaceAfter=6,
        ),
        paragraph("Simulated, not a prediction.", textColor=muted, spaceAfter=5),
    ]
    for section in _sections(report):
        blocks.append(
            paragraph(
                section.title,
                fontSize=13,
                leading=18,
                spaceBefore=14,
                spaceAfter=5,
                keepWithNext=True,
            )
        )
        columns = (0.58, 0.42) if len(section.headings) == 2 else (0.43, 0.3, 0.27)
        rows = [[paragraph(item, textColor=colors.white) for item in section.headings]]
        rows.extend([paragraph(value) for value in row] for row in section.rows)
        if locale == "ur":
            columns = columns[::-1]
            rows = [row[::-1] for row in rows]
        table = LongTable(rows, colWidths=[body.width * width for width in columns], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), ink),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.HexColor("#f0f2f3"), colors.white],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        blocks.append(table)
    if report.narrative:
        blocks.append(
            paragraph(
                "Coach review",
                fontSize=13,
                leading=18,
                spaceBefore=14,
                spaceAfter=5,
                keepWithNext=True,
            )
        )
        blocks.extend(
            paragraph(f"{claim.text} ({_citations(claim, locale)})", spaceAfter=6)
            for claim in report.narrative
        )

    def footer(canvas: Canvas, _document: SimpleDocTemplate) -> None:
        canvas.setFont(_font(), 8)
        canvas.setFillColor(muted)
        canvas.drawString(44, 23, "BizSim")
        canvas.drawRightString(A4[0] - 44, 23, str(canvas.getPageNumber()))

    body.build(blocks, onFirstPage=footer, onLaterPages=footer)
    return target.getvalue()
