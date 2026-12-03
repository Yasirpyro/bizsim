"use client";

import { useEffect, useId, useState } from "react";
import { type Blueprint, NumberField } from "./blueprint-editor";
import { useLanguage } from "./language";
import { type Api, get } from "./simulation-api";

export type Action = Api["DecisionRequest"]["action"];
type Kind = Action["kind"];
export const decisionLabels: Record<Kind, string> = {
  set_marketing: "Advertising", set_price: "Pricing", buy_stock: "Order stock",
  set_delivery: "Delivery", set_payment_terms: "Payment terms", allocate_capacity: "Work capacity",
  handle_return: "Returned order", client_work: "Client enquiry", respond_to_event: "Market event",
};

function SelectField<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: Record<T, string>; onChange: (value: T) => void;
}) {
  const { tr } = useLanguage();
  const labelId = useId();
  return <label><span id={labelId}>{tr(label)}</span><select aria-labelledby={labelId} value={value} onChange={(event) => onChange(event.target.value as T)}>
    {Object.entries<string>(options).map(([key, label]) => <option key={key} value={key}>{tr(label)}</option>)}
  </select></label>;
}

export function DecisionFields({ action, update, blueprint, day }: {
  action: Action; update: (action: Action) => void; blueprint: Blueprint; day: number;
}) {
  const offers = blueprint.model === "product" ? blueprint.products : blueprint.services;
  const names = Object.fromEntries(offers.map((item) => [item.id, item.name]));
  switch (action.kind) {
    case "set_marketing":
      return <>
        {blueprint.model === "product" && <SelectField label="Marketing channel" value={action.channel}
          options={{ paid_ads: "Paid ads", organic: "Organic content", influencer: "Influencer", platform: "Platform" }}
          onChange={(channel) => update({ ...action, channel, spend_pkr: channel === "paid_ads" ? blueprint.marketing_cost_pkr : 0 })} />}
        <NumberField label={action.channel === "paid_ads" ? "Daily paid ads budget (PKR)" : "Daily channel budget (PKR)"}
          value={action.spend_pkr} onChange={(spend_pkr) => update({ ...action, spend_pkr })} />
      </>;
    case "set_price":
      return <>
        <SelectField label="Offer" options={names} value={action.offer_id} onChange={(offer_id) => {
          const offer = offers.find((item) => item.id === offer_id);
          if (offer) update({ ...action, offer_id, price_pkr: offer.price_pkr });
        }} />
        <NumberField label="Price (PKR)" value={action.price_pkr} onChange={(price_pkr) => update({ ...action, price_pkr })} />
        <NumberField label="Discount (%)" value={action.discount_bps / 100} max={100} step={0.01}
          onChange={(value) => update({ ...action, discount_bps: Math.round(value * 100) })} />
      </>;
    case "buy_stock":
      return <>
        <SelectField label="Offer" options={names} value={action.product_id} onChange={(product_id) => update({ ...action, product_id })} />
        <NumberField label="Units to order" value={action.quantity} min={1} onChange={(quantity) => update({ ...action, quantity })} />
        <SelectField label="Supplier payment" value={action.payment} options={{ cash: "Cash", credit: "Credit" }}
          onChange={(payment) => update({ ...action, payment })} />
      </>;
    case "set_delivery":
      return <NumberField label="Cash-on-delivery share (%)" value={action.cod_bps / 100} max={100} step={0.01}
        onChange={(value) => update({ ...action, cod_bps: Math.round(value * 100) })} />;
    case "set_payment_terms":
      return <SelectField label="Payment terms" value={action.terms}
        options={{ advance: "Advance", milestone: "Milestone", net_15: "Net 15", net_30: "Net 30" }}
        onChange={(terms) => update({ ...action, terms })} />;
    case "allocate_capacity":
      return <>
        <NumberField label="Owner hours" value={action.owner_hours} max={blueprint.model === "service" ? blueprint.daily_capacity_hours : undefined}
          onChange={(owner_hours) => update({ ...action, owner_hours })} />
        <NumberField label="Contractor hours" value={action.contractor_hours} onChange={(contractor_hours) => update({ ...action, contractor_hours })} />
      </>;
    case "handle_return":
      return <SelectField label="Return response" value={action.response}
        options={{ refund: "Close return", replace: "Send replacement", retry_delivery: "Retry delivery" }}
        onChange={(response) => update({ ...action, response })} />;
    case "respond_to_event": {
      let options: Record<string, string> = { continue: "Keep advertising", pause_ads: "Pause advertising today" };
      if (["follow_up", "wait"].includes(action.option_id)) {
        options = { follow_up: "Follow up on payment (PKR 250)", wait: "Wait three days" };
      }
      if (["accept_revision", "limit_revision"].includes(action.option_id)) {
        options = { accept_revision: "Accept revision (2 hours)", limit_revision: "Limit revision (1 hour)" };
      }
      return <SelectField label="Market response" value={action.option_id}
        options={options}
        onChange={(option_id) => update({ ...action, option_id })} />;
    }
    case "client_work":
      return <>
        <SelectField label="Client response" value={action.response}
          options={{ accept: "Accept work", negotiate: "Negotiate scope and deadline", decline: "Decline work" }}
          onChange={(response) => update({
            ...action, response, proposed_scope: response === "negotiate" ? "reduced" : null,
            proposed_deadline: response === "negotiate" ? day : null,
          })} />
        {action.response === "negotiate" && <>
          <SelectField label="Proposed scope" value={action.proposed_scope ?? "reduced"}
            options={{ reduced: "Reduced scope", standard: "Standard scope" }}
            onChange={(proposed_scope) => update({ ...action, proposed_scope })} />
          <NumberField label="Delivery day" value={action.proposed_deadline ?? NaN} min={day} max={30}
            onChange={(proposed_deadline) => update({ ...action, proposed_deadline })} />
        </>}
      </>;
  }
}

