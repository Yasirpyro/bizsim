"use client";

import { ArrowDown, ArrowRight, ArrowUpRight, Box, Clock3, Store } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import type { components } from "../../shared/api";
import { Brand } from "./brand";
import { LanguageToggle, useLanguage } from "./language";
import "./onboarding.css";

type Api = components["schemas"];
type Blueprint = Api["ProductBlueprint"] | Api["ServiceBlueprint"];

export default function Onboarding() {
  const { tr, locale } = useLanguage();
  const root = useRef<HTMLElement>(null);
  const [idea, setIdea] = useState("");
  const [blueprint, setBlueprint] = useState<Blueprint>();
  const [question, setQuestion] = useState("");
  const [questions, setQuestions] = useState<Record<string, string>>({});
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const element = root.current;
    if (!element || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let dispose: (() => void) | undefined;
    let active = true;
    Promise.all([import("gsap"), import("gsap/ScrollTrigger"), import("lenis")]).then(([{ gsap }, { ScrollTrigger }, { default: Lenis }]) => {
      if (!active) return;
      gsap.registerPlugin(ScrollTrigger);
      const lenis = new Lenis({ lerp: 0.12, smoothWheel: true, anchors: true });
      const tick = (seconds: number) => lenis.raf(seconds * 1000);
      lenis.on("scroll", ScrollTrigger.update);
      gsap.ticker.add(tick);
      const motion = gsap.context(() => {
        gsap.from("[data-arrive]", { y: 19, opacity: 0, stagger: 0.10, duration: 0.68, ease: "power3.out", clearProps: "transform,opacity" });
        gsap.to(".onboard-photo", {
          yPercent: 10,
          ease: "none",
          scrollTrigger: { trigger: ".onboard-hero", start: "top top", end: "bottom top", scrub: 1 },
        });
      }, element);
      dispose = () => { motion.revert(); gsap.ticker.remove(tick); lenis.destroy(); };
    }).catch(() => {});
    return () => { active = false; dispose?.(); };
  }, []);

  async function analyze(event: FormEvent<HTMLFormElement>, clarify = false) {
    event.preventDefault();
    setQuestion("");
    setBlueprint(undefined);
    setBusy(true);
    try {
      const response = await fetch(clarify ? "/api/ideas/clarify" : "/api/ideas/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(clarify
          ? { idea, answers, locale } satisfies Api["ClarifyRequest"]
          : { idea, locale } satisfies Api["IdeaRequest"]),
      });
      if (!response.ok) throw new Error("Could not check your idea. Try again.");
      const result: Api["IdeaReady"] | Api["IdeaClarification"] | Api["IdeaUnsupported"] = await response.json();
      setQuestions(result.status === "clarify" ? result.questions : {});
      if (result.status === "ready") setBlueprint(result.blueprint);
      if (result.status === "unsupported") setQuestion(result.reason);
    } catch (error) {
      setQuestion(error instanceof Error ? error.message : "Could not check your idea.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="onboard" ref={root}>
    <a className="skip-link" href="#idea">Skip to idea form</a>
    <section className="onboard-hero" aria-labelledby="onboard-title">
      <Image className="onboard-photo" src="/studio-at-dusk.png" alt="" fill sizes="100vw" priority />
      <div className="onboard-shade" />
      <header className="onboard-nav">
        <Link className="onboard-logo" href="/" aria-label="BizSim home"><Brand /></Link>
        <nav aria-label="Onboarding"><a href="#idea">{tr("Start with an idea")}</a><LanguageToggle /><Link href="/workspace">{tr("Try the demo")} <ArrowUpRight size={15} /></Link></nav>
      </header>
      <div className="onboard-content">
        <div className="onboard-headline">
          <h1 id="onboard-title" data-arrive>{tr("Build it")}<br /><em>{tr("before you")}</em><br />{tr("bet on it.")}</h1>
          <p data-arrive>{tr("Run your business idea through 30 simulated days. See what happens to your cash, stock, and sales before you invest.")}</p>
          <div className="onboard-actions" data-arrive>
            <a className="onboard-primary" href="#idea">{tr("Start with an idea")} <ArrowDown size={16} /></a>
            <Link className="onboard-secondary" href="/workspace">{tr("Try the demo")} <ArrowUpRight size={15} /></Link>
          </div>
        </div>
        <Link className="onboard-demo" href="/workspace" data-arrive>
          <span className="demo-heading"><span><Store size={18} /> {tr("Demo business")}</span><ArrowUpRight size={17} /></span>
          <strong>{locale === "ur" ? tr("Karachi Clothing Studio") : <>Karachi<br />{" "}Clothing Studio</>}</strong>
          <span className="demo-meta"><span><Clock3 size={14} /> {tr("{count} days", { count: 30 })}</span><span><Box size={14} /> {tr("Product business")}</span></span>
        </Link>
      </div>
    </section>
    <section className="onboard-form-section" id="idea" aria-labelledby="idea-title">
      <div className="onboard-form-intro">
        <h2 id="idea-title">{tr("What would")}<br />{" "}{tr("you build?")}</h2>
        <p>{tr("Tell us what you want to sell, who would buy it, and where you would operate.")}</p>
        <Link href="/workspace?demo=service" className="onboard-secondary">{tr("Try the design studio")} <ArrowUpRight size={15} /></Link>
      </div>
      <form className="onboard-form" onSubmit={(event) => analyze(event, Object.keys(questions).length > 0)}>
        <label htmlFor="business-idea">{tr("Your business idea")}</label>
        <textarea id="business-idea" value={idea} onChange={(event) => {
          setIdea(event.target.value); setQuestions({}); setAnswers({}); setBlueprint(undefined);
        }} required maxLength={4000}
          placeholder="I want to sell everyday T-shirts on Instagram in Karachi…" />
        {Object.entries(questions).map(([key, prompt]) => <div className="onboard-question" key={key}>
          <label htmlFor={`idea-${key}`}>{tr(prompt)}</label>
          <input id={`idea-${key}`} required value={answers[key] ?? ""}
            onChange={(event) => setAnswers({ ...answers, [key]: event.target.value })} />
        </div>)}
        <button className="onboard-primary" disabled={busy} type="submit">
          {tr(busy ? "Checking…" : Object.keys(questions).length ? "Build my blueprint" : "Check my idea")}<ArrowRight size={16} />
        </button>
        {question && <p role="status">{question}</p>}
        {blueprint && <section className="onboard-blueprint" aria-label="Starting blueprint">
          <strong>{blueprint.name}</strong><p>{blueprint.description}</p>
          <span>Starting capital: PKR {new Intl.NumberFormat("en-PK").format(blueprint.starting_capital_pkr)} · Simulated assumption</span>
          <Link href="/workspace?source=idea" className="onboard-secondary" onClick={() => {
            sessionStorage.removeItem("bizsim-run:idea");
            sessionStorage.setItem("bizsim-blueprint", JSON.stringify(blueprint));
          }}>
            {tr("Start simulation")} <ArrowUpRight size={15} />
          </Link>
        </section>}
      </form>
    </section>
  </main>;
}
