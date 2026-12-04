"use client";

import { ArrowRight, GitBranch, Printer } from "lucide-react";
import { type FormEvent, useState } from "react";
import { AssumptionsUsed } from "./assumption-fields";
import type { Blueprint } from "./blueprint-editor";
import { DecisionFields, type Action, decisionLabels } from "./decision-editor";
import { type Api, get, pkr, post } from "./simulation-api";
import { useLanguage } from "./language";
import { cardCharacters, previewCash } from "./market-decision";
import "./run-review.css";

type Position = Api["RunState"]["position"];
type SummaryRow = [label: string, value: number, monetary: boolean];

function summary(position: Position): SummaryRow[] {
  const resource: SummaryRow = position.model === "product"
    ? ["Inventory (units)", Object.values(position.stock).reduce((sum, units) => sum + units, 0), false]
    : ["Capacity (hours)", position.capacity_hours, false];
  return [
    ["Available cash", position.cash_pkr, true],
    ["Revenue", position.revenue_pkr, true],
    ["Expenses", position.cogs_pkr + position.opex_pkr, true],
    ["Net profit", position.net_profit_pkr, true],
    resource,
    ["Receivables", position.receivables_pkr, true],
    ["Payables", position.payables_pkr, true],
    ["Debt", position.debt_pkr, true],
  ];
}

function signed(value: number, monetary = true) {
  return `${value < 0 ? "−" : value > 0 ? "+" : ""}${monetary ? pkr(Math.abs(value)) : Math.abs(value)}`;
}

