"use client";

import { ArrowRight } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { AssumptionFields, requiredAssumptions } from "./assumption-fields";
import { useLanguage } from "./language";
import { type Api, post } from "./simulation-api";
import "./editor.css";

export type Blueprint = Api["ProductBlueprint"] | Api["ServiceBlueprint"];

const costLabels: Record<string, string> = {
  tools_software: "Tools and software",
  internet_power: "Internet and backup power",
  studio: "Studio",
  packing: "Packing",
};

export function NumberField({ label, value, onChange, min = 0, max, step = 1, assumption }: {
  label: string; value: number; onChange: (value: number) => void;
  min?: number; max?: number; step?: number; assumption?: string;
}) {
  const { tr } = useLanguage();
  return <label>{tr(label)}
    <input type="number" required min={min} max={max} step={step} value={Number.isNaN(value) ? "" : value}
      onChange={(event) => onChange(event.target.valueAsNumber)} />
    {assumption && <small>{tr("Simulated assumption")} · {tr(assumption)}</small>}
  </label>;
}

function TextField({ label, value, onChange }: {
  label: string; value: string; onChange: (value: string) => void;
}) {
  const { tr } = useLanguage();
  return <label>{tr(label)}<input required value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

export default function BlueprintEditor({ initial, onStart, focusOnMount = false }: {
  initial: Blueprint; onStart: (saved: Api["BlueprintSaved"]) => void; focusOnMount?: boolean;
}) {
  const { tr } = useLanguage();
  const heading = useRef<HTMLHeadingElement>(null);
  const [draft, setDraft] = useState(initial);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [approval, setApproval] = useState("");
  const custom = draft.assumptions.some((item) => item.field === "business_profile");
  const assumptionItems = draft.assumption_items ?? [];
  const required = custom ? requiredAssumptions(assumptionItems, draft.model) : [];
  const confirmation = JSON.stringify(required.map((key) =>
    [key, assumptionItems.find((item) => item.key === key)?.value]));
  const approved = approval === confirmation;
  const assumption = (field: string) => draft.assumptions.find((item) => item.field === field)?.source_type ?? "assumption";
  const editableAssumption = (key: string) => draft.assumption_items?.find((item) => item.key === key);
  const ownerDraw = editableAssumption("owner_draw_pkr");
  const platformFee = editableAssumption("platform_fee_bps");

  useEffect(() => {
    if (focusOnMount) heading.current?.focus();
  }, [focusOnMount]);
  function updateAssumption(key: string, value: number) {
    return draft.assumption_items?.map((item) => item.key === key ? { ...item, value, source: "user" as const } : item);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (custom && !approved) throw new Error("Confirm your price, expected volume, and three highest costs first.");
      const payload = custom ? {
        ...draft,
        assumption_items: assumptionItems.map((item) => required.includes(item.key)
          ? { ...item, confirmed: approved } : item),
      } : draft;
      onStart(await post<Api["BlueprintSaved"]>("/blueprints", payload));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the blueprint.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="blueprint-editor panel" aria-label={tr("Starting blueprint")}>
    <div className="panel-heading"><div><h2 ref={heading} tabIndex={focusOnMount ? -1 : undefined}>{tr("Starting blueprint")}</h2><p>{draft.name}</p></div></div>
    <form className="editor-form" onSubmit={save}>
      <fieldset disabled={busy}>
        <legend>{tr("Business details")}</legend>
        <div className="editor-fields">
          <TextField label="Business name" value={draft.name} onChange={(name) => setDraft({ ...draft, name })} />
          <TextField label="Location" value={draft.location} onChange={(location) => setDraft({ ...draft, location })} />
          <TextField label="Target customers" value={draft.target_customers} onChange={(target_customers) => setDraft({ ...draft, target_customers })} />
          <TextField label="Description" value={draft.description} onChange={(description) => setDraft({ ...draft, description })} />
          {custom ? <TextField label="Offer name" value={draft.model === "product" ? draft.products[0].name : draft.services[0].name}
            onChange={(name) => setDraft(draft.model === "product"
              ? { ...draft, products: [{ ...draft.products[0], name }, ...draft.products.slice(1)] }
              : { ...draft, services: [{ ...draft.services[0], name }, ...draft.services.slice(1)] })} /> : <>
            <NumberField label="Starting capital (PKR)" value={draft.starting_capital_pkr} assumption={assumption("starting_capital_pkr")}
              onChange={(starting_capital_pkr) => setDraft({ ...draft, starting_capital_pkr })} />
            <NumberField label="Daily advertising (PKR)" value={draft.marketing_cost_pkr} assumption={assumption("marketing_cost_pkr")}
              onChange={(marketing_cost_pkr) => setDraft({ ...draft, marketing_cost_pkr })} />
          </>}
        </div>
      </fieldset>
      {custom ? <AssumptionFields items={assumptionItems} model={draft.model} required={required} checked={approved} disabled={busy}
        onConfirm={(checked) => setApproval(checked ? confirmation : "")}
        onChange={(key, value) => setDraft({
          ...draft,
          assumption_items: assumptionItems.map((item) => item.key === key ? {
            ...item, value, source: "user", confirmed: !required.includes(key) && Number.isFinite(value),
          } : item),
        })} /> : <>
      <fieldset disabled={busy}>
        <legend>{tr("Operating costs (PKR)")}</legend>
        <div className="editor-fields">
          <NumberField label="Monthly owner draw (PKR)" value={ownerDraw?.value ?? draft.owner_draw_pkr ?? 40_000}
            min={ownerDraw?.low} max={ownerDraw?.high} assumption={ownerDraw?.source === "user" ? undefined : "assumption"}
            onChange={(owner_draw_pkr) => setDraft({
              ...draft,
              owner_draw_pkr,
              assumption_items: updateAssumption("owner_draw_pkr", owner_draw_pkr),
            })} />
          {Object.entries(draft.operating_costs_pkr).map(([name, amount]) => {
            const item = editableAssumption(name);
            return <NumberField key={name} label={costLabels[name] ?? name} value={item?.value ?? amount}
              min={item?.low} max={item?.high} assumption={item?.source === "user" ? undefined : assumption("operating_costs_pkr")}
              onChange={(value) => setDraft({
                ...draft,
                operating_costs_pkr: { ...draft.operating_costs_pkr, [name]: value },
                assumption_items: updateAssumption(name, value),
              })} />;
          })}
        </div>
      </fieldset>
      {draft.model === "product" ? <>
        {draft.products.map((offer, index) => {
          const edit = (update: Partial<Api["Offer"]>) => setDraft({ ...draft, products: draft.products.map((item, i) => i === index ? { ...item, ...update } : item) });
          return <fieldset key={offer.id} disabled={busy}>
            <legend>{tr("Product")} · {offer.name}</legend>
            <div className="editor-fields">
              <TextField label="Product name" value={offer.name} onChange={(name) => edit({ name })} />
              <NumberField label="Price (PKR)" value={offer.price_pkr} assumption={assumption("products")} onChange={(price_pkr) => edit({ price_pkr })} />
              <NumberField label="Unit cost (PKR)" value={offer.unit_cost_pkr} assumption={assumption("products")} onChange={(unit_cost_pkr) => edit({ unit_cost_pkr })} />
              <NumberField label="Opening stock" value={draft.initial_stock[offer.id] ?? 0} assumption={assumption("initial_stock")}
                onChange={(quantity) => setDraft({ ...draft, initial_stock: { ...draft.initial_stock, [offer.id]: quantity } })} />
            </div>
          </fieldset>;
        })}
        <NumberField label="Courier charge per order (PKR)" value={draft.delivery_cost_pkr} assumption={assumption("delivery_cost_pkr")}
          onChange={(delivery_cost_pkr) => setDraft({ ...draft, delivery_cost_pkr })} />
      </> : <>
        {draft.services.map((offer, index) => {
          const edit = (update: Partial<Api["ServiceOffer"]>) => setDraft({ ...draft, services: draft.services.map((item, i) => i === index ? { ...item, ...update } : item) });
          return <fieldset key={offer.id} disabled={busy}>
            <legend>{tr("Service")} · {offer.name}</legend>
            <div className="editor-fields">
              <TextField label="Service name" value={offer.name} onChange={(name) => edit({ name })} />
              <label>{tr("Pricing model")}<select value={offer.pricing} onChange={(event) => edit({ pricing: event.target.value === "hourly" ? "hourly" : "fixed" })}>
                <option value="fixed">{tr("Fixed project")}</option><option value="hourly">{tr("Hourly")}</option>
              </select></label>
              <NumberField label="Price (PKR)" value={offer.price_pkr} assumption={assumption("services")} onChange={(price_pkr) => edit({ price_pkr })} />
              <NumberField label="Unit cost (PKR)" value={offer.unit_cost_pkr} assumption={assumption("services")} onChange={(unit_cost_pkr) => edit({ unit_cost_pkr })} />
              <NumberField label="Hours per project" min={1} value={offer.hours_per_unit} assumption={assumption("services")} onChange={(hours_per_unit) => edit({ hours_per_unit })} />
            </div>
          </fieldset>;
        })}
        <div className="editor-fields">
          <NumberField label="Daily capacity (hours)" value={draft.daily_capacity_hours} assumption={assumption("daily_capacity_hours")}
            onChange={(daily_capacity_hours) => setDraft({ ...draft, daily_capacity_hours })} />
          <NumberField label="Platform fee (%)" value={(platformFee?.value ?? draft.platform_fee_bps) / 100}
            min={(platformFee?.low ?? 0) / 100} max={(platformFee?.high ?? 2000) / 100} step={0.01}
            assumption={platformFee?.source === "user" ? undefined : assumption("platform_fee_bps")}
            onChange={(value) => {
              const platform_fee_bps = Math.round(value * 100);
              setDraft({
                ...draft, platform_fee_bps,
                assumption_items: updateAssumption("platform_fee_bps", platform_fee_bps),
              });
            }} />
        </div>
      </>}
      </>}
      {error && <div role="alert" className="error-state">{tr(error)}</div>}
      <button type="submit" className="primary" disabled={busy}>{tr(busy ? "Saving…" : "Start simulation")} <ArrowRight size={16} /></button>
    </form>
  </section>;
}
