import { ArrowRight, MessageSquare } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useLanguage } from "./language";
import { type Api, pkr } from "./simulation-api";
import "./market-decision.css";

export const cardCharacters: Record<Api["DecisionCard"]["character"], string> = {
  supplier: "Supplier",
  client: "Client",
  customer: "Customer",
  landlord: "Landlord",
};

export function previewCash(amount: number) {
  return `${amount < 0 ? "−" : amount > 0 ? "+" : ""}${pkr(Math.abs(amount))}`;
}

export default function MarketDecision({ card, busy, save }: {
  card: Api["DecisionCard"];
  busy: boolean;
  save: (optionId: string) => Promise<void>;
}) {
  const { tr } = useLanguage();
  const heading = useRef<HTMLHeadingElement>(null);
  const [optionId, selectOption] = useState("");

  useEffect(() => {
    heading.current?.focus();
  }, []);

  return <section className="panel market-decision" aria-labelledby="market-decision-title">
    <div className="market-decision-title">
      <span className="heading-icon"><MessageSquare size={17} aria-hidden="true" /></span>
      <h2 id="market-decision-title" ref={heading} tabIndex={-1}>
        {tr("{character} · Day {day}", { character: tr(cardCharacters[card.character]), day: card.day })}
      </h2>
    </div>
    <blockquote dir="auto">{tr(card.dialogue)}</blockquote>
    <p className="market-decision-status">{tr("Run paused until you choose an option.")}</p>
    <form onSubmit={(event) => { event.preventDefault(); if (optionId) void save(optionId); }}>
      <fieldset className="market-options" disabled={busy}>
        <legend>{tr("Options and 7-day cash impact")}</legend>
        {card.options.map((option) => <label key={option.id} className="market-option">
          <input type="radio" name="market-option" value={option.id} checked={optionId === option.id}
            onChange={() => selectOption(option.id)} />
          <span className="market-option-name">
            <span dir="auto">{tr(option.label)}</span>
            {option.id === card.default_option_id && <small>{tr("Auto-play default")}</small>}
          </span>
          <bdi className="market-option-cash">{previewCash(option.preview.cash_impact_pkr)}</bdi>
        </label>)}
      </fieldset>
      <button className="primary" type="submit" disabled={busy || !optionId}>
        {tr(busy ? "Saving…" : "Save choice")}<ArrowRight className="next-arrow" size={15} aria-hidden="true" />
      </button>
    </form>
  </section>;
}
