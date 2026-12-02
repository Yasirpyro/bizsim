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

async function verifyApi() {
  const result = await post("/ideas/analyze", { idea: "Karachi Instagram clothing brand" });
  assert.equal(result.status, "ready");
  const blueprint = await post("/blueprints", result.blueprint, 201);
  const run = await post("/runs", { blueprint_id: blueprint.id, seed: 2026 }, 201);
  let cash = run.position.cash_pkr;
  for (let day = 0; day < 30; day += 1) {
    const result = await post(`/runs/${run.id}/advance`, { expected_day: day });
    assert.equal(result.run.day, day + 1);
    cash += result.ledger.reduce((sum, line) => sum + line.cash_change_pkr, 0);
    assert.equal(result.run.position.cash_pkr, cash);
  }
  await post(`/runs/${run.id}/advance`, { expected_day: 30 }, 409);
  console.log("Verified the complete 30-day API run and final day guard.");
}

async function verifyWorkspace(browser, width, height) {
  const page = await browser.newPage({
    viewport: { width, height }, colorScheme: "light", reducedMotion: "reduce",
  });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "Karachi Clothing Studio" }).waitFor();
  for (let day = 1; day <= 8; day += 1) {
    await page.getByRole("button", { name: `Simulate day ${day}` }).click();
  }
  await page.getByText("Day 8 · Recorded transactions").waitFor();
  await page.locator(".scene-frame canvas").waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `${output}/bizsim-${width}.png`, fullPage: true });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);

  await page.getByRole("button", { name: "Day 1", exact: true }).click();
  await page.getByText("Day 1 · Recorded transactions").waitFor();
  await page.getByRole("button", { name: "Agent log" }).click();
  await page.locator("#activity").getByText("No agent calls recorded").waitFor();
  await page.getByRole("button", { name: "Market Room" }).click();
  await page.getByText("Customer demand and courier conditions.").waitFor();
  await page.getByRole("button", { name: "Lite view" }).click();
  await page.getByLabel("Studio floor plan").waitFor();
  await page.getByRole("button", { name: "Decision" }).click();
  await page.getByLabel("Daily paid ads budget (PKR)").fill("100");
  await page.getByRole("button", { name: "Save decision" }).click();
  await page.getByText("Day 9 paid ads budget saved", { exact: false }).waitFor();
  await page.getByRole("button", { name: "Simulate day 9" }).click();
  await page.getByRole("button", { name: "Ledger", exact: true }).click();
  await page.getByText("Day 9 · Recorded transactions").waitFor();
  assert.equal(await page.getByText("−PKR 100", { exact: true }).count(), 1);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`Verified workspace controls and captured ${width}px.`);
}

await verifyApi();
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  ...(process.env.BIZSIM_BROWSER_PATH ? { executablePath: process.env.BIZSIM_BROWSER_PATH }
    : process.platform === "win32" ? { channel: "msedge" } : {}),
  args: ["--enable-webgl", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
try {
  await verifyWorkspace(browser, 1440, 1000);
  await verifyWorkspace(browser, 390, 844);
} finally {
  await browser.close();
}