export default function DecisionEditor({ blueprint, run, busy, save }: {
  blueprint: Blueprint; run: Api["RunState"]; busy: boolean; save: (action: Action) => Promise<void>;
}) {
  const { tr } = useLanguage();
  const [choices, setChoices] = useState<Api["RunChoices"]>();
  const [error, setError] = useState("");
  const advertising: Action = { kind: "set_marketing", channel: "paid_ads", spend_pkr: blueprint.marketing_cost_pkr };
  const [action, setAction] = useState<Action>(advertising);
  const [selection, setSelection] = useState("set_marketing");

  useEffect(() => {
    const controller = new AbortController();
    get<Api["RunChoices"]>(`/runs/${run.id}/choices`, controller.signal).then(setChoices).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not load available decisions.");
    });
    return () => controller.abort();
  }, [run.id]);

  const offer = (blueprint.model === "product" ? blueprint.products : blueprint.services)[0];
  const defaults: Action[] = [
    advertising, { kind: "set_price", offer_id: offer.id, price_pkr: offer.price_pkr, discount_bps: 0 },
  ];
  if (choices?.supplier_id) defaults.push({ kind: "buy_stock", product_id: offer.id, supplier_id: choices.supplier_id, payment: "cash", quantity: 1 });
  if (choices?.rider_id) defaults.push({ kind: "set_delivery", rider_id: choices.rider_id, cod_bps: 8000 });
  if (blueprint.model === "service") defaults.push(
    { kind: "set_payment_terms", terms: "milestone" },
    { kind: "allocate_capacity", owner_hours: blueprint.daily_capacity_hours, contractor_hours: 0 },
  );
  const entries = defaults.map((item) => ({ key: item.kind as string, label: decisionLabels[item.kind], action: item }));
  for (const opportunity of choices?.offers ?? []) {
    const first = opportunity.options[0];
    if (first) {
      entries.push({ key: opportunity.id, label: opportunity.title, action: first.action });
    }
  }
  return <form className="decision-editor" onSubmit={(event) => { event.preventDefault(); void save(action); }}>
    <SelectField label="Decision type" value={selection} options={Object.fromEntries(entries.map(({ key, label }) => [key, label]))}
      onChange={(key) => {
        const selected = entries.find((item) => item.key === key);
        if (selected) {
          setSelection(key);
          setAction(selected.action);
        }
    }} />
    {!choices && !error && <small role="status">{tr("Loading available decisions…")}</small>}
    {error && <p className="error-state" role="alert">{error}</p>}
    <fieldset disabled={busy}><legend>{tr("Day {day}", { day: run.day + 1 })}</legend>
      <div className="editor-fields"><DecisionFields action={action} update={setAction} blueprint={blueprint} day={run.day + 1} /></div>
    </fieldset>
    <div className="decision-editor-actions">
      <button type="submit" className="primary" disabled={busy}>{tr("Save decision")}</button>
      {action.kind === "set_marketing" && <button type="button" className="quiet-button" disabled={busy}
        onClick={() => setAction({ ...action, spend_pkr: Math.floor(blueprint.starting_capital_pkr / 12) })}>
        {tr("Try a high-spend strategy")}
      </button>}
    </div>
  </form>;
}
