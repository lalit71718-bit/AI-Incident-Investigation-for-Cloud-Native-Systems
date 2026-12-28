// The whole remediation in a real browser with the real test shop: a fault, an investigation, two people, an approval, a dry run, a real restart and a recovery check.
// Usage: node harness/browser/live.mjs WEB_URL SCREENSHOT_DIR [PYTHON]     Needs what lab/README.md calls "Remediation demo", with normal orders for 25 minutes. Takes about 13 minutes.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const [WEB, DIR, PYTHON = "python", GO_ON] = process.argv.slice(2); // GO_ON: an incident whose action was executed already; only the steps after it
const root = new URL("../../", import.meta.url).pathname;
const set = Object.fromEntries(fs.readFileSync(`${root}lab/.env.remediation`, "utf8").split("\n").filter(Boolean).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
let bad = 0;
const ok = (what, value = true) => { if (!value) bad++; console.log(`${new Date().toISOString().slice(11, 19)} ${value ? "ok  " : "FAIL"} ${what}`); };
const sleep = (s) => new Promise((r) => setTimeout(r, s * 1000));
const browser = await chromium.launch(), box = "#remediation";

async function as(email, options = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, ...options });
  const r = await ctx.request.post(`${WEB}/api/auth/login`, { data: { email, password: set.DEMO_PASSWORD }, headers: { origin: WEB } });
  if (!r.ok()) throw new Error(`login ${r.status()}`);
  const page = await ctx.newPage();
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(e.message));
  page.at = (part = "remediation") => page.goto(`${WEB}/workbench${part && `/${part}`}?incident=${page.incident}`); // every part has its own page
  page.open = async (id, part) => { page.incident = id; await page.at(part); await page.locator(`#incident-bar [data-value="${id}"][role=option]`).waitFor({ state: "attached" }); };
  page.shot = (name, sel = box) => page.locator(sel).screenshot({ path: `${DIR}/${name}.png` });
  page.button = (name) => page.locator(box).getByRole("button", { name });
  page.badge = (word) => page.getByTestId("request").first().locator(".state", { hasText: new RegExp(word) }).first();
  return page;
}

try {
  const dev = await as(set.DEMO_DEVELOPER), owner = await as(set.DEMO_OWNER);
  let id = GO_ON;
  if (!GO_ON) {
  const start = new Date(Date.now() - 5000).toISOString();
  execFileSync(PYTHON, [`${root}lab/remediation_demo.py`, "fault"]);
  ok("the fault is active in payment-service; waiting 6 minutes");
  await sleep(360);
  const made = await dev.context().request.post(`${WEB}/api/incidents`, { data: { title: "Customers cannot pay", alerts: "api-gateway: many orders fail", telemetryScope: { start, end: null, environment: "lab", source: "synthetic" } }, headers: { origin: WEB } });
  id = (await made.json()).incident.id;
  await dev.open(id, "investigation");
  await dev.getByRole("button", { name: "Find the cause" }).click();
  await dev.getByText("What AEGIS saw", { exact: true }).first().waitFor({ timeout: 60000 });
  await dev.at("remediation");
  await dev.getByTestId("recommendation-restart-service").first().waitFor({ timeout: 60000 });
  ok("investigated: the restart of payment-service is recommended", (await dev.getByTestId("recommendation-restart-service").first().innerText()).includes("payment-service"));
  await owner.open(id, "approval");
  await owner.getByRole("button", { name: "Yes, this is the cause" }).click();
  await owner.locator("#approvals").getByRole("link", { name: "Repair" }).waitFor();
  await dev.open(id);
  await dev.getByRole("button", { name: /^Request approval: Restart one service/ }).first().click();
  await dev.badge("Pending approval").waitFor();
  ok("the developer requested it and cannot approve", (await dev.button("Approve").count()) === 0);
  await dev.shot("40-live-pending");
  await owner.open(id);
  await owner.getByLabel("Reason (needed)").fill("One service fails, and a restart is short");
  await owner.button("Approve").click();
  await owner.badge("Approved").waitFor();
  await owner.button("Dry run").click();
  await owner.getByText("Dry run: only practice").waitFor();
  ok("the dry run passed on live telemetry", (await owner.getByTestId("dry-run").innerText()).includes("All conditions are met."));
  await owner.button("Repair now…").click();
  await owner.getByLabel(/^Type payment-service/).fill("payment");
  ok("the wrong name does not confirm", await owner.button("Yes, repair it").isDisabled());
  await owner.getByLabel(/^Type payment-service/).fill("payment-service");
  await owner.shot("41-live-confirm");
  await owner.button("Yes, repair it").click();
  await dev.badge("Execution in progress|Completed").waitFor();
  ok("the developer's page shows the execution by itself", true);
  await dev.shot("42-live-executing");
  } else { await dev.open(id); await owner.open(id); }
  await owner.badge("Completed").waitFor({ timeout: 90000 });
  const e = await owner.getByTestId("execution").innerText();
  ok("executed, and not called a recovery", e.includes("Done.") && e.includes("This does not mean that it works again"));
  ok("the recovery check waits for the telemetry", await owner.button(/^You can check in/).isDisabled());
  await owner.shot("43-live-executed");
  await owner.button("Check if it works again").waitFor({ timeout: 400000 });
  await owner.button("Check if it works again").click();
  await owner.getByTestId("recovery").waitFor({ timeout: 60000 });
  const t = await owner.getByTestId("recovery").innerText();
  ok("recovered, from telemetry", /✓\s*Recovered/.test(t));
  console.log(t.split("\n").slice(0, 6).join(" | "));
  await owner.shot("44-live-recovered");
  await owner.locator(`${box} summary`, { hasText: "History of all incidents" }).click();
  await owner.locator(`${box} [aria-label^="History of repairs"] tbody tr`).first().waitFor();
  await owner.shot("45-live-history");
  const phone = await as(set.DEMO_OWNER, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await phone.open(id);
  await phone.getByTestId("recovery").waitFor();
  ok("phone: nothing is wider than the page", (await phone.evaluate(() => document.documentElement.scrollWidth)) <= 390);
  await phone.shot("46-live-phone");
  const [file] = await Promise.all([owner.waitForEvent("download"), owner.getByRole("link", { name: "Report (Markdown)" }).first().click()]);
  await file.saveAs(`${DIR}/live-report.md`);
  ok("the report has the final status", fs.readFileSync(`${DIR}/live-report.md`, "utf8").includes("**Recovered**"));
  ok("no error in the browser", ![dev, owner, phone].some((x) => x.errors.length));
} catch (e) { bad++; console.log(`FAIL stopped: ${e.message.slice(0, 700)}`); }
await browser.close();
process.exit(bad ? 1 : 0);
