// The one story of the final in a real browser, with the real test shop: a developer pushes a bad version, the pipeline is green, UPI payments fail, the alert opens an incident,
// AEGIS names the cause and the change, a person approves, the change is taken back through Git and the pipeline, and the telemetry shows the recovery.
// Usage: node harness/browser/story.mjs WEB_URL SCREENSHOT_DIR [PYTHON] [INCIDENT]     Needs a running demo (harness/demo/demo.sh start, shop, orders for 25 minutes). Takes about 10 minutes.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const [WEB, DIR, PYTHON = "python3.12", GO_ON] = process.argv.slice(2); // GO_ON: an incident that the alert opened already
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
  page.incidents = async () => (await (await ctx.request.get(`${WEB}/api/investigate`)).json()).incidents.map((i) => i.id);
  page.shot = (name, sel = box) => page.locator(sel).first().screenshot({ path: `${DIR}/${name}.png` });
  page.button = (name) => page.locator(box).getByRole("button", { name });
  page.badge = (word) => page.getByTestId("request").first().locator(".state", { hasText: new RegExp(word) }).first();
  return page;
}

fs.mkdirSync(DIR, { recursive: true });
try {
  const dev = await as(set.DEMO_DEVELOPER), owner = await as(set.DEMO_OWNER);
  let id = GO_ON;
  const known = await dev.incidents(), before = new Set(known);
  before.auto = known.filter((i) => /^(am|auto)-/.test(i) && i !== id).length;
  if (!id) {
    const out = execFileSync(PYTHON, [`${root}lab/pipeline.py`, "release"], { env: { ...process.env, ...set }, encoding: "utf8" });
    ok("version 1.1.0 is live, and every stage of the pipeline was green", (out.match(/OK:/g) ?? []).length === 4 && out.includes("all passed"));
    for (let n = 0; n < 40 && !id; n++) { await sleep(5); id = (await dev.incidents()).find((i) => !before.has(i)); }
    ok("the alert opened an incident by itself", !!id);
  }
  await dev.open(id, "investigation");
  for (let n = 0; n < 30 && !(await dev.getByTestId("what-changed").count()); n++) { await sleep(6); await dev.open(id, "investigation"); await sleep(2); } // the automatic detection investigates by itself
  ok("AEGIS investigated by itself", (await dev.getByTestId("what-changed").count()) > 0);
  ok("the alert and the automatic detection share one incident", (await dev.incidents()).filter((i) => /^(am|auto)-/.test(i)).length === before.auto + 1);
  ok("the cause is payment-service", (await dev.getByLabel("Likely cause", { exact: true }).first().innerText()).includes("payment-service"));
  const changed = await dev.getByTestId("what-changed").innerText();
  ok("the page shows the change with its lines", changed.includes("Print the bank name on the receipt") && changed.includes("+    bank = method.split"));
  await dev.shot("50-story-cause", "#investigation");
  await dev.at("remediation");
  const rec = dev.getByTestId("recommendation-rollback-release").first();
  await rec.waitFor();
  ok("taking the version back is the first recommendation", (await dev.locator("[data-testid^=recommendation-]").first().getAttribute("data-testid")) === "recommendation-rollback-release");
  await owner.open(id, "ai-agent");
  const agent = await (await owner.request.get(`${WEB}/api/incidents/${id}/agent`)).json();
  if (!agent.whyNot) { // only with a key
    await owner.locator("#ai-agent").getByText("What to do next").waitFor({ timeout: 170000 });
    const said = await owner.locator("#ai-agent").innerText();
    ok("the AI agent answered by itself and names payment-service", said.includes("payment-service") && said.includes("hint, not a proof"));
    console.log(said);
    await owner.shot("51-story-agent", "#ai-agent");
  }
  await owner.at("approval");
  await owner.getByRole("button", { name: "Yes, this is the cause" }).click();
  await owner.locator("#approvals").getByRole("link", { name: "Repair" }).waitFor();
  await dev.open(id);
  await dev.getByRole("button", { name: /^Request approval: Take the new version back/ }).first().click();
  await dev.badge("Pending approval").waitFor();
  ok("the developer asked for it and cannot approve", (await dev.button("Approve").count()) === 0);
  await dev.shot("52-story-asked");
  await owner.open(id);
  await owner.getByLabel("Reason (needed)").fill("UPI failed right after this release, and the change reads a bank name that UPI does not have");
  await owner.button("Approve").click();
  await owner.badge("Approved").waitFor();
  await owner.button("Dry run").click();
  await owner.getByText("Dry run: only practice").waitFor();
  ok("the dry run passed on live telemetry", (await owner.getByTestId("dry-run").innerText()).includes("All conditions are met."));
  await owner.shot("53-story-dry-run");
  await owner.button("Repair now…").click();
  await owner.getByLabel(/^Type payment-service/).fill("payment-service");
  await owner.shot("54-story-confirm");
  await owner.button("Yes, repair it").click();
  await owner.badge("Completed").waitFor({ timeout: 130000 });
  const e = await owner.getByTestId("execution").innerText();
  ok("the change was taken back in Git and is live", /Commit [0-9a-f]{7} was taken back in Git with the new commit [0-9a-f]{7}/.test(e) && e.includes("version 1.0.0 is live") && e.includes("This does not mean that it works again"));
  await owner.shot("55-story-executed");
  await owner.button("Check if it works again").waitFor({ timeout: 400000 });
  await owner.button("Check if it works again").click();
  await owner.getByTestId("recovery").waitFor({ timeout: 60000 });
  const t = await owner.getByTestId("recovery").innerText();
  ok("recovered, from telemetry", /✓\s*Recovered/.test(t));
  console.log(t.split("\n").slice(0, 6).join(" | "));
  await owner.shot("56-story-recovered");
  const phone = await as(set.DEMO_OWNER, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await phone.open(id);
  await phone.getByTestId("recovery").waitFor();
  await phone.at("investigation");
  await phone.getByTestId("what-changed").waitFor();
  ok("phone: nothing is wider than the page", (await phone.evaluate(() => document.documentElement.scrollWidth)) <= 390);
  await phone.shot("57-story-phone", "[data-testid=what-changed]");
  const [file] = await Promise.all([owner.waitForEvent("download"), owner.getByRole("link", { name: "Report (Markdown)" }).first().click()]);
  await file.saveAs(`${DIR}/story-report.md`);
  ok("the report has the final status", fs.readFileSync(`${DIR}/story-report.md`, "utf8").includes("**Recovered**"));
  ok("no error in the browser", ![dev, owner, phone].some((x) => x.errors.length));
  ok(`incident ${id}`);
} catch (e) { bad++; console.log(`FAIL stopped: ${e.message.slice(0, 700)}`); }
await browser.close();
process.exit(bad ? 1 : 0);
