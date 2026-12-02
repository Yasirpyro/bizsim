"use client";

import {
  ArrowDownLeft, ArrowDownRight, ArrowRight, ArrowUpRight, BookOpen, Box, ChevronRight,
  Clock3, Coins, Layers3, LayoutGrid, List, MapPin, Package, Play, RotateCcw,
  Settings2, Store, Wallet,
} from "lucide-react";
import dynamic from "next/dynamic";
import { type FormEvent, useEffect, useState } from "react";

import type { components } from "../../shared/api";

type Api = components["schemas"];
type Day = { run: Api["RunState"]; ledger: Api["LedgerLine"][] };
const totalDays = 30;
const demoSeed = 2026;
const currency = new Intl.NumberFormat("en-PK", { maximumFractionDigits: 0 });
const pkr = (value: number) => `PKR ${currency.format(value)}`;

const BusinessScene = dynamic(() => import("../scene/business-scene"), {
  ssr: false,
  loading: () => <div className="scene-loading" role="status">Loading the business floor…</div>,
});

type RoomName = "Business Floor" | "Ledger Room" | "Market Room" | "Mentor Office";
const rooms: { name: RoomName; color: string; description: string }[] = [
  { name: "Business Floor", color: "sand", description: "Stock shelves, packing station and courier pickup." },
  { name: "Ledger Room", color: "green", description: "Daily transactions and outstanding payments." },
  { name: "Market Room", color: "blue", description: "Customer demand and courier conditions." },
  { name: "Mentor Office", color: "lilac", description: "The Coach will use the ledger to explain outcomes." },
];

async function post<T>(path: string, payload: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.message ?? body?.detail?.[0]?.msg ?? "The simulation could not complete this action.");
  }
  return response.json();
}

async function openDemo(signal?: AbortSignal) {
  const analyzed = await post<Api["IdeaReady"] | Api["IdeaClarification"] | Api["IdeaUnsupported"]>(
    "/ideas/analyze", { idea: "Karachi Instagram clothing brand", locale: "en" } satisfies Api["IdeaRequest"], signal,
  );
  if (analyzed.status !== "ready" || analyzed.blueprint.model !== "product") {
    throw new Error("The clothing studio preset is unavailable.");
  }
  const saved = await post<Api["BlueprintSaved"]>("/blueprints", analyzed.blueprint, signal);
  const run = await post<Api["RunState"]>(
    "/runs", { blueprint_id: saved.id, seed: demoSeed, locale: "en" } satisfies Api["RunRequest"], signal,
  );
  return { blueprint: analyzed.blueprint, run };
}

