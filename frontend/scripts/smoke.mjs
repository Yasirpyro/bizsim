import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright-core";

const origin = process.env.BIZSIM_PREVIEW_ORIGIN ?? "http://127.0.0.1:3000";
const output = process.env.BIZSIM_PREVIEW_OUTPUT ?? ".bizsim-local/preview";

async function post(path, payload, expected = 200) {
  const response = await fetch(`${origin}/api${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  assert.equal(response.status, expected, JSON.stringify(data));
  return data;
}

async function verifyApi(idea) {
  const result = await post("/ideas/analyze", { idea });
  assert.equal(result.status, "ready");
  const blueprint = await post("/blueprints", result.blueprint, 201);
  const run = await post("/runs", { blueprint_id: blueprint.id, seed: 2026 }, 201);
  let cash = run.position.cash_pkr;
  let cards = 0;
  for (let day = 0; day < 30; day += 1) {
    const result = await post(`/runs/${run.id}/advance`, { expected_day: day, auto_default: true });
    assert.equal(result.run.day, day + 1);
    cash += result.ledger.reduce((sum, line) => sum + line.cash_change_pkr, 0);
    assert.equal(result.run.position.cash_pkr, cash);
    for (const record of result.decision_records ?? []) {
      assert.equal(record.source, "auto_default");
      cards += 1;
    }
  }
  assert(cards >= 8, `Expected a full event deck, received ${cards} applied cards`);
  const assessment = await fetch(`${origin}/api/runs/${run.id}/report`);
  assert.equal(assessment.status, 200);
  const report = await assessment.json();
  assert.equal(report.stress.runs, 200);
  assert(report.assessment[0].citations.length > 0);
  assert(report.run.viability_score >= 0 && report.run.viability_score <= 100);
  await post(`/runs/${run.id}/advance`, { expected_day: 30 }, 409);
  const abort = new AbortController();
  const stream = await fetch(`${origin}/api/runs/${run.id}/stream`, {
    headers: { "Last-Event-ID": "1" }, signal: AbortSignal.any([abort.signal, AbortSignal.timeout(8_000)]),
  });
  try {
    assert.equal(stream.status, 200);
    assert.match(stream.headers.get("content-type"), /text\/event-stream/);
    let frames = "";
    const reader = stream.body.getReader();
    while (!frames.includes("event: day_advanced")) {
      const chunk = await reader.read();
      assert.equal(chunk.done, false);
      frames += new TextDecoder().decode(chunk.value);
    }
    assert.match(frames, /^:\s*connected\s+id: 2\s+event:/);
  } finally {
    abort.abort();
  }
  console.log(`Verified the complete 30-day API run and resumed stream for ${idea}.`);
}

async function simulateDay(page, day, captureCard = false) {
  const advance = page.getByRole("button", { name: `Simulate day ${day}`, exact: true });
  const card = page.locator(".market-decision");
  const paused = card.getByText("Run paused until you choose an option.");
  const reached = page.getByText(`Day ${day} · Recorded transactions`, { exact: true });
  await advance.or(paused).first().waitFor();
  if (await advance.isVisible()) {
    await advance.click();
    await reached.or(paused).first().waitFor();
  }
  if (await paused.isVisible()) {
    await page.getByRole("button", { name: "Choose an option", exact: true }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Choose an option", exact: true }).isDisabled(), true);
    if (captureCard) {
      await page.reload({ waitUntil: "domcontentloaded" });
      await paused.waitFor();
      await card.screenshot({ path: `${output}/decision-${page.viewportSize().width}.png` });
    }
    await card.getByRole("radio", { name: /Auto-play default/ }).check();
    await card.getByRole("button", { name: "Save choice" }).click();
    await advance.click();
    await page.getByRole("button", { name: `Day ${day} · Decision recorded` }).waitFor();
  }
  await reached.waitFor();
}

async function verifyWorkspace(browser, width, height) {
  const page = await browser.newPage({
    viewport: { width, height }, colorScheme: "light", reducedMotion: "reduce",
  });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin, { waitUntil: "load" });
  await page.getByRole("heading", { name: /build it/i }).waitFor();
  await page.locator(".onboard-photo").evaluate((image) => image.decode());
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `${output}/onboarding-${width}.png` });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  if (width === 1440) {
    await page.getByLabel("Your business idea").fill("Sell cotton shirts in Lahore");
    await page.getByRole("button", { name: "Check my idea" }).click();
    await page.getByLabel("What is the business name?").fill("Lahore Shirt Studio");
    await page.getByLabel("Where will it operate?").fill("Lahore");
    await page.getByLabel("Who will buy from you?").fill("Local shoppers");
    await page.getByRole("button", { name: "Build my blueprint" }).click();
    const blueprint = page.getByRole("region", { name: "Starting blueprint" });
    await blueprint.getByText("Lahore Shirt Studio").waitFor();
    await blueprint.getByLabel("Business name").fill("Lahore Cotton Studio");
    await blueprint.getByLabel("Starting capital (PKR)").fill("150000");
    await blueprint.getByRole("group", { name: "Assumptions to review" }).waitFor();
    const start = blueprint.getByRole("button", { name: "Start simulation" });
    const confirmation = blueprint.getByRole("checkbox", { name: /I confirm the price, expected volume/ });
    await start.click();
    assert.equal(await confirmation.evaluate((input) => input.validity.valueMissing), true);
    await confirmation.check();
    await blueprint.screenshot({ path: `${output}/blueprint-1440.png` });
    await start.click();
    await page.getByRole("heading", { name: "Lahore Cotton Studio" }).waitFor();
    await page.getByRole("button", { name: "Simulate day 1" }).waitFor();
    const id = await page.evaluate(() => sessionStorage.getItem("bizsim-run:idea"));
    const saved = await fetch(`${origin}/api/runs/${id}/session`).then((response) => response.json());
    assert.equal(saved.blueprint.starting_capital_pkr, 150000);
    await page.getByRole("button", { name: "Decision", exact: true }).click();
    await page.getByLabel("Decision type").selectOption({ label: "Order stock" });
    await page.getByLabel("Units to order").fill("5");
    await page.getByLabel("Supplier payment").selectOption("credit");
    await page.getByRole("button", { name: "Save decision" }).click();
    await page.getByText("Day 1 decision saved · Order stock").waitFor();
    await page.getByRole("button", { name: "Simulate day 1", exact: true }).click();
    await page.getByText("Stock purchased on supplier credit").waitFor();
    await page.goto(origin, { waitUntil: "load" });
    await page.getByRole("heading", { name: /build it/i }).waitFor();
  }
  await Promise.all([
    page.waitForURL("**/workspace"),
    page.locator(".onboard-actions").getByRole("link", { name: "Try the demo" }).click(),
  ]);
  await page.getByRole("heading", { name: "Karachi Clothing Studio" }).waitFor();
  await page.getByRole("button", { name: "Run live" }).click();
  await page.getByText("Day 1 · Recorded transactions").waitFor();
  await page.getByRole("button", { name: "Pause run" }).click();
  for (let day = 2; day <= 8; day += 1) {
    await simulateDay(page, day, day === 3);
  }
  await page.getByText("Day 8 · Recorded transactions").waitFor();
  await page.locator(".scene-frame canvas").waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `${output}/bizsim-${width}.png`, fullPage: true });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);

  if (width === 1440) {
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.getByRole("button", { name: "Lite view" }).click();
    await page.getByRole("button", { name: "3D view" }).click();
    const canvas = page.locator(".scene-frame canvas");
    const before = await canvas.screenshot();
    await page.waitForTimeout(350);
    const after = await canvas.screenshot();
    assert.equal(before.equals(after), false, "The 3D canvas must change between frames.");
  }

  await page.getByRole("button", { name: "Day 1", exact: true }).click();
  await page.getByText("Day 1 · Recorded transactions").waitFor();
  await page.getByRole("button", { name: "Agent log" }).click();
  await page.getByRole("list", { name: "Agent events" }).getByText("Ledger updated", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: "Market Room" }).click();
  await page.getByText("Customer demand and courier conditions.").waitFor();
  await page.getByRole("button", { name: "Lite view" }).click();
  await page.getByLabel("Studio floor plan").waitFor();
  await page.getByRole("button", { name: "Decision", exact: true }).click();
  await page.getByLabel("Daily paid ads budget (PKR)").fill("100");
  await page.getByRole("button", { name: "Save decision" }).click();
  await page.getByText("Day 9 paid ads budget saved", { exact: false }).waitFor();
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByText("Day 8 · Recorded transactions").waitFor();
  await page.getByText("Day 9 paid ads budget saved", { exact: false }).waitFor();
  await simulateDay(page, 9);
  await page.getByRole("button", { name: "Ledger", exact: true }).click();
  await page.getByText("Day 9 · Recorded transactions").waitFor();
  assert((await page.getByText("−PKR 100", { exact: true }).count()) >= 1);
  await simulateDay(page, 10);
  const past = page.getByLabel("Past decision");
  const adDecision = await past.getByRole("option", { name: /^Day 9 ·/ }).getAttribute("value");
  await past.selectOption(adDecision);
  await page.getByRole("button", { name: "Compare runs" }).click();
  const comparison = page.getByRole("table");
  await comparison.waitFor();
  for (const value of await comparison.locator("tbody tr > td:last-child").allTextContents()) {
    assert.match(value, /^(PKR )?0$/);
  }
  await page.getByLabel("Alternative budget (PKR)").fill("0");
  await page.getByRole("button", { name: "Compare runs" }).click();
  await page.getByText("Day 10 comparison").waitFor();
  const changes = await comparison.locator("tbody tr > td:last-child").allTextContents();
  assert(changes.some((value) => !/^(PKR )?0$/.test(value)));
  await page.getByText("Replay market events", { exact: true }).click();
  await page.getByText("generated", { exact: true }).first().waitFor();
  await page.locator(".review-panel").first().screenshot({ path: `${output}/replay-${width}.png` });
  const firstCard = await past.getByRole("option", { name: /^Day 3 ·/ }).getAttribute("value");
  await past.selectOption(firstCard);
  await page.getByLabel("Alternative choice").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Compare runs" }).click();
  await page.getByText("Day 10 comparison").waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  if (width === 1440) {
    for (let day = 11; day <= 30; day += 1) {
      await simulateDay(page, day);
    }
    const [report] = await Promise.all([
      page.waitForResponse((response) => response.url().endsWith("/report")),
      page.getByRole("button", { name: "Run stress test" }).press("Enter"),
    ]);
    assert.equal(report.status(), 200);
    await page.getByRole("heading", { name: /Stress test.*200 runs/ }).waitFor();
    await page.getByText("Simulated, not a prediction.", { exact: true }).waitFor();
    await page.locator("#run-report").screenshot({ path: `${output}/report-1440.png` });
    await page.pdf({ path: `${output}/bizsim-report.pdf`, preferCSSPageSize: true, printBackground: true });
    await page.getByRole("button", { name: "Switch to Urdu" }).click();
    await page.getByRole("heading", { name: "کاروباری امکانات کی رپورٹ" }).waitFor();
    assert.equal(await page.locator("html").getAttribute("dir"), "rtl");
    await page.getByText(/ماڈل کے مفروضوں کے تحت کاروبار/).waitFor();
    await page.getByRole("button", { name: "ایجنٹ لاگ" }).click();
    await page.getByRole("list", { name: "Agent events" }).getByText("حساب تازہ کیا گیا", { exact: true }).first().waitFor();
    await page.getByRole("button", { name: "Switch to English" }).click();
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`Verified workspace controls and captured ${width}px.`);
}

async function verifyServiceDecisions(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
  await page.goto(`${origin}/workspace?demo=service`, { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: "Simulate day 1", exact: true }).waitFor();
  const decisions = page.getByRole("button", { name: "Decision", exact: true });
  await decisions.focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("Decision type").selectOption({ label: "Payment terms" });
  await page.getByLabel("Payment terms", { exact: true }).selectOption("advance");
  await page.getByRole("button", { name: "Save decision" }).click();
  await page.getByText("Day 1 decision saved · Payment terms").waitFor();
  await decisions.click();
  await page.getByLabel("Decision type").selectOption({ label: "Client enquiry: Small brand kit" });
  await page.getByLabel("Client response").selectOption("negotiate");
  await page.getByLabel("Delivery day").fill("2");
  await page.locator(".decision-editor").screenshot({ path: `${output}/service-decision-390.png` });
  await page.getByRole("button", { name: "Save decision" }).click();
  await page.getByText("Day 1 decision saved · Client enquiry").waitFor();
  await page.getByRole("button", { name: "Simulate day 1", exact: true }).click();
  await page.getByText("Negotiated client scope and deadline").waitFor();
  await page.getByRole("button", { name: "Simulate day 2", exact: true }).click();
  await page.getByText("Booked client work delivered").waitFor();
  await page.getByRole("button", { name: "Compare runs" }).click();
  await page.getByText("Day 2 comparison").waitFor();
  for (const value of await page.getByRole("table").locator("tbody tr > td:last-child").allTextContents()) {
    assert.match(value, /^(PKR )?0$/);
  }
  await page.getByRole("button", { name: "Edit alternative" }).click();
  await page.getByLabel("Client response").selectOption("decline");
  await page.getByRole("button", { name: "Compare runs" }).click();
  await page.getByText("Day 2 comparison").waitFor();
  const changes = await page.getByRole("table").locator("tbody tr > td:last-child").allTextContents();
  assert(changes.some((value) => !/^(PKR )?0$/.test(value)));
  assert.equal(await page.getByRole("checkbox", { name: "Auto-play with defaults" }).isChecked(), false);
  await page.getByRole("button", { name: "Run live" }).click();
  await page.getByText("Run paused until you choose an option.").waitFor();
  await page.getByRole("checkbox", { name: "Auto-play with defaults" }).check();
  const runLive = page.getByRole("button", { name: "Run live" });
  if (await runLive.isVisible()) await runLive.click();
  await page.getByRole("button", { name: "Day 3 · Decision recorded" }).waitFor();
  await page.getByRole("button", { name: "Pause run" }).click();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.close();
  console.log("Verified keyboard decision entry, negotiated service work and alternate replay.");
}

async function verifyHealthcareIdea(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
  await page.goto(origin, { waitUntil: "domcontentloaded" });
  await page.getByLabel("Your business idea").fill(healthcareIdea);
  await page.getByRole("button", { name: "Check my idea" }).click();
  await page.getByLabel("What is the business name?").fill("Clinic Workflow Studio");
  await page.getByLabel("Where will it operate?").fill("Lahore");
  await page.getByLabel("Who will buy from you?").fill("Healthcare businesses");
  await page.getByRole("button", { name: "Build my blueprint" }).click();
  const blueprint = page.getByRole("region", { name: "Starting blueprint" });
  await blueprint.getByLabel("Weekly enquiries").fill("6");
  await blueprint.getByRole("checkbox", { name: /I confirm the price, expected volume/ }).check();
  await blueprint.getByRole("button", { name: "Start simulation" }).click();
  await page.getByRole("heading", { name: "Clinic Workflow Studio" }).waitFor();
  await simulateDay(page, 1);
  const id = await page.evaluate(() => sessionStorage.getItem("bizsim-run:idea"));
  const session = await fetch(`${origin}/api/runs/${id}/session`).then((response) => response.json());
  const volume = session.blueprint.assumption_items.find((item) => item.key === "leads_per_week");
  assert.equal(volume.value, 6);
  assert.equal(volume.confirmed, true);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.close();
}

const healthcareIdea = "I want to start a startup that assists the healthcare businesses reduce manual work by automating workflows";
await verifyApi("Karachi Instagram clothing brand");
await verifyApi("Freelance design studio");
const answers = { name: "My studio", customers: "Local customers", location: "Lahore" };
for (const [idea, model, offer] of [
  ["I want to sell skincare in Lahore", "product", "Skincare product"],
  ["لاہور میں بچوں کو ٹیوشن دوں گا", "service", "Tutoring package"],
  ["Online consulting agency", "service", "Consulting engagement"],
  [
    healthcareIdea,
    "service",
    "Workflow automation project",
  ],
]) {
  const result = await post("/ideas/clarify", { idea, answers });
  assert.equal(result.status, "ready");
  assert.equal(result.blueprint.model, model);
  const offers = model === "product" ? result.blueprint.products : result.blueprint.services;
  assert.equal(offers[0].name, offer);
}
const unsupported = await post("/ideas/analyze", { idea: "An online store for cakes" });
assert.equal(unsupported.status, "unsupported");
console.log("Verified editable idea templates in English and Urdu and rejection of an unsupported food business.");
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  ...(process.env.BIZSIM_BROWSER_PATH ? { executablePath: process.env.BIZSIM_BROWSER_PATH }
    : process.platform === "win32" ? { channel: "msedge" } : {}),
  args: ["--enable-webgl", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
try {
  await verifyWorkspace(browser, 1440, 1000);
  await verifyWorkspace(browser, 390, 844);
  await verifyServiceDecisions(browser);
  await verifyHealthcareIdea(browser);
} finally {
  await browser.close();
}
