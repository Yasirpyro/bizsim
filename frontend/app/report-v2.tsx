import { GitBranch } from "lucide-react";
import type { ReactNode } from "react";
import { AssumptionsUsed } from "./assumption-fields";
import { useLanguage } from "./language";
import { type Api, pkr } from "./simulation-api";

const verdictLabels: Record<Api["ReportV2"]["verdict"], string> = {
  viable: "Viable",
  viable_with_conditions: "Viable with conditions",
  risky: "Risky",
  not_viable: "Not viable",
};

function signed(amount: number) {
  return `${amount < 0 ? "−" : amount > 0 ? "+" : ""}${pkr(Math.abs(amount))}`;
}

export function ReportContent({ report, replay, replayDisabled, replayResult }: {
  report: Api["ReportV2"];
  replay: (key: string) => void;
  replayDisabled: boolean;
  replayResult?: ReactNode;
}) {
  const { tr, locale } = useLanguage();
  const stress = report.stress;
  const position = report.run.position;
  const numbers = [
    ["Starting capital", pkr(report.initial_capital_pkr)],
    ["Revenue", pkr(position.revenue_pkr)],
    ["Net profit", pkr(position.net_profit_pkr)],
    ["Available cash", pkr(position.cash_pkr)],
    ["Net margin", report.margin_bps === null ? tr("No revenue") : `${report.margin_bps / 100}%`],
    ["Median break-even day", stress.payback_day_p50 ?? tr("Not reached")],
    ["Chance of profit", `${stress.profit_chance_bps / 100}%`],
    ["Chance of running out of cash", `${stress.ruin_chance_bps / 100}%`],
  ];
  const largestBin = Math.max(1, ...stress.histogram.map((bin) => bin.count));
  const sensitivityExtent = Math.max(1, ...report.sensitivity.flatMap((item) => [
    Math.abs(item.delta_net_profit_high), Math.abs(item.delta_net_profit_low),
  ]));

  return <div className="review-results viability-report" lang={locale}>
    <div className="report-overview report-verdict">
      <div>
        <h3>{tr(verdictLabels[report.verdict])}</h3>
        <strong><bdi>{report.score}<small> / 100</small></bdi></strong>
        <span>{tr("Viability score")}</span>
      </div>
      <div className="report-components">
        {report.score_components.map((component) => <div className="report-component" key={component.key}>
          <label htmlFor={`score-${component.key}`}>{tr(component.label)}</label>
          <bdi>{component.value.toFixed(1)}</bdi>
          <meter id={`score-${component.key}`} min={0} max={100} value={component.value} />
        </div>)}
      </div>
    </div>
    <p className="report-disclaimer">{tr(stress.label)}</p>
    <details className="review-details print-include"><summary>{tr("How the score is calculated")}</summary><p>{tr(report.score_formula)}</p></details>

    <div className="report-sections">
      <section>
        <h3>{tr("Financial results")}</h3>
        <dl className="review-values">{numbers.map(([label, value]) => <div key={label}>
          <dt>{tr(String(label))}</dt><dd><bdi>{value}</bdi></dd>
        </div>)}</dl>
      </section>
      <section>
        <h3>{tr("Stress test · {count} runs", { count: stress.runs })}</h3>
        <figure className="cash-histogram">
          <figcaption>{tr("Ending cash across simulations")}</figcaption>
          <ul className="cash-bars" dir="ltr" aria-hidden="true">
            {stress.histogram.map((bin) => <li key={bin.low} style={{ height: `${Math.max(1, bin.count / largestBin * 100)}%` }}
              title={`${pkr(bin.low)} – ${pkr(bin.high)} · ${bin.count}`} />)}
          </ul>
          <details className="review-details"><summary>{tr("View histogram data")}</summary>
            <dl className="review-values">{stress.histogram.map((bin) => <div key={bin.low}>
              <dt><bdi>{pkr(bin.low)} – {pkr(bin.high)}</bdi></dt><dd>{bin.count}</dd>
            </div>)}</dl>
          </details>
        </figure>
        <dl className="report-percentiles">
          {([["P10", stress.cash_p10], ["P50", stress.cash_p50], ["P90", stress.cash_p90]] as const).map(([label, value]) =>
            <div key={label}><dt>{label}</dt><dd><bdi>{pkr(value)}</bdi></dd></div>)}
        </dl>
      </section>
    </div>

    <section className="report-section">
      <h3>{tr("Top improvements")}</h3>
      <div className="review-table-wrap">
        <table className="review-table improvements-table">
          <thead><tr>
            <th scope="col">{tr("Change")}</th><th scope="col">{tr("Median profit change")}</th>
            <th scope="col">{tr("Profit chance change")}</th><th scope="col">{tr("Replay")}</th>
          </tr></thead>
          <tbody>{report.top_improvements.map((improvement) => {
            const key = improvement.params.change_key;
            const chance = improvement.delta_profit_chance_bps / 100;
            return <tr key={improvement.change_label}>
              <th scope="row">{tr(improvement.change_label)}</th>
              <td><bdi>{signed(improvement.delta_net_profit)}</bdi></td>
              <td><bdi>{chance > 0 ? "+" : ""}{chance} {tr("pp")}</bdi></td>
              <td>{typeof key === "string" && <button type="button" className="quiet-button" onClick={() => replay(key)} disabled={replayDisabled}
                aria-label={tr("Try {change} in replay", { change: tr(improvement.change_label) })}>
                <GitBranch size={14} aria-hidden="true" /> {tr("Try this in replay")}
              </button>}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      {replayResult}
    </section>

    {report.sensitivity.length > 0 && <section className="report-section">
      <h3>{tr("Sensitivity")}</h3>
      <p className="report-feedback">{tr("Profit change when one assumption changes by 20%.")}</p>
      <div className="sensitivity-chart">
        <div className="sensitivity-key">{tr("Assumption")}</div><div className="sensitivity-key">{tr("Profit impact")}</div>
        <div className="sensitivity-key" dir="ltr">−20%</div><div className="sensitivity-key" dir="ltr">+20%</div>
        {report.sensitivity.map((item) => <div className="sensitivity-row" key={item.key}>
          <span>{tr(item.label)}</span>
          <span className="sensitivity-axis" dir="ltr" aria-hidden="true">
            {[item.delta_net_profit_low, item.delta_net_profit_high].map((amount, index) => <i key={index}
              style={{ width: `${Math.abs(amount) / sensitivityExtent * 50}%`,
                left: `${amount < 0 ? 50 - Math.abs(amount) / sensitivityExtent * 50 : 50}%` }} />)}
          </span>
          <bdi>{signed(item.delta_net_profit_low)}</bdi><bdi>{signed(item.delta_net_profit_high)}</bdi>
        </div>)}
      </div>
    </section>}

    <div className="report-sections">
      {([["Best decisions", report.best_decisions], ["Worst decisions", report.worst_decisions]] as const).map(([title, items]) =>
        items.length > 0 && <section key={title}><h3>{tr(title)}</h3>
          <dl className="review-values">{items.map((item) => <div key={item.decision_id}>
            <dt>{tr("Day {day}", { day: item.day })} · {tr(item.choice_label)}<small>{tr(item.alternative.change_label)}</small></dt>
            <dd><bdi>{signed(item.alternative.delta_net_profit)}</bdi></dd>
          </div>)}</dl>
        </section>)}
    </div>

    {report.assumptions_used.length > 0 && <AssumptionsUsed items={report.assumptions_used} />}
    {report.narrative.length > 0 && <section className="report-section">
      <h3>{tr("Coach analysis")}</h3>
      <ul className="report-claims">{report.narrative.map((claim, index) => <li key={index}>
        <p dir="auto">{tr(claim.text)}</p>
        <small>{claim.citations.map((cite) => cite.kind === "day" ? tr("Day {day}", { day: cite.day }) :
          `${tr("Ledger")} ${cite.entry_id.slice(0, 8)}`).join(" · ")}</small>
      </li>)}</ul>
    </section>}
  </div>;
}