export default function Workspace() {
  const [blueprint, setBlueprint] = useState<Api["ProductBlueprint"]>();
  const [history, setHistory] = useState<Day[]>([]);
  const [selected, selectDay] = useState<number>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"ledger" | "agents">("ledger");
  const [lite, setLite] = useState(false);
  const [room, setRoom] = useState<RoomName>();
  const [showDecision, setShowDecision] = useState(false);
  const [budget, setBudget] = useState("");
  const [decision, setDecision] = useState<Api["DecisionSaved"]>();

  useEffect(() => {
    const controller = new AbortController();
    openDemo(controller.signal).then(({ blueprint, run }) => {
      setBlueprint(blueprint);
      setHistory([{ run, ledger: [] }]);
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not start the demo.");
    }).finally(() => {
      if (!controller.signal.aborted) setBusy(false);
    });
    return () => controller.abort();
  }, []);

  const current = history.at(-1)?.run;
  const active = selected === undefined ? history.at(-1) : history[selected];
  const position = active?.run.position;
  const units = position?.model === "product" ? Object.values(position.stock).reduce((sum, count) => sum + count, 0) : undefined;
  const done = current?.day === totalDays;
  const nextDay = current ? Math.min(current.day + 1, totalDays) : 1;

  async function restart() {
    setBusy(true);
    setError("");
    try {
      const { blueprint, run } = await openDemo();
      setBlueprint(blueprint);
      setHistory([{ run, ledger: [] }]);
      selectDay(undefined);
      setDecision(undefined);
      setShowDecision(false);
      setBudget("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the demo.");
    } finally {
      setBusy(false);
    }
  }

  async function next() {
    if (!current || done) return;
    setBusy(true);
    setError("");
    try {
      const result = await post<Api["AdvanceResult"]>(
        `/runs/${current.id}/advance`, { expected_day: current.day } satisfies Api["AdvanceRequest"],
      );
      setHistory((days) => [...days, { run: result.run, ledger: result.ledger }]);
      selectDay(undefined);
      setDecision(undefined);
      setShowDecision(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not advance the day.");
    } finally {
      setBusy(false);
    }
  }

  async function saveDecision(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current || done || budget.trim() === "") return;
    setBusy(true);
    setError("");
    try {
      const saved = await post<Api["DecisionSaved"]>(`/runs/${current.id}/decisions`, {
        day: nextDay,
        action: { kind: "set_marketing", channel: "paid_ads", spend_pkr: Number(budget) },
      } satisfies Api["DecisionRequest"]);
      setDecision(saved);
      setShowDecision(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the decision.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#workspace">Skip to workspace</a>
      <aside className="sidebar" aria-label="Workspace navigation">
        <a className="brand" href="#workspace"><span className="brand-mark"><Layers3 size={22} /></span>BizSim<span className="brand-dot">.</span></a>
        <nav className="side-links">
          <a href="#workspace" aria-current="page"><LayoutGrid size={17} /> Workspace</a>
          <a href="#activity"><BookOpen size={17} /> Activity</a>
          <a href="#timeline"><Clock3 size={17} /> Timeline</a>
        </nav>
        <div className="sidebar-context">
          <span className="sidebar-icon"><Store size={16} /></span>
          <span><strong>Clothing studio</strong><small>Karachi demo</small></span>
        </div>
      </aside>
      <main id="workspace" tabIndex={-1}>
        <header className="topbar">
          <div className="breadcrumbs"><span>Workbench</span><ChevronRight size={13} /><strong>Simulation</strong></div>
          <div className="topbar-right">
            <span className="day-badge"><Clock3 size={14} /> Day {current?.day ?? "–"} of {totalDays}</span>
            <button type="button" className="icon-button" disabled={busy} onClick={restart} aria-label="Restart demo" title="Restart demo"><RotateCcw size={16} /></button>
          </div>
        </header>
        <div className="workspace-content">
          <div className="workspace-heading">
            <div>
              <h1>{blueprint?.name ?? "Karachi Clothing Studio"}</h1>
              <p><MapPin size={15} /> {blueprint?.location ?? "Karachi, Pakistan"} <span aria-hidden="true">·</span> Product business</p>
            </div>
            <button type="button" className="primary next-button" disabled={busy || done || !current} onClick={next}>
              <Play size={16} fill="currentColor" />
              {done ? "Run complete" : busy ? "Working…" : `Simulate day ${nextDay}`}
              <ArrowRight className="next-arrow" size={17} />
            </button>
          </div>
          {error && <div className="error-state" role="alert">{error}{!current && <button className="quiet-button" type="button" onClick={restart} disabled={busy}>Retry</button>}</div>}
          <section className="metrics" aria-label="Run balances">
            <Metric icon={<Wallet size={17} />} label="Cash on hand" value={position && pkr(position.cash_pkr)} detail="Available balance" color="green" />
            <Metric icon={<ArrowUpRight size={17} />} label="Revenue" value={position && pkr(position.revenue_pkr)} detail="Total recognised sales" color="blue" />
            <Metric icon={<Package size={17} />} label="Inventory" value={units === undefined ? undefined : `${currency.format(units)} units`} detail="Stock on hand" color="sand" />
            <Metric icon={<Coins size={17} />} label="Receivables" value={position && pkr(position.receivables_pkr)} detail="Awaiting courier payout" color="lilac" />
          </section>
          <div className="work-grid">
            <section className="panel scene-panel" aria-labelledby="scene-title">
              <div className="panel-heading">
                <div><h2 id="scene-title">Business cutaway</h2><p>Explore the four workspaces in your studio.</p></div>
                <button type="button" className="quiet-button view-button" onClick={() => setLite(!lite)} aria-pressed={lite}>
                  {lite ? <Box size={15} /> : <Layers3 size={15} />}{lite ? "3D view" : "Lite view"}
                </button>
              </div>
              <div className="scene-frame">
                {lite ? <LiteRooms units={units} position={position} /> :
                  <BusinessScene units={units ?? 0} room={room} fallback={<LiteRooms units={units} position={position} />} />}
                <div className="scene-caption"><span />{lite ? "Floor plan" : room ?? "Studio overview"}</div>
              </div>
              <div className="room-legend" aria-label="Select workspace">
                {rooms.map((item) => (
                  <button className={room === item.name ? "room selected" : "room"} key={item.name} type="button"
                    aria-pressed={room === item.name} onClick={() => setRoom(room === item.name ? undefined : item.name)}>
                    <span className={`room-dot ${item.color}`} />{item.name}
                  </button>
                ))}
              </div>
              {room && <p className="room-description">{rooms.find((item) => item.name === room)?.description}</p>}
            </section>
            <section className="panel activity-panel" id="activity" aria-labelledby="activity-title">
              <div className="panel-heading">
                <div><h2 id="activity-title">Activity</h2><p>{active ? `Day ${active.run.day} · Recorded transactions` : "Loading run activity…"}</p></div>
                <span className="heading-icon"><List size={18} /></span>
              </div>
              <div className="activity-tabs" role="group" aria-label="Activity view">
                <button type="button" aria-pressed={tab === "ledger"} onClick={() => setTab("ledger")}>Ledger</button>
                <button type="button" aria-pressed={tab === "agents"} onClick={() => setTab("agents")}>Agent log</button>
              </div>
              {tab === "ledger" ? <>
                <ul className="ledger-entries">
                  {(active?.ledger ?? []).map((line) => <LedgerEntry key={line.id} line={line} />)}
                  {active && !active.ledger.length && <li className="empty-state"><BookOpen size={24} /><strong>No transactions yet</strong><span>Simulate day 1 to record the first entries.</span></li>}
                </ul>
                {position && <div className="ledger-footer"><span>Net profit to date</span><strong className={position.net_profit_pkr < 0 ? "negative" : ""}>{pkr(position.net_profit_pkr)}</strong></div>}
              </> : <div className="empty-state agent-empty"><List size={24} /><strong>No agent calls recorded</strong><span>This run uses scripted market events.</span></div>}
            </section>
            <section className="panel timeline-panel" id="timeline" aria-labelledby="timeline-title">
              <div className="panel-heading">
                <div><h2 id="timeline-title">Run timeline</h2><p>{current ? `${current.day} of ${totalDays} days simulated` : "Waiting for the run to start"}</p></div>
                <button type="button" className="quiet-button" aria-expanded={showDecision} disabled={!current || busy || done}
                  onClick={() => { setShowDecision(!showDecision); if (!budget) setBudget(String(blueprint?.marketing_cost_pkr ?? 0)); }}>
                  <Settings2 size={15} /> Decision
                </button>
              </div>
              <div className="day-track" aria-label="Day snapshots">
                {Array.from({ length: totalDays }, (_, index) => {
                  const day = index + 1;
                  const completed = day <= (current?.day ?? 0);
                  return <button key={day} type="button" title={`Day ${day}`} aria-label={`Day ${day}`} disabled={!completed}
                    aria-pressed={completed && active?.run.day === day}
                    className={completed ? "day-segment complete" : "day-segment"} onClick={() => selectDay(day)} />;
                })}
              </div>
              <div className="track-labels" aria-hidden="true"><span>Day 1</span><span>Day 10</span><span>Day 20</span><span>Day 30</span></div>
              {decision?.action.kind === "set_marketing" && <p className="decision-status" role="status">Day {decision.day} paid ads budget saved · {pkr(decision.action.spend_pkr)}</p>}
              {showDecision && <form className="decision-form" onSubmit={saveDecision}>
                <label htmlFor="ad-budget">Daily paid ads budget (PKR)</label>
                <div><input id="ad-budget" type="number" min="0" step="1" required value={budget} onChange={(event) => setBudget(event.target.value)} />
                  <button type="submit" className="primary" disabled={busy}>Save decision</button></div>
              </form>}
            </section>
          </div>
        </div>
      </main>
    </div>
  );
}

function Metric({ icon, label, value, detail, color }: {
  icon: React.ReactNode; label: string; value?: string; detail: string; color: string;
}) {
  return <div className="metric">
    <div className="metric-label"><span className={`metric-icon ${color}`}>{icon}</span>{label}</div>
    <strong>{value ?? "—"}</strong><small>{detail}</small>
  </div>;
}

function LedgerEntry({ line }: { line: Api["LedgerLine"] }) {
  const cash = line.cash_change_pkr;
  const accrual = !cash && line.revenue_change_pkr;
  return <li className="ledger-row">
    <span className={`ledger-icon ${cash < 0 ? "sand" : "green"}`}>{cash > 0 ? <ArrowDownLeft size={15} /> : cash < 0 ? <ArrowUpRight size={15} /> : <ArrowDownRight size={15} />}</span>
    <span className="ledger-title"><strong>{line.description}</strong><small>{cash ? "Cash movement" : accrual ? "Accrued revenue" : "Recorded event"}</small></span>
    <span className={cash < 0 ? "cash-change negative" : "cash-change"}>
      {cash ? `${cash < 0 ? "−" : "+"}${pkr(Math.abs(cash))}` : accrual ? pkr(accrual) : "—"}
    </span>
  </li>;
}

function LiteRooms({ units, position }: { units?: number; position?: Api["RunState"]["position"] }) {
  const content = [units === undefined ? "Reading stock…" : `${units} units in stock`, position ? pkr(position.cash_pkr) : "Reading the ledger…", "Scripted market events", "No agent calls recorded"];
  return <div className="lite-rooms" aria-label="Studio floor plan">
    {rooms.map((entry, index) => <div key={entry.name}><span className={`room-dot ${entry.color}`} /><strong>{entry.name}</strong><small>{content[index]}</small></div>)}
  </div>;
}
