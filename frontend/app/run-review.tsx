"use client";

import { ArrowRight, Download, GitBranch, Link2, Printer } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import type { Blueprint } from "./blueprint-editor";
import { DecisionFields, type Action, decisionLabels } from "./decision-editor";
import { type Api, get, pkr, post } from "./simulation-api";
import { useLanguage } from "./language";
import { cardCharacters, previewCash } from "./market-decision";
import { ReportContent } from "./report-v2";
import "./run-review.css";

type Position = Api["RunState"]["position"];
type SummaryRow = [label: string, value: number, monetary: boolean];
const reportStages: Record<Api["ReportProgress"]["stage"], string> = {
  queued: "Report queued",
  stress: "Running 200 stress trials",
  alternatives: "Comparing improvements",
  pdf: "Preparing the PDF",
  complete: "Report ready",
  failed: "Report failed",
};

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

export default function RunReview({ run, decisions, blueprint, cardRecords, cards, reportProgress }: {
  run: Api["RunState"]; decisions: Api["DecisionSaved"][]; blueprint: Blueprint;
  cardRecords: Api["DecisionRecord"][]; cards: ReadonlyMap<string, Api["DecisionCard"]>;
  reportProgress?: Api["ReportProgress"];
}) {
  const { tr } = useLanguage();
  const [decisionId, selectDecision] = useState("");
  const [budget, setBudget] = useState("");
  const [edit, setEdit] = useState<{ id: string; action: Action }>();
  const [cardAlternative, setCardAlternative] = useState<{ cardId: string; optionId: string }>();
  const [comparison, setComparison] = useState<Api["CompareResult"]>();
  const [report, setReport] = useState<Api["ReportV2"]>();
  const [reportJob, setReportJob] = useState<Api["ReportJob"]>();
  const [reportError, setReportError] = useState("");
  const [shareMessage, setShareMessage] = useState("");
  const [reportComparison, setReportComparison] = useState<Api["CompareResult"]>();
  const [working, setWorking] = useState<"replay" | "report" | "improvement">();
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
  const progress = reportProgress?.job_id === reportJob?.job_id ? reportProgress : undefined;
  const reportPending = Boolean(reportJob && reportJob.status !== "failed" && !report && !reportError);
  const shareUrl = report?.hosted_url;

  useEffect(() => {
    if (!reportPending) return;
    const controller = new AbortController();
    const deadline = Date.now() + 120_000;
    let timer: number;
    async function checkReport() {
      try {
        const result = await post<Api["ReportV2"] | Api["ReportJob"]>(
          `/runs/${run.id}/report`, {}, controller.signal,
        );
        if (controller.signal.aborted) return;
        if ("verdict" in result) {
          setReport(result);
          setReportJob(undefined);
        } else if (result.status === "failed" || Date.now() >= deadline) {
          setReportError("Could not prepare the report. Try again.");
        } else {
          timer = window.setTimeout(checkReport, 2000);
        }
      } catch {
        if (controller.signal.aborted) return;
        if (Date.now() >= deadline) setReportError("Could not prepare the report. Try again.");
        else timer = window.setTimeout(checkReport, 2500);
      }
    }
    timer = window.setTimeout(checkReport, progress?.stage === "complete" ? 0 : 1700);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [run.id, reportPending, progress?.stage]);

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
    if (working || reportPending) return;
    setWorking("report");
    setReportError("");
    setReportJob(undefined);
    try {
      const result = await post<Api["ReportV2"] | Api["ReportJob"]>(`/runs/${run.id}/report`, {});
      if ("verdict" in result) setReport(result);
      else if (result.status === "failed") setReportError("Could not prepare the report. Try again.");
      else setReportJob(result);
    } catch (reason) {
      setReportError(reason instanceof Error ? reason.message : "Could not prepare the report. Try again.");
    } finally {
      setWorking(undefined);
    }
  }

  async function replayImprovement(changeKey: string) {
    if (working) return;
    setWorking("improvement");
    setReportError("");
    setReportComparison(undefined);
    try {
      const branch = await post<Api["ReplayResult"]>(`/runs/${run.id}/report/replay`, { change_key: changeKey });
      const comparison = await get<Api["CompareResult"]>(`/runs/${run.id}/compare?branch_id=${branch.branch.id}`);
      setReportComparison({
        ...comparison,
        original: { ...comparison.original, viability_score: report?.score },
        alternative: { ...comparison.alternative, viability_score: branch.branch.viability_score },
      });
    } catch (reason) {
      setReportError(reason instanceof Error ? reason.message : "Could not replay the improvement.");
    } finally {
      setWorking(undefined);
    }
  }

  async function copyReport(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setShareMessage("Report link copied.");
    } catch {
      window.open(url, "_blank", "noopener,noreferrer");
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
        {!report ? <button type="button" className="primary" onClick={openReport} disabled={Boolean(working) || reportPending}>
          {tr(working === "report" || reportPending ? "Preparing report…" : "Run stress test")}<ArrowRight size={15} aria-hidden="true" />
        </button> : <div className="report-actions">
          {shareUrl && <button className="quiet-button" type="button" onClick={() => void copyReport(shareUrl)}>
            <Link2 size={15} aria-hidden="true" /> {tr("Copy report link")}
          </button>}
          {report.pdf_url ? <a className="quiet-button" href={report.pdf_url} target="_blank" rel="noreferrer">
            <Download size={15} aria-hidden="true" /> {tr("Download PDF")}
          </a> : <button className="quiet-button" type="button" onClick={() => window.print()}><Printer size={15} aria-hidden="true" /> {tr("Save PDF")}</button>}
        </div>}
      </div>
      {shareMessage && <p className="report-feedback" role="status">{tr(shareMessage)}</p>}
      {reportPending && <div className="report-progress">
        <span id="report-progress-label" role="status">{tr(progress ? reportStages[progress.stage] : "Preparing report…")}</span>
        <progress aria-labelledby="report-progress-label" max={100} value={progress?.percent} />
        {progress && <bdi>{progress.percent}%</bdi>}
      </div>}
      {report ? <ReportContent report={report} replay={replayImprovement} replayDisabled={Boolean(working)}
        replayResult={reportComparison && <Comparison result={reportComparison} />} />
        : !reportPending && <p className="review-empty">{tr("Run 200 seeded scenarios to see how often this strategy turns a profit.")}</p>}
      {reportError && <p className="error-state" role="alert">{tr(reportError)}</p>}
    </section>}
    {error && <p className="error-state" role="alert">{error}</p>}
  </div>;
}

function Comparison({ result }: { result: Api["CompareResult"] }) {
  const { tr } = useLanguage();
  const original = summary(result.original.position);
  const alternative = summary(result.alternative.position);
  const originalScore = result.original.viability_score;
  const replayScore = result.alternative.viability_score;
  if (typeof originalScore === "number" && typeof replayScore === "number") {
    original.push(["Viability score", originalScore, false]);
    alternative.push(["Viability score", replayScore, false]);
  }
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