export default function RunReview({ run, decisions, blueprint, cardRecords, cards }: {
  run: Api["RunState"]; decisions: Api["DecisionSaved"][]; blueprint: Blueprint;
  cardRecords: Api["DecisionRecord"][]; cards: ReadonlyMap<string, Api["DecisionCard"]>;
}) {
  const { tr } = useLanguage();
  const [decisionId, selectDecision] = useState("");
  const [budget, setBudget] = useState("");
  const [edit, setEdit] = useState<{ id: string; action: Action }>();
  const [cardAlternative, setCardAlternative] = useState<{ cardId: string; optionId: string }>();
  const [comparison, setComparison] = useState<Api["CompareResult"]>();
  const [report, setReport] = useState<Api["Report"]>();
  const [working, setWorking] = useState<"replay" | "report">();
  const [error, setError] = useState("");
  const replayChoices = [
    ...decisions.map((decision) => ({ kind: "action" as const, ...decision })),
    ...cardRecords.map((record) => ({ kind: "card" as const, id: record.card_id, day: record.day, record })),
  ].sort((first, second) => first.day - second.day);
  const selection = replayChoices.find((choice) => choice.id === decisionId) ?? replayChoices.at(-1);
  const baseline = selection?.kind === "action" && selection.action.kind === "set_marketing" ? selection.action : undefined;
  const editAction = edit?.id === selection?.id ? edit?.action : undefined;
  const selectedCard = selection?.kind === "card" ? cards.get(selection.id) : undefined;
  const alternativeOption = cardAlternative?.cardId === selectedCard?.id
    ? selectedCard?.options.find((option) => option.id === cardAlternative?.optionId) : undefined;

  async function replay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selection || working || (selection.kind === "card" && !selectedCard)) return;
    setWorking("replay");
    setError("");
    setComparison(undefined);
    try {
      const request = selection.kind === "card"
        ? { decision_id: selection.id, alternative_option_id: alternativeOption?.id ?? null }
        : { decision_id: selection.id, alternative: baseline && budget.trim() !== "" ? { ...baseline, spend_pkr: Number(budget) } : editAction ?? null };
      const branch = await post<Api["ReplayResult"]>(`/runs/${run.id}/replay`, request satisfies Api["ReplayRequest"]);
      const result = await get<Api["CompareResult"]>(`/runs/${run.id}/compare?branch_id=${branch.branch.id}`);
      setComparison(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not replay the decision.");
    } finally {
      setWorking(undefined);
    }
  }

  async function openReport() {
    setWorking("report");
    setError("");
    try {
      setReport(await get<Api["Report"]>(`/runs/${run.id}/report`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not prepare the report.");
    } finally {
      setWorking(undefined);
    }
  }

  return <div className="run-review" id="review">
    <section className="panel review-panel" aria-labelledby="replay-heading">
      <div className="panel-heading">
        <div><h2 id="replay-heading">{tr("Decision replay")}</h2><p>{tr("Compare a different choice with this run.")}</p></div>
        <span className="heading-icon"><GitBranch size={17} /></span>
      </div>
      {selection ? <form className="replay-controls" onSubmit={replay}>
        <label>{tr("Past decision")}
          <select value={selection.id} onChange={(event) => {
            selectDecision(event.target.value);
            setCardAlternative(undefined);
            setBudget("");
            setEdit(undefined);
            setComparison(undefined);
          }}>
            {replayChoices.map((choice) => {
              let label;
              if (choice.kind === "card") {
                const card = cards.get(choice.id);
                const option = card?.options.find((item) => item.id === choice.record.option_id);
                label = card ? `${tr(cardCharacters[card.character])} · ${tr(option?.label ?? "Decision recorded")}` : tr("Decision recorded");
              } else {
                label = choice.action.kind === "set_marketing"
                  ? pkr(choice.action.spend_pkr) + " " + tr("Advertising") : tr(decisionLabels[choice.action.kind]);
              }
              return <option key={choice.id} value={choice.id}>{tr("Day {day}", { day: choice.day })} · {label}</option>;
            })}
          </select>
        </label>
        {selection.kind === "card" && <label>{tr("Alternative choice")}
          <select value={alternativeOption?.id ?? ""} disabled={!selectedCard}
            onChange={(event) => setCardAlternative({ cardId: selection.id, optionId: event.target.value })}>
            <option value="">{tr(selectedCard ? "Repeat original choice" : "Loading decision options…")}</option>
            {selectedCard?.options.filter((option) => option.id !== selection.record.option_id).map((option) =>
              <option key={option.id} value={option.id}>{tr(option.label)}</option>)}
          </select>
          {alternativeOption && <small className="replay-cash-preview">
            {tr("7-day cash impact")} <bdi>{previewCash(alternativeOption.preview.cash_impact_pkr)}</bdi>
          </small>}
        </label>}
        {baseline && <label>{tr("Alternative budget (PKR)")}
          <input type="number" min="0" step="1" value={budget} onChange={(event) => setBudget(event.target.value)}
            placeholder={tr("Leave blank to repeat")} />
        </label>}
        {selection.kind === "action" && !baseline && <button type="button" className="quiet-button" aria-expanded={Boolean(editAction)}
          onClick={() => setEdit(editAction ? undefined : { id: selection.id, action: selection.action })}>
          {tr(editAction ? "Repeat original choice" : "Edit alternative")}
        </button>}
        {editAction && <div className="editor-fields">
          <DecisionFields action={editAction} blueprint={blueprint} day={selection.day}
            update={(action) => setEdit({ id: selection.id, action })} />
        </div>}
        <button type="submit" className="primary" disabled={Boolean(working) || (selection.kind === "card" && !selectedCard)}>
          {tr(working === "replay" ? "Replaying…" : "Compare runs")}<ArrowRight size={15} />
        </button>
      </form> : <p className="review-empty">{tr("Save a decision and simulate its day to unlock replay.")}</p>}
      {comparison && <Comparison result={comparison} />}
    </section>
    {run.day === 30 && <section className="panel review-panel" id="run-report" aria-labelledby="report-heading">
      <div className="panel-heading">
        <div><h2 id="report-heading">{tr("Viability report")}</h2><p>{tr(blueprint.name)} · {tr("Day {day}", { day: 30 })}</p></div>
        {!report ? <button type="button" className="primary" onClick={openReport} disabled={Boolean(working)}>
          {tr(working === "report" ? "Running 200 trials…" : "Run stress test")}<ArrowRight size={15} />
        </button> : <button className="quiet-button" type="button" onClick={() => window.print()}><Printer size={15} /> {tr("Save PDF")}</button>}
      </div>
      {report ? <ReportContent report={report} /> : <p className="review-empty">{tr("Run 200 seeded scenarios to see how often this strategy turns a profit.")}</p>}
    </section>}
    {error && <p className="error-state" role="alert">{error}</p>}
  </div>;
}

function Comparison({ result }: { result: Api["CompareResult"] }) {
  const { tr } = useLanguage();
  const original = summary(result.original.position);
  const alternative = summary(result.alternative.position);
  return <div className="review-results" aria-live="polite">
    <div className="comparison-heading">
      <strong>{tr("Day {day} comparison", { day: result.original.day })}</strong>
      <span>{tr("{amount} net profit change", { amount: signed(result.alternative.position.net_profit_pkr - result.original.position.net_profit_pkr) })}</span>
    </div>
    <ProfitChart original={result.original.position.net_profit_pkr} alternative={result.alternative.position.net_profit_pkr} />
    <div className="review-table-wrap">
      <table className="review-table">
        <thead><tr>{["Metric", "Original", "Replay", "Change"].map((label) => <th scope="col" key={label}>{tr(label)}</th>)}</tr></thead>
        <tbody>{original.map(([label, value, monetary], index) => {
          const alternativeValue = alternative[index][1];
          return <tr key={label}><th scope="row">{tr(label)}</th>
            <td>{monetary ? pkr(value) : value}</td><td>{monetary ? pkr(alternativeValue) : alternativeValue}</td>
            <td>{signed(alternativeValue - value, monetary)}</td></tr>;
        })}</tbody>
      </table>
    </div>
    <details className="review-details"><summary>{tr("Replay market events")}</summary>
      <ol className="review-events">{result.alternative_events.map((event) =>
        <li key={event.id}><strong>{tr("Day {day}", { day: event.day })}</strong> {tr(event.summary)}<span>{tr(event.origin)}</span></li>)}</ol>
    </details>
  </div>;
}

function ProfitChart({ original, alternative }: { original: number; alternative: number }) {
  const { tr } = useLanguage();
  const extent = Math.max(1, Math.abs(original), Math.abs(alternative));
  return <figure className="profit-chart">
    <figcaption>{tr("Net profit")}</figcaption>
    {([[tr("Original"), original], [tr("Replay"), alternative]] as const).map(([label, value], index) =>
      <div className="profit-chart-row" key={label}>
        <span>{label}</span>
        <span className="profit-axis" aria-hidden="true"><i className={index === 0 ? "original" : "alternate"}
          style={{ left: `${value < 0 ? 50 - Math.abs(value) / extent * 50 : 50}%`, width: `${Math.abs(value) / extent * 50}%` }} /></span>
        <bdi>{signed(value)}</bdi>
      </div>)}
  </figure>;
}

function ReportContent({ report }: { report: Api["Report"] }) {
  const { tr } = useLanguage();
  const stress = report.stress;
  const position = report.run.position;
  return <div className="review-results">
    <div className="report-overview">
      <div><span>{tr("Viability score")}</span><strong><bdi>{report.run.viability_score}<small> / 100</small></bdi></strong></div>
      <ClaimList claims={report.assessment} />
    </div>
    <details className="review-details print-include"><summary>{tr("How the score is calculated")}</summary><p>{tr(report.score_formula)}</p></details>
    <div className="report-sections">
      <section><h3>{tr("Financial results")}</h3>
        <dl className="review-values">
          <div><dt>{tr("Starting capital")}</dt><dd>{pkr(report.initial_capital_pkr)}</dd></div>
          {summary(position).map(([label, value, monetary]) => <div key={label}><dt>{tr(label)}</dt><dd>{monetary ? pkr(value) : value}</dd></div>)}
          <div><dt>{tr("Net margin")}</dt><dd>{report.margin_bps === null ? tr("No revenue") : `${report.margin_bps / 100}%`}</dd></div>
        </dl>
      </section>
      <section><h3>{tr("Stress test · {count} runs", { count: stress.runs })}</h3><p className="review-empty">{tr(stress.label)}</p>
        <dl className="review-values">
          <div><dt>{tr("Chance of profit")}</dt><dd>{stress.profit_chance_bps / 100}%</dd></div>
          <div><dt>{tr("Median ending cash")}</dt><dd>{pkr(stress.median_cash_pkr)}</dd></div>
          <div><dt>{tr("Worst ending cash")}</dt><dd>{pkr(stress.worst_cash_pkr)}</dd></div>
          <div><dt>{tr("Median runway")}</dt><dd>{tr("{count} days", { count: stress.median_runway_days })}</dd></div>
          <div><dt>{tr("Median break-even day")}</dt><dd>{stress.median_break_even_day ?? tr("Not reached")}</dd></div>
        </dl>
      </section>
      {([
        ["Risks", report.risks], ["What to test next", report.alternatives], ["Lessons", report.lessons],
        ["Highest-profit decision day", report.best_decisions], ["Lowest-profit decision day", report.worst_decisions],
      ] as const).map(([title, claims]) => claims.length > 0 && <section key={title}><h3>{tr(title)}</h3><ClaimList claims={claims} /></section>)}
    </div>
    {Boolean(report.assumptions_used?.length) && <AssumptionsUsed items={report.assumptions_used ?? []} />}
  </div>;
}

function ClaimList({ claims }: { claims: Api["CitedClaim"][] }) {
  const { tr } = useLanguage();
  return <ul className="report-claims">{claims.map((claim, index) => <li key={index}>
    {tr(claim.text)}
    <small>{claim.citations.map((cite) => cite.kind === "day" ? tr("Day {day}", { day: cite.day }) : `${tr("Ledger")} ${cite.entry_id.slice(0, 8)}`).join(" · ")}</small>
  </li>)}</ul>;
}
