"use client";

import {
  ArrowDownLeft, ArrowDownRight, ArrowRight, ArrowUpRight, BookOpen, Box, Check, ChevronRight,
  Clock3, Coins, GitBranch, Layers3, LayoutGrid, List, MapPin, MessageSquare, Package, Pause, Play, RotateCcw,
  Settings2, Store, Wallet,
} from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Brand } from "./brand";
import DecisionEditor, { type Action, decisionLabels } from "./decision-editor";
import { LanguageToggle, readLocale, useLanguage } from "./language";
import MarketDecision, { cardCharacters } from "./market-decision";
import RunReview from "./run-review";
import { type Api, get, pkr, post, RequestError } from "./simulation-api";
import { eventOwner, eventRoom, streamEventNames, type SceneEvent } from "../scene/stream-events";

type Blueprint = Api["ProductBlueprint"] | Api["ServiceBlueprint"];
type Day = Pick<Api["AdvanceResult"], "run" | "ledger" | "decision_records"> & { decisions?: Api["DecisionSaved"][] };
const totalDays = 30;
const coachCheckpoints = new Set([7, 14, 21, 30]);
const demoSeed = 2026;
const currency = new Intl.NumberFormat("en-PK", { maximumFractionDigits: 0 });

const BusinessScene = dynamic(() => import("../scene/business-scene"), {
  ssr: false,
  loading: () => <div className="scene-loading" role="status">Loading the business floor…</div>,
});

type RoomName = "Business Floor" | "Ledger Room" | "Market Room" | "Mentor Office";
const rooms: { name: RoomName; color: string; description: string }[] = [
  { name: "Business Floor", color: "sand", description: "Stock shelves, packing station and courier pickup." },
  { name: "Ledger Room", color: "amber", description: "Daily transactions and outstanding payments." },
  { name: "Market Room", color: "blue", description: "Customer demand and courier conditions." },
  { name: "Mentor Office", color: "lilac", description: "The Coach will use the ledger to explain outcomes." },
];

function workspaceSessionKey(parameters: URLSearchParams) {
  if (parameters.has("source")) return "bizsim-run:idea";
  return parameters.get("demo") === "service" ? "bizsim-run:service" : "bizsim-run:product";
}

async function openDemo(signal?: AbortSignal, restart = false): Promise<Api["RunSession"]> {
  const locale = readLocale();
  const parameters = new URLSearchParams(window.location.search);
  const sessionKey = workspaceSessionKey(parameters);
  const storedRun = restart ? null : sessionStorage.getItem(sessionKey);
  if (storedRun) {
    try {
      return await get<Api["RunSession"]>(`/runs/${encodeURIComponent(storedRun)}/session`, signal);
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 404) throw error;
    }
  }
  const idea = parameters.get("demo") === "service" ? "Freelance design studio" : "Karachi Instagram clothing brand";
  const savedIdea = parameters.has("source") ? sessionStorage.getItem("bizsim-blueprint") : null;
  let blueprint: Blueprint;
  if (savedIdea) {
    blueprint = JSON.parse(savedIdea);
  } else {
    const analyzed = await post<Api["IdeaReady"] | Api["IdeaClarification"] | Api["IdeaUnsupported"]>(
      "/ideas/analyze", { idea, locale } satisfies Api["IdeaRequest"], signal,
    );
    if (analyzed.status !== "ready") throw new Error("The studio preset is unavailable.");
    blueprint = analyzed.blueprint;
  }
  const savedId = savedIdea ? sessionStorage.getItem("bizsim-blueprint-id") : null;
  function create(blueprintId: string) {
    return post<Api["RunState"]>("/runs", { blueprint_id: blueprintId, seed: demoSeed, locale } satisfies Api["RunRequest"], signal);
  }
  let run: Api["RunState"] | undefined;
  if (savedId) {
    try {
      run = await create(savedId);
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 404) throw error;
    }
  }
  if (!run) {
    const saved = await post<Api["BlueprintSaved"]>("/blueprints", blueprint, signal);
    if (savedIdea) sessionStorage.setItem("bizsim-blueprint-id", saved.id);
    blueprint = saved.blueprint;
    run = await create(saved.id);
  }
  sessionStorage.setItem(sessionKey, run.id);
  return { blueprint, days: [{ run, ledger: [], decisions: [] }], pending_decisions: [] };
}

