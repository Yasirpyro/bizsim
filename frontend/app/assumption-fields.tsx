"use client";

import { useId } from "react";
import { useLanguage } from "./language";
import { type Api, pkr } from "./simulation-api";

type Assumption = Api["AssumptionItem"];
type BusinessModel = "product" | "service";
type Unit = "pkr" | "percent" | "count";

const fields: Record<string, [string, Unit]> = {
  starting_capital_pkr: ["Starting capital (PKR)", "pkr"],
  price_pkr: ["Price per sale (PKR)", "pkr"],
  unit_cost_pkr: ["Direct cost per sale (PKR)", "pkr"],
  owner_draw_pkr: ["Monthly owner draw (PKR)", "pkr"],
  marketing_cost_pkr: ["Daily advertising (PKR)", "pkr"],
  tools_software: ["Daily tools and software (PKR)", "pkr"],
  internet_power: ["Daily internet and power (PKR)", "pkr"],
  studio: ["Daily workspace costs (PKR)", "pkr"],
  organic_visits: ["Daily organic visits", "count"],
  initial_stock: ["Opening stock", "count"],
  delivery_cost_pkr: ["Courier charge per order (PKR)", "pkr"],
  cod_share_bps: ["Cash-on-delivery share (%)", "percent"],
  courier_delay_days: ["Courier payout delay (days)", "count"],
  cost_per_paid_visit_pkr: ["Cost per paid visit (PKR)", "pkr"],
  conversion_bps: ["Visit conversion rate (%)", "percent"],
  packaging_cost_pkr: ["Packaging per order (PKR)", "pkr"],
  cod_return_bps: ["Cash-on-delivery return rate (%)", "percent"],
  prepaid_return_bps: ["Prepaid return rate (%)", "percent"],
  leads_per_week: ["Weekly enquiries", "count"],
  hours_per_unit: ["Hours per project", "count"],
  daily_capacity_hours: ["Daily capacity (hours)", "count"],
  advance_share_bps: ["Client advance (%)", "percent"],
  balance_delay_days: ["Balance payment term (days)", "count"],
  platform_fee_bps: ["Platform fee (%)", "percent"],
  cost_per_paid_lead_pkr: ["Cost per paid enquiry (PKR)", "pkr"],
  proposal_bps: ["Enquiry-to-proposal rate (%)", "percent"],
  win_bps: ["Proposal win rate (%)", "percent"],
  client_default_bps: ["Client default rate (%)", "percent"],
  sales_cycle_min_days: ["Shortest sales cycle (days)", "count"],
  sales_cycle_max_days: ["Longest sales cycle (days)", "count"],
  project_min_days: ["Shortest project (days)", "count"],
  project_max_days: ["Longest project (days)", "count"],
  contractor_cost_per_hour_pkr: ["Contractor rate per hour (PKR)", "pkr"],
};

const costMultipliers: Record<string, number> = {
  owner_draw_pkr: 1,
  marketing_cost_pkr: 30,
  tools_software: 30,
  internet_power: 30,
  studio: 30,
};

const mainFields = {
  product: ["starting_capital_pkr", "price_pkr", "organic_visits", "unit_cost_pkr",
    "initial_stock", "cod_share_bps", "courier_delay_days"],
  service: ["starting_capital_pkr", "price_pkr", "leads_per_week", "unit_cost_pkr",
    "hours_per_unit", "advance_share_bps", "balance_delay_days"],
};

export function requiredAssumptions(items: Assumption[], model: BusinessModel) {
  const monthlyCosts = items.filter((item) => item.key in costMultipliers).map((item) => ({
    key: item.key,
    monthly: (Number.isFinite(item.value) ? item.value : 0) * costMultipliers[item.key],
  }));
  monthlyCosts.sort((a, b) => b.monthly - a.monthly || a.key.localeCompare(b.key, "en"));
  return [
    "price_pkr",
    model === "product" ? "organic_visits" : "leads_per_week",
    ...monthlyCosts.slice(0, 3).map((cost) => cost.key),
  ];
}

export function AssumptionFields({ items, model, required, checked, disabled, onConfirm, onChange }: {
  items: Assumption[];
  model: BusinessModel;
  required: string[];
  checked: boolean;
  disabled: boolean;
  onConfirm: (checked: boolean) => void;
  onChange: (key: string, value: number) => void;
}) {
  const { tr } = useLanguage();
  const costHint = useId();
  const renderField = (item: Assumption) =>
    <AssumptionField key={item.key} item={item} onChange={onChange} />;
  const keyFields = [...mainFields[model], ...Object.keys(costMultipliers)];
  const costs = required.slice(2).map((key) => tr(fields[key][0]));
  const byKey = new Map(items.map((item) => [item.key, item]));

  return <fieldset className="assumption-editor" disabled={disabled}>
    <legend>{tr("Assumptions to review")}</legend>
    <p>{tr("These estimates set the starting conditions for your simulation. Edit any value to match your idea.")}</p>
    <div className="editor-fields">
      {keyFields.flatMap((key) => {
        const item = byKey.get(key);
        return item ? [renderField(item)] : [];
      })}
    </div>
    <details className="assumption-details" onInvalid={(event) => { event.currentTarget.open = true; }}>
      <summary>{tr("Other assumptions")}</summary>
      <div className="editor-fields">
        {items.filter((item) => !keyFields.includes(item.key)).map(renderField)}
      </div>
    </details>
    <div className="assumption-confirm">
      <label>
        <input type="checkbox" checked={checked} required aria-describedby={costHint}
          onChange={(event) => onConfirm(event.target.checked)} />
        <span>{tr("I confirm the price, expected volume, and three highest monthly costs.")}</span>
      </label>
      <small id={costHint}>{tr("Costs to confirm")} · {costs.join(" · ")}</small>
    </div>
  </fieldset>;
}

function AssumptionField({ item, onChange }: {
  item: Assumption;
  onChange: (key: string, value: number) => void;
}) {
  const { tr } = useLanguage();
  const fieldId = useId();
  const hint = `${fieldId}-hint`;
  const [label, unit] = fields[item.key] ?? [item.key, "count"];
  const scale = unit === "percent" ? 100 : 1;
  return <div className="assumption-field">
    <label htmlFor={fieldId}>{tr(label)}
      <input id={fieldId} type="number" required min={item.low / scale} max={item.high / scale}
        step={1 / scale} value={Number.isFinite(item.value) ? item.value / scale : ""}
        aria-describedby={hint}
        onChange={(event) => onChange(item.key, Math.round(event.target.valueAsNumber * scale))} />
    </label>
    <small id={hint}>
      {tr(item.rationale)} <bdi>{(item.low / scale).toLocaleString("en-PK")}–{(item.high / scale).toLocaleString("en-PK")}</bdi>
    </small>
  </div>;
}

export function AssumptionsUsed({ items }: { items: Assumption[] }) {
  const { tr } = useLanguage();
  return <section className="report-assumptions">
    <h3>{tr("Assumptions used")}</h3>
    <dl className="review-values">
      {items.map((item) => {
        const [label, unit] = fields[item.key] ?? [item.key, "count"];
        const value = unit === "pkr" ? pkr(item.value) : unit === "percent" ?
          `${item.value / 100}%` : item.value.toLocaleString("en-PK");
        const source = item.source === "user" ? "Your input" : item.source === "benchmark" ? "Benchmark" :
          item.confirmed ? "Confirmed starting estimate" : "Default estimate";
        return <div key={item.key}>
          <dt>{tr(label)}</dt><dd><bdi>{value}</bdi><small>{tr(source)}</small></dd>
        </div>;
      })}
    </dl>
  </section>;
}