export default function Workspace() {
  const { tr } = useLanguage();
  const [blueprint, setBlueprint] = useState<Blueprint>();
  const [history, setHistory] = useState<Day[]>([]);
  const [selected, selectDay] = useState<number>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"ledger" | "agents">("ledger");
  const [lite, setLite] = useState(false);
  const [autoplay, setAutoplay] = useState(false);
  const [autoDefault, setAutoDefault] = useState(false);
  const [tour, setTour] = useState(false);
  const [room, setRoom] = useState<RoomName>();
  const [showDecision, setShowDecision] = useState(false);
  const [pending, setPending] = useState<Api["DecisionSaved"][]>([]);
  const [pendingCard, setPendingCard] = useState<Api["DecisionCard"] | null>(null);
  const [savedChoice, setSavedChoice] = useState<{ label: string; day: number }>();
  const [activity, setActivity] = useState<SceneEvent[]>([]);
  const [sceneIndex, setSceneIndex] = useState(0);
  const nextButton = useRef<HTMLButtonElement>(null);
  const cardRequestVersion = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    openDemo(controller.signal).then(({ blueprint, days, pending_decisions, pending_card }) => {
      setBlueprint(blueprint);
      setHistory(days);
      setPending(pending_decisions);
      setPendingCard(pending_card ?? null);
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not start the demo.");
    }).finally(() => {
      if (!controller.signal.aborted) setBusy(false);
    });
    return () => controller.abort();
  }, []);

  const current = history.at(-1)?.run;
  const runId = current?.id;
  const refreshPendingCard = useEffectEvent((event: Api["DecisionRequired"], signal: AbortSignal) => {
    if (busy || event.run_id !== runId || event.day !== (current?.day ?? -1) + 1) return;
    // The stream replays history; a required card may already have an answer from another workspace.
    const version = ++cardRequestVersion.current;
    void get<Api["RunChoices"]>(`/runs/${event.run_id}/choices`, signal).then((result) => {
      if (version !== cardRequestVersion.current || signal.aborted) return;
      setPendingCard(result.pending_card ?? null);
      if (result.pending_card && !autoDefault) setAutoplay(false);
    }).catch(() => {
      // The next advance also reads the authoritative outstanding card.
    });
  });
  useEffect(() => {
    if (!runId) return;
    const controller = new AbortController();
    const stream = new EventSource(`/api/runs/${runId}/stream`);
    for (const name of streamEventNames) {
      stream.addEventListener(name, (message: MessageEvent<string>) => {
        if (!message.data) return;
        const event: SceneEvent = JSON.parse(message.data);
        setActivity((events) => events.some((entry) => entry.id === event.id)
          ? events : [...events, event].sort((left, right) => left.id - right.id));
        if (event.type === "engine_applied") {
          setHistory((days) => days.length === event.day ? [...days, { run: event.run, ledger: event.ledger }] : days);
        }
        if (event.type === "decision_required") refreshPendingCard(event, controller.signal);
        if (event.type === "decision_applied") {
          cardRequestVersion.current += 1;
          setPendingCard((card) => card?.id === event.decision.card_id ? null : card);
        }
      });
    }
    return () => { controller.abort(); stream.close(); };
  }, [runId]);
  useEffect(() => {
    if (savedChoice && !busy) nextButton.current?.focus();
  }, [savedChoice, busy]);
  useEffect(() => {
    if (sceneIndex >= activity.length - 1) return;
    const timer = window.setTimeout(() => setSceneIndex((index) => index + 1), 850);
    return () => window.clearTimeout(timer);
  }, [activity.length, sceneIndex]);
  const active = selected === undefined ? history.at(-1) : history[selected];
  const position = active?.run.position;
  const units = position?.model === "product" ? Object.values(position.stock).reduce((sum, count) => sum + count, 0) : undefined;
  const service = blueprint?.model === "service";
  const done = current?.day === totalDays;
  const nextDay = current ? Math.min(current.day + 1, totalDays) : 1;
  const activeCard = pendingCard?.day === nextDay && !done ? pendingCard : null;
  const visibleActivity = activity.filter((event) => selected === undefined || event.day === selected);
  const latestActivity = visibleActivity.at(-1);
  const sceneEvent = selected === undefined ? activity[sceneIndex] : latestActivity;
  const completedDecisions = history.flatMap((day) => day.decisions ?? []);
  const cards = new Map<string, Api["DecisionCard"]>();
  const cardRecords = new Map(history.flatMap((day) => day.decision_records ?? []).map((record) => [record.card_id, record]));
  for (const event of activity) {
    if (event.type === "decision_required") cards.set(event.card.id, event.card);
    if (event.type === "decision_applied" && event.day <= (current?.day ?? 0)) {
      cardRecords.set(event.decision.card_id, event.decision);
    }
  }
  const completedCards = [...cardRecords.values()].sort((first, second) => first.day - second.day);
  const markedDays = new Set(completedCards.map((record) => record.day));
  const selectedCards = completedCards.filter((record) => record.day === selected);
  const coachMessages = new Set(visibleActivity.flatMap((event) => event.type === "agent_message"
    && event.agent === "coach" && event.day === active?.run.day ? [event.call_id] : []));
  const completedCoachTools = visibleActivity.filter((event): event is Api["ToolCalled"] => event.type === "tool_called"
    && event.agent === "coach" && coachMessages.has(event.call_id));
  const completedReviews = new Set(completedCoachTools.filter((event) => event.tool === "get_decision_result").map((event) => event.call_id));
  const reviewing = active && active.run.day === current?.day && (
    (coachCheckpoints.has(active.run.day) && !completedCoachTools.some((event) => event.tool === "get_day_summary"))
    || completedCards.filter((record) => record.day === active.run.day).length > completedReviews.size
  );

  function inspectRoom(nextRoom: RoomName) {
    setTour(false);
    setRoom(room === nextRoom ? undefined : nextRoom);
  }

  async function restart() {
    cardRequestVersion.current += 1;
    setAutoplay(false);
    setBusy(true);
    setError("");
    try {
      const { blueprint, days, pending_card } = await openDemo(undefined, true);
      setBlueprint(blueprint);
      setHistory(days);
      selectDay(undefined);
      setPending([]);
      setPendingCard(pending_card ?? null);
      setSavedChoice(undefined);
      setActivity([]);
      setSceneIndex(0);
      setShowDecision(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the demo.");
    } finally {
      setBusy(false);
    }
  }

  async function next(useDefault = false) {
    if (!current || done || busy || (activeCard && !useDefault)) return;
    cardRequestVersion.current += 1;
    setBusy(true);
    setError("");
    try {
      const result = await post<Api["AdvanceResult"]>(
        `/runs/${current.id}/advance`, { expected_day: current.day, auto_default: useDefault } satisfies Api["AdvanceRequest"],
      );
      setPendingCard(result.pending_card ?? null);
      if (result.run.day === current.day) {
        setAutoplay(false);
        selectDay(undefined);
        setShowDecision(false);
        return;
      }
      setHistory((days) => {
        const updated = { run: result.run, ledger: result.ledger, decisions: result.decisions, decision_records: result.decision_records };
        if (days.length === result.run.day) return [...days, updated];
        return days.map((item) => item.run.day === result.run.day ? updated : item);
      });
      selectDay(undefined);
      setPending([]);
      setSavedChoice(undefined);
      setShowDecision(false);
    } catch (reason) {
      setAutoplay(false);
      setError(reason instanceof Error ? reason.message : "Could not advance the day.");
    } finally {
      setBusy(false);
    }
  }

  const advanceOnTimer = useEffectEvent(() => next(autoDefault));
  useEffect(() => {
    if (!autoplay || busy || done || !current || showDecision || (activeCard && !autoDefault)) return;
    const timer = window.setTimeout(() => { void advanceOnTimer(); }, 2400);
    return () => window.clearTimeout(timer);
  }, [activeCard, autoDefault, autoplay, busy, current, done, showDecision]);

  async function saveCard(optionId: string) {
    if (!current || !activeCard || busy) return;
    cardRequestVersion.current += 1;
    setBusy(true);
    setAutoplay(false);
    setError("");
    try {
      const answer = await post<Api["DecisionRecord"]>(`/runs/${current.id}/cards/answer`, {
        card_id: activeCard.id,
        option_id: optionId,
      } satisfies Api["CardAnswer"]);
      const option = activeCard.options.find((item) => item.id === answer.option_id);
      setSavedChoice({ label: option?.label ?? answer.option_id, day: answer.day });
      setPendingCard(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the choice.");
      if (reason instanceof RequestError && reason.status === 409) {
        const choices = await get<Api["RunChoices"]>(`/runs/${current.id}/choices`).catch(() => undefined);
        if (choices) setPendingCard(choices.pending_card ?? null);
      }
    } finally {
      setBusy(false);
    }
  }

  async function saveDecision(action: Action) {
    if (!current || done || busy) return;
    setBusy(true);
    setError("");
    try {
      const saved = await post<Api["DecisionSaved"]>(`/runs/${current.id}/decisions`, {
        day: nextDay,
        action,
      } satisfies Api["DecisionRequest"]);
      setPending((previous) => [...previous.filter((decision) => decision.id !== saved.id), saved]);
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
        <Link className="brand" href="/" aria-label="BizSim home"><Brand /></Link>
        <nav className="side-links">
          <a href="#workspace" aria-current="page"><LayoutGrid size={17} /> {tr("Workspace")}</a>
          <a href="#activity"><BookOpen size={17} /> {tr("Activity")}</a>
          <a href="#timeline"><Clock3 size={17} /> {tr("Timeline")}</a>
          <a href="#review"><GitBranch size={17} /> {tr("Review")}</a>
        </nav>
        <div className="sidebar-context">
          <span className="sidebar-icon"><Store size={16} /></span>
          <span><strong>{tr(service ? "Design studio" : "Clothing studio")}</strong><small>{tr("Business simulation")}</small></span>
        </div>
      </aside>
      <main id="workspace" tabIndex={-1}>
        <header className="topbar">
          <div className="breadcrumbs"><span>{tr("Workbench")}</span><ChevronRight size={13} /><strong>{tr("Simulation")}</strong></div>
          <div className="topbar-right">
            <span className="day-badge"><Clock3 size={14} /> {tr("Day {day} of {total}", { day: current?.day ?? "–", total: totalDays })}</span>
            <LanguageToggle />
            <button type="button" className="icon-button" disabled={busy} onClick={restart} aria-label="Restart demo" title="Restart demo"><RotateCcw size={16} /></button>
          </div>
        </header>
        <div className="workspace-content">
          <div className="workspace-heading">
            <div>
              <h1>{tr(blueprint?.name ?? "Karachi Clothing Studio")}</h1>
              <p><MapPin size={15} /> {tr(blueprint?.location ?? "Karachi, Pakistan")} <span aria-hidden="true">·</span> {tr(service ? "Service business" : "Product business")}</p>
            </div>
            <div className="run-controls">
              <div className="run-actions">
                <button type="button" className="quiet-button" aria-pressed={autoplay && !done}
                  disabled={done || !current || Boolean(activeCard && !autoDefault && !autoplay)}
                  onClick={() => { setAutoplay(!autoplay); if (!autoplay) setTour(true); selectDay(undefined); }}>
                  {autoplay && !done ? <Pause size={15} /> : <Play size={15} />}
                  {tr(autoplay && !done ? "Pause run" : "Run live")}
                </button>
                <button ref={nextButton} type="button" className="primary next-button" disabled={busy || done || !current || Boolean(activeCard)}
                  onClick={() => void next()}>
                  {tr(done ? "Run complete" : busy ? "Working…" : activeCard ? "Choose an option" : "Simulate day {day}", { day: nextDay })}
                  <ArrowRight className="next-arrow" size={17} />
                </button>
              </div>
              <label className="autoplay-defaults">
                <input type="checkbox" checked={autoDefault} disabled={done || !current}
                  onChange={(event) => setAutoDefault(event.currentTarget.checked)} />
                {tr("Auto-play with defaults")}
              </label>
            </div>
          </div>
          {error && <div className="error-state" role="alert">{tr(error)}{!current && <button className="quiet-button" type="button" onClick={restart} disabled={busy}>Retry</button>}</div>}
          {activeCard && <MarketDecision key={activeCard.id} card={activeCard} busy={busy} save={saveCard} />}
          {savedChoice?.day === nextDay && !done && <p className="saved-market-choice" role="status">
            <Check size={15} aria-hidden="true" />
            {tr("{choice} saved for day {day}.", { choice: tr(savedChoice.label), day: savedChoice.day })}
          </p>}
          <section className="metrics" aria-label="Run balances">
            <Metric icon={<Wallet size={17} />} label="Cash on hand" value={position && pkr(position.cash_pkr)} detail="Available balance" color="amber" />
            <Metric icon={<ArrowUpRight size={17} />} label="Revenue" value={position && pkr(position.revenue_pkr)} detail="Total recognised sales" color="blue" />
            <Metric icon={<Package size={17} />} label={service ? "Capacity" : "Inventory"}
              value={position?.model === "service" ? `${position.capacity_hours} hours` : units === undefined ? undefined : `${currency.format(units)} units`}
              detail={service ? "Hours remaining" : "Stock on hand"} color="sand" />
            <Metric icon={<Coins size={17} />} label="Receivables" value={position && pkr(position.receivables_pkr)} detail={service ? "Outstanding client payments" : "Awaiting courier payout"} color="lilac" />
          </section>
          <div className="work-grid">
            <section className="panel scene-panel" aria-labelledby="scene-title">
              <div className="panel-heading">
                <div><h2 id="scene-title">{tr("Business cutaway")}</h2><p>{tr("Explore the four workspaces in your studio.")}</p></div>
                <div className="run-actions">
                  {!lite && <button type="button" className="quiet-button tour-button" aria-pressed={tour} onClick={() => { setTour(!tour); setRoom(undefined); }}>{tr("Tour")}</button>}
                  <button type="button" className="quiet-button view-button" onClick={() => setLite(!lite)} aria-pressed={lite}>
                    {lite ? <Box size={15} /> : <Layers3 size={15} />}{tr(lite ? "3D view" : "Lite view")}
                  </button>
                </div>
              </div>
              <div className="scene-frame">
                {lite ? <LiteRooms units={units} position={position} event={sceneEvent} /> :
                  <BusinessScene units={units ?? 0} service={service} room={room} tour={tour} onRoom={inspectRoom}
                    event={sceneEvent}
                    day={active?.run.day ?? 0} fallback={<LiteRooms units={units} position={position} event={sceneEvent} />} />}
                <div className="scene-caption"><span />{tr(lite ? "Floor plan" : room ?? "Studio overview")}</div>
                {sceneEvent && !lite && <div className="scene-event" key={sceneEvent.id} data-event-id={sceneEvent.id}>
                  <strong>{tr(eventOwner(sceneEvent))} · {tr("Day {day}", { day: sceneEvent.day })}</strong>
                  <span>{describeAgent(sceneEvent, tr)}</span>
                </div>}
              </div>
              <div className="room-legend" role="group" aria-label="Select workspace">
                {rooms.map((item) => (
                  <button className={room === item.name ? "room selected" : "room"} key={item.name} type="button"
                    aria-pressed={room === item.name} onClick={() => inspectRoom(item.name)}>
                    <span className={`room-dot ${item.color}`} />{tr(item.name)}
                  </button>
                ))}
              </div>
              {room && <div className="room-description">
                <p>{rooms.find((item) => item.name === room)?.description}</p>
                {position && room === "Ledger Room" && <p>{pkr(position.cash_pkr)} available · {pkr(position.receivables_pkr)} outstanding</p>}
                {position && room === "Business Floor" && <p>{position.model === "product" ? `${units} units in stock` : `${position.capacity_hours} hours available`}</p>}
                {room === "Mentor Office" && latestActivity && eventOwner(latestActivity) === "Coach" && <p>{describeAgent(latestActivity, tr)}</p>}
              </div>}
            </section>
            <section className="panel activity-panel" id="activity" aria-labelledby="activity-title">
              <div className="panel-heading">
                <div><h2 id="activity-title">{tr("Activity")}</h2><p>{active ? tr("Day {day} · Recorded transactions", { day: active.run.day }) : "Loading run activity…"}</p></div>
                <span className="heading-icon"><List size={18} /></span>
              </div>
              <div className="activity-tabs" role="group" aria-label="Activity view">
                <button type="button" aria-pressed={tab === "ledger"} onClick={() => setTab("ledger")}>{tr("Ledger")}</button>
                <button type="button" aria-pressed={tab === "agents"} onClick={() => setTab("agents")}>{tr("Agent log")}</button>
                {runId && <a className="quiet-button" href={`/api/runs/${runId}/log`} download>{tr("Export log")}</a>}
              </div>
              {reviewing && <p role="status">{tr("Coach is reviewing…")}</p>}
              {tab === "ledger" ? <>
                <ul className="ledger-entries">
                  {(active?.ledger ?? []).map((line) => <LedgerEntry key={line.id} line={line} />)}
                  {active && !active.ledger.length && <li className="empty-state"><BookOpen size={24} /><strong>{tr("No transactions yet")}</strong><span>{tr("Simulate day 1 to record the first entries.")}</span></li>}
                </ul>
                {position && <div className="ledger-footer"><span>{tr("Net profit to date")}</span><strong className={position.net_profit_pkr < 0 ? "negative" : ""}>{pkr(position.net_profit_pkr)}</strong></div>}
              </> : visibleActivity.length ? <ul className="ledger-entries" aria-label="Agent events">
                {visibleActivity.map((event) => <li className="ledger-row" key={event.id} data-event-id={event.id}>
                  <span className="ledger-icon blue"><Layers3 size={15}/></span>
                  <span className="ledger-title"><strong>{tr(eventOwner(event))} · {tr("Day {day}", { day: event.day })} · #{event.id}</strong>
                    <small>{describeAgent(event, tr)}</small>
                    {event.type === "agent_message" && event.claims.flatMap((claim) => claim.citations).map((cite) =>
                      <small key={cite.kind === "ledger" ? cite.entry_id : cite.day}>
                        {cite.kind === "ledger" ? tr("Ledger entry {id}", { id: cite.entry_id.slice(0, 8) }) : tr("Day {day}", { day: cite.day })}
                      </small>)}
                  </span>
                </li>)}
              </ul> : <div className="empty-state agent-empty"><List size={24} /><strong>{tr("No agent calls recorded")}</strong><span>{tr("Agent activity appears here when a checkpoint runs.")}</span></div>}
            </section>
            <section className="panel timeline-panel" id="timeline" aria-labelledby="timeline-title">
              <div className="panel-heading">
                <div><h2 id="timeline-title">{tr("Run timeline")}</h2><p>{current ? tr("{day} of {total} days simulated", { day: current.day, total: totalDays }) : "Waiting for the run to start"}</p></div>
                <button type="button" className="quiet-button" aria-expanded={showDecision} disabled={!current || busy || done || Boolean(activeCard)}
                  onClick={() => { setAutoplay(false); setShowDecision(!showDecision); }}>
                  <Settings2 size={15} /> {tr("Decision")}
                </button>
              </div>
              <div className="day-track" role="group" aria-label={tr("Day snapshots")}>
                {Array.from({ length: totalDays }, (_, index) => {
                  const day = index + 1;
                  const completed = day <= (current?.day ?? 0);
                  const marked = markedDays.has(day);
                  const dayLabel = tr(marked ? "Day {day} · Decision recorded" : "Day {day}", { day });
                  return <button key={day} type="button" title={dayLabel} aria-label={dayLabel} disabled={!completed}
                    aria-pressed={completed && active?.run.day === day}
                    className={`day-segment${completed ? " complete" : ""}${marked ? " has-card" : ""}`} onClick={() => selectDay(day)}>
                    <span aria-hidden="true">{day}</span>
                    {marked && <MessageSquare size={12} className="timeline-card-marker" aria-hidden="true" />}
                  </button>;
                })}
              </div>
              <div className="track-labels" aria-hidden="true"><span>Day 1</span><span>Day 10</span><span>Day 20</span><span>Day 30</span></div>
              {selectedCards.map((record) => {
                const card = cards.get(record.card_id);
                const option = card?.options.find((item) => item.id === record.option_id);
                return <div className="decision-timeline-detail" key={record.card_id}>
                  <strong>{tr("{choice} · {source}", {
                    choice: tr(option?.label ?? "Decision recorded"),
                    source: tr(record.source === "auto_default" ? "Auto-play default" : "Your choice"),
                  })}</strong>
                  {card && <p dir="auto">{tr(card.dialogue)}</p>}
                </div>;
              })}
              {pending.length > 0 && <ul className="decision-list" aria-live="polite">
                {pending.map(({ id, day, action }) => <li key={id}>{action.kind === "set_marketing" && action.channel === "paid_ads"
                  ? tr("Day {day} paid ads budget saved · {amount}", { day, amount: pkr(action.spend_pkr) })
                  : tr("Day {day} decision saved · {decision}", { day, decision: tr(decisionLabels[action.kind]) })}</li>)}
              </ul>}
              {showDecision && blueprint && current && <DecisionEditor key={current.day} blueprint={blueprint} run={current} busy={busy} save={saveDecision} />}
            </section>
            {current && blueprint && <RunReview key={current.id} run={current} blueprint={blueprint}
              decisions={completedDecisions} cardRecords={completedCards} cards={cards}
              reportProgress={activity.findLast((event) => event.type === "report_progress")} />}
          </div>
        </div>
      </main>
    </div>
  );
}

function describeAgent(event: SceneEvent, tr: ReturnType<typeof useLanguage>["tr"]) {
  switch (event.type) {
    case "agent_call_started": return tr("Working…");
    case "tool_called": {
      const translated = tr(event.tool);
      const name = translated === event.tool ? event.tool.replaceAll("_", " ") : translated;
      return `${name} · ${tr(event.input_summary)}${event.result_summary ? " → " + tr(event.result_summary) : ""}`;
    }
    case "agent_message": return `${tr(event.summary)}${event.late ? " · " + tr("Late review") : ""}`;
    case "validation_result": return [
      tr(event.passed ? "Result verified" : event.detail ?? "Result could not be verified"),
      event.model,
      `${event.latency_ms} ms`,
      event.http_status ? `HTTP ${event.http_status}` : undefined,
    ].filter(Boolean).join(" · ");
    case "fallback_used": return tr("Scripted fallback · {reason}", { reason: tr(event.reason) });
    case "engine_applied": return tr("Ledger updated");
    case "day_advanced": return tr("Day {day} simulated", { day: event.day });
    case "decision_required": return tr("{character} · {dialogue}", { character: tr(cardCharacters[event.card.character]), dialogue: tr(event.card.dialogue) });
    case "decision_applied": return tr("Decision recorded") + " · " + event.decision.option_id;
    case "report_progress": return tr("Report") + " · " + tr(event.stage) + " · " + event.percent + "%";
    case "error": return tr(event.error.message);
  }
}

function Metric({ icon, label, value, detail, color }: {
  icon: React.ReactNode; label: string; value?: string; detail: string; color: string;
}) {
  const { tr } = useLanguage();
  return <div className="metric">
    <div className="metric-label"><span className={`metric-icon ${color}`}>{icon}</span>{tr(label)}</div>
    <strong><bdi>{value ?? "—"}</bdi></strong><small>{tr(detail)}</small>
  </div>;
}

function LedgerEntry({ line }: { line: Api["LedgerLine"] }) {
  const { tr } = useLanguage();
  const cash = line.cash_change_pkr;
  const accrual = !cash && line.revenue_change_pkr;
  return <li className="ledger-row">
    <span className={`ledger-icon ${cash > 0 ? "blue" : "sand"}`}>{cash > 0 ? <ArrowDownLeft size={15} /> : cash < 0 ? <ArrowUpRight size={15} /> : <ArrowDownRight size={15} />}</span>
    <span className="ledger-title"><strong>{tr(line.description)}</strong><small>{tr(cash ? "Cash movement" : accrual ? "Accrued revenue" : "Recorded event")}</small></span>
    <span className={`cash-change${cash < 0 ? " negative" : cash > 0 ? " inflow" : ""}`}>
      {cash ? `${cash < 0 ? "−" : "+"}${pkr(Math.abs(cash))}` : accrual ? pkr(accrual) : "—"}
    </span>
  </li>;
}

function LiteRooms({ units, position, event }: { units?: number; position?: Api["RunState"]["position"]; event?: SceneEvent }) {
  const { tr } = useLanguage();
  const resources = position?.model === "service" ? `${position.capacity_hours} hours available` : units === undefined ? "Reading stock…" : `${units} units in stock`;
  const content = [resources, position ? pkr(position.cash_pkr) : "Reading the ledger…", "Market events", "Coach activity is in the agent log"];
  return <div className="lite-rooms" role="group" aria-label="Studio floor plan">
    {rooms.map((entry, index) => <div key={entry.name} data-event-id={event && eventRoom(event) === entry.name ? event.id : undefined}>
      <span className={`room-dot ${entry.color}`} /><strong>{tr(entry.name)}</strong><small>{tr(content[index])}</small>
      {event && eventRoom(event) === entry.name && <small>{describeAgent(event, tr)}</small>}
    </div>)}
  </div>;
}
