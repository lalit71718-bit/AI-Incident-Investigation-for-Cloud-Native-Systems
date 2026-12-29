// The Workbench in a real browser, against real servers and a real database. See README.md in this folder.
// Usage: node harness/browser/check.mjs WEB_URL SEED.json SCREENSHOT_DIR PART...     Parts: flow roles decisions data phone pages remediation storage
import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const [WEB, SEED, DIR, ...parts] = process.argv.slice(2);
const seed = JSON.parse(fs.readFileSync(SEED, "utf8"));
const browser = await chromium.launch();
let bad = 0;
const ok = (what, value = true) => { if (!value) bad++; console.log(`${value ? "ok  " : "FAIL"} ${what}`); };
/** Every part of the workbench has its own page. "#timeline ol" is on the page of "#timeline". */
/** Our own lists: open the last one with this name and take an option. */
async function choose(p, label, value) {
  await p.getByRole("button", { name: new RegExp(`^${label.replace(/[?]/g, "\\?")}: `) }).last().click();
  await p.locator(`[role=listbox]:not([hidden]) [role=option][data-value="${value}"]`).click();
}
const PAGE = { "#incidents": "", "#overview": "", "#service-map": "/service-map", "#timeline": "/timeline", "#investigation": "/investigation", "#evidence": "/evidence", "#ai-agent": "/ai-agent", "#approvals": "/approval", "#remediation": "/remediation", "#related": "/related", "#audit-log": "/audit-log", "#evaluation": "/evaluation" };
async function go(page, sel) {
  const part = PAGE[/^#[a-z-]+/.exec(sel)?.[0]], to = `/workbench${part}`;
  if (part === undefined || new URL(page.url()).pathname === to) return page;
  await page.evaluate((u) => window.next.router.push(u + window.location.search), to); // like a click in the sidebar, which is closed on a phone
  await page.waitForURL((u) => u.pathname === to);
  await page.locator(sel.split(" ")[0]).first().waitFor({ timeout: 8000 }).catch(() => {}); // some parts are not there on purpose
  return page;
}
const shot = async (page, name, sel) => { if (sel) await go(page, sel); await (sel ? page.locator(sel) : page).screenshot({ path: `${DIR}/${name}.png`, ...(sel ? {} : { fullPage: false }) }); };

async function as(name, options = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, timezoneId: "Asia/Kolkata", ...options });
  if (name) await ctx.addCookies([{ name: "aegis_session", value: seed.sessions[name], url: WEB }]);
  const page = await ctx.newPage();
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/status of (4\d\d|503)/.test(m.text())) page.errors.push(m.text()); });
  return page;
}
async function open(page, id) {
  if (!page.url().includes("/workbench")) await page.goto(`${WEB}/workbench`);
  await page.locator(`#incident-bar [data-value="${id}"][role=option]`).waitFor({ state: "attached" });
  if ((await page.locator("#incident-bar button[aria-haspopup]").getAttribute("data-value")) !== id) {
    await page.locator("#incident-bar button[aria-haspopup]").click();
    await page.locator(`#incident-bar [data-value="${id}"][role=option]`).click();
  }
  await page.waitForFunction((x) => new URL(window.location.href).searchParams.get("incident") === x, id);
  await go(page, "#overview");
}
/** The newest investigation is on the page. */
const ready = async (page) => { await go(page, "#timeline"); await page.locator("#timeline ol li").first().waitFor({ timeout: 20000 }); };
const text = async (page, sel) => { await go(page, sel); return page.locator(sel).innerText(); };
const press = async (page, sel, name) => { await go(page, sel); await page.locator(sel).getByRole("button", { name }).first().click(); };

/** Rules that can be checked by a program: names of controls, labels, headings, page width, focus. */
async function accessible(page, where) {
  const r = await page.evaluate((screen) => {
    const seen = (e) => e.checkVisibility() && e.getClientRects().length > 0;
    const inside = (what) => [...document.querySelector("main, [role=main]").querySelectorAll(what)]; // the pages of the platform have role=main
    const name = (e) => (e.getAttribute("aria-label") || e.innerText || e.title || "").trim();
    const parse = (c) => (c.match(/[\d.]+/g) ?? []).map(Number);
    const lum = ([r, g, b]) => { const f = [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
    const over = (a, b) => { const k = a[3] ?? 1; return [0, 1, 2].map((i) => a[i] * k + b[i] * (1 - k)); };
    const ground = (e) => { const all = []; for (let x = e; x; x = x.parentElement) { const c = parse(getComputedStyle(x).backgroundColor); if (c.length && c[3] !== 0) { all.push(c); if ((c[3] ?? 1) === 1) break; } } return all.reverse().reduce((under, c) => over(c, under), [236, 232, 220]); };
    const weak = [];
    for (const e of inside("*")) {
      if (!seen(e) || e.closest("svg, [aria-hidden=true]") || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || e.closest(":disabled")) continue;
      const s = getComputedStyle(e), bg = ground(e); let k = 1; for (let x = e; x; x = x.parentElement) k *= +getComputedStyle(x).opacity;
      const c = parse(s.color), fg = over([c[0], c[1], c[2], (c[3] ?? 1) * k], bg), [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x), ratio = (a + 0.05) / (b + 0.05);
      const large = parseFloat(s.fontSize) >= 24 || (parseFloat(s.fontSize) >= 18.66 && +s.fontWeight >= 700);
      if (ratio < (large ? 3 : 4.5)) weak.push(`${ratio.toFixed(2)} ${e.textContent.trim().slice(0, 40)}`);
    }
    const heads = [...inside("h1, h2, h3, h4, h5")].filter(seen).map((h) => +h.tagName[1]);
    return {
      unnamed: [...document.querySelectorAll("button, a, summary, [role=button]")].filter((e) => seen(e) && !name(e)).map((e) => e.outerHTML.slice(0, 160)),
      unlabelled: [...document.querySelectorAll("input, select, textarea")].filter((e) => seen(e) && !e.labels?.length && !e.getAttribute("aria-label")).length,
      ids: [...document.querySelectorAll("[id]")].map((e) => e.id).filter((x, i, a) => a.indexOf(x) !== i),
      jumps: heads.filter((h, i) => i && h - heads[i - 1] > 1).length,
      tables: [...inside("table")].filter((t) => seen(t) && !t.querySelector("th")).length,
      small: [...inside("button, a, select")].filter(seen).filter((e) => { const b = e.getBoundingClientRect(); return !e.matches('a[href="#main"]:not(:focus)') /* hidden until a keyboard reaches it */ && (b.height < 24 || b.width < 24) && getComputedStyle(e).display !== "inline"; }).map((e) => name(e).slice(0, 30)),
      // not innerWidth: a phone makes that as wide as the content
      wide: document.documentElement.scrollWidth - screen, weak: [...new Set(weak)],
      over: [...document.querySelectorAll("body *")].filter((e) => { if (!seen(e) || e.getBoundingClientRect().right <= screen + 1) return false; for (let x = e.parentElement; x; x = x.parentElement) if (["auto", "scroll", "hidden"].includes(getComputedStyle(x).overflowX)) return false; return true; }).slice(0, 12).map((e) => `${e.tagName} ${Math.round(e.getBoundingClientRect().right)} ${String(e.className).slice(0, 70)}`),
    };
  }, page.viewportSize().width);
  ok(`${where}: no unnamed control, unlabelled field, repeated id, skipped heading level or table without headers`, !r.unnamed.length && !r.unlabelled && !r.ids.length && !r.jumps && !r.tables);
  ok(`${where}: text contrast at least 4.5 to 1`, !r.weak.length);
  ok(`${where}: targets at least 24 pixels`, !r.small.length);
  ok(`${where}: the page is not wider than the screen`, r.wide <= 0 && !r.over.length);
  if (r.unnamed.length || r.unlabelled || r.ids.length || r.jumps || r.tables || r.weak.length || r.small.length || r.wide > 0 || r.over.length) console.log("    ", JSON.stringify(r));
}

const PARTS = {
  /** From the sign-in to the confirmed cause, through the form, as the owner. */
  async flow() {
    const p = await as(null);
    await p.goto(`${WEB}/login`);
    await p.fill("input[type=email]", "owner@example.com");
    await p.fill("input[type=password]", seed.password);
    await p.keyboard.press("Enter");
    await p.waitForURL(/dashboard|workbench/);
    await p.goto(`${WEB}/workbench`);
    await p.getByRole("button", { name: "Report a problem yourself" }).click();
    await p.locator("#incidents form [role=option]", { hasText: "staging" }).waitFor({ state: "attached" });
    const local = (iso) => p.evaluate((x) => { const d = new Date(x); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); }, iso);
    await p.getByLabel("Title").fill("Checkout errors on the shop");
    await p.getByLabel("Alerts (one per line)").fill("order-service: error rate high");
    await choose(p, "How serious is it?", "critical");
    await choose(p, "Environment and kind of data", "staging|synthetic");
    await p.getByLabel("Began").fill(await local(seed.start));
    await p.getByLabel("Ended").fill(await local(seed.end));
    ok("the form shows the entered local time also in UTC", (await text(p, "#incidents form")).includes(`= ${seed.start.slice(0, 10)} ${seed.start.slice(11, 19)} UTC`));
    await shot(p, "01-new-incident", "#incidents");
    await p.getByRole("button", { name: "Save the incident" }).click();
    await p.getByText("Saved. You can run the investigation now.").waitFor();
    await p.locator("#overview h2", { hasText: "Checkout errors on the shop" }).waitFor();
    let o = await text(p, "#overview");
    ok("overview before a run: company, environment, severity, UTC time, not investigated", ["Acme Shop", "staging", "Critical", seed.start.slice(11, 19), "Nobody has looked for the cause yet", "Test data."].every((x) => o.includes(x)));
    const began = Date.now();
    await go(p, "#overview").then(() => p.getByRole("button", { name: "Find the cause" }).click());
    await ready(p);
    console.log(`     run and page ready after ${Date.now() - began} ms`);
    o = await text(p, "#overview");
    ok("overview after the run: status, telemetry per service, history, trace coverage", ["Likely cause found, waiting for a person", "payment-service", "Earlier results (1)", "The stored traces cover about"].every((x) => o.includes(x)));
    const i = await text(p, "#investigation");
    ok("observed, suspected, confirmed and acknowledged are four separate boxes", ["What AEGIS saw", "Likely cause", "Not confirmed", "What a person says", "Nobody has confirmed a cause.", "Seen by the team", "0 of 6 seen."].every((x) => i.includes(x)));
    ok("candidates with points, confidence in words, for, against and alternatives", ["80 of 100 points", "Likely cause, how sure: high", "Why yes", "Why not", "Other explanation", "not the chance of being right"].every((x) => i.includes(x)));
    ok("confidence is never a percentage", !/(confidence|how sure)[^.\n]{0,20}\d+ ?%/i.test(i));
    await p.locator("#investigation summary", { hasText: "order-service" }).click();
    ok("an alternative says why it is not named", (await text(p, "#investigation")).includes("points behind payment-service"));
    const m = await text(p, "#service-map");
    ok("impact: cause, direct, indirect and no fault", ["Likely cause (1)", "Has trouble because of it (1)", "Also has trouble (1)", "No problem seen (2)"].every((x) => m.includes(x)));
    await p.locator("#service-map svg [role=button]", { hasText: "order-service" }).press("Enter");
    ok("a service of the map opens with the keyboard", (await text(p, "#service-map [role=status]")).includes("It calls payment-service"));
    const t = await text(p, "#timeline");
    ok("timeline: first signal, logs, traces, recovery not shown, distance from the start", ["First sign", "Message", "Failed request", "We cannot see that it works again", "+5 s"].every((x) => t.includes(x)));
    // from a sentence to the original record and to the trace
    await go(p, "#investigation");
    const chip = p.locator('#investigation section[aria-label="Observed facts"] button[aria-label^="Open evidence R"]').first();
    if (!(await chip.count())) await p.locator('#investigation section[aria-label="Observed facts"] button[aria-label$="more"]').first().click();
    await chip.click();
    const d = p.locator("dialog[open]");
    ok("an item shows its values, checksum and formula", /SHA-256 of the original/.test(await d.innerText()));
    await shot(p, "05-evidence-item");
    await d.getByRole("button", { name: /^Record \d+/ }).first().click();
    await d.getByText("Happened").waitFor();
    ok("the original record is shown as received", (await d.innerText()).includes("arrived"));
    await shot(p, "06-original-record");
    await p.keyboard.press("Escape");
    ok("Escape closes the item and gives the focus back", (await d.count()) === 0 && (await p.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? "")).startsWith("Open evidence"));
    await go(p, "#evidence");
    await p.locator("#evidence button", { hasText: /^Traces \s*\(/ }).click();
    await p.locator("#evidence tbody button").first().click();
    await d.getByRole("button", { name: /^Full trace/ }).first().click();
    await d.getByRole("region", { name: "Spans" }).waitFor();
    ok("the full trace opens from the evidence", (await d.innerText()).includes("payment-service"));
    await shot(p, "07-full-trace");
    await d.getByRole("button", { name: "Close" }).click();
    await go(p, "#evidence");
    await p.locator("#evidence summary", { hasText: "How it is protected" }).click();
    const e = await text(p, "#evidence");
    ok("snapshot integrity: checksum checked, times, size, rules", ["Checksum correct", "Data read at", "KB", "2.2-scoring-1"].every((x) => e.includes(x)) && /[0-9a-f]{64}/.test(e));
    await go(p, "#overview");
    await p.evaluate(() => window.scrollTo(0, 0));
    await shot(p, "02-overview");
    await shot(p, "03-investigation", "#investigation");
    await shot(p, "04-service-map", "#service-map");
    await shot(p, "08-timeline", "#timeline");
    await shot(p, "09-saved-evidence", "#evidence");
    for (const sel of ["#overview", "#service-map", "#timeline", "#investigation", "#evidence", "#approvals", "#audit-log", "#evaluation"]) { await go(p, sel); await p.locator(sel).waitFor(); await accessible(p, `Workbench, ${sel}`); }
    // every page can be reached with the mouse, in the order in which an incident is worked on
    await go(p, "#incidents");
    const seen = [];
    for (;;) { seen.push(await p.locator("h1").innerText()); const next = p.getByRole("navigation", { name: "Previous and next page" }).getByRole("link", { name: /^Next/ }); if (!(await next.count())) break; const from = p.url(); await next.click(); await p.waitForURL((u) => u.href !== from && u.searchParams.has("incident")); }
    ok(`"Next" leads through all pages: ${seen.join(", ")}`, seen.length === 10 && new Set(seen).size === 10);
    await p.getByRole("navigation").getByRole("link", { name: "Service map", exact: true }).first().click();
    await p.locator("#service-map").waitFor();
    ok("the sidebar opens a page, and the incident stays", (await p.locator("h1").innerText()) === "Service map" && new URL(p.url()).searchParams.get("incident") === (await p.locator("#incident-bar button[aria-haspopup]").getAttribute("data-value")));
    await p.reload();
    await p.locator("#service-map svg").first().waitFor();
    const pick = p.locator("#incident-bar button[aria-haspopup]");
    await pick.focus(); await p.keyboard.press("ArrowDown"); await p.keyboard.press("ArrowDown");
    const under = await p.evaluate(() => document.querySelector("#incident-bar [role=listbox]").getBoundingClientRect().top >= document.querySelector("#incident-bar button[aria-haspopup]").getBoundingClientRect().bottom);
    await p.keyboard.press("Escape");
    ok("the list of incidents opens below its field, by keyboard, and Escape gives the focus back", under && (await pick.getAttribute("aria-expanded")) === "false" && (await pick.evaluate((e) => e === document.activeElement)));
    ok("after a reload the same page shows the same incident", (await p.locator("h1").innerText()) === "Service map" && (await text(p, "#service-map")).includes("payment-service"));
    // acknowledge, then confirm
    await go(p, "#approvals");
    await p.getByRole("button", { name: /^I have seen it/ }).first().click();
    await p.locator("#approvals").getByText("Seen", { exact: true }).waitFor();
    await go(p, "#investigation");
    await p.getByText("1 of 6 seen.").waitFor();
    ok("acknowledging confirms no cause", (await text(p, "#investigation")).includes("Nobody has confirmed a cause.") && (await p.getByRole("button", { name: "Approve the practice run" }).count()) === 0);
    await press(p, "#approvals", "Yes, this is the cause");
    await p.getByText("Diagnosis confirmed:").first().waitFor();
    ok("a confirmed cause is shown with the person", (await text(p, '#investigation section[aria-label="Conclusion of a person"]')).includes("owner@example.com") && (await text(p, "#overview")).includes("Cause confirmed by a person"));
    await shot(p, "10-confirmed", "#investigation section[aria-label='Conclusion of a person']");
    await p.reload();
    await open(p, seed.ids.pasted);
    await go(p, "#overview").then(() => p.getByRole("button", { name: "Find the cause" }).click());
    await p.locator("#investigation").getByText("Fixed rules, no AI").first().waitFor();
    for (const sel of ["#timeline", "#related", "#ai-agent"]) { await go(p, sel); ok(`pasted text: the page of ${sel} says why it is empty`, (await p.locator(sel).count()) === 0 && (await p.getByText("only with data from the app").count()) === 1); }
    ok("pasted text still works as before, without timeline and related incidents", (await text(p, "#evidence")).includes("ERROR timeout"));
    for (const [path, word] of [["dashboard", "Acme Shop"], ["telemetry", "Services ("], ["company", "Acme Shop"], ["", "AEGIS"]]) { await p.goto(`${WEB}/${path}`); await p.getByText(word).first().waitFor({ state: "attached" }); ok(`the page /${path} still opens`); }
    ok("no error in the browser", !p.errors.length); if (p.errors.length) console.log(p.errors);
  },

  /** Recommendation, roles, approval, rejection and dry run. This server has no test shop, so nothing can be executed; live.mjs does that. */
  async remediation() {
    const badge = (p, word) => p.getByTestId("request").locator(".state", { hasText: new RegExp(word) }).first(); // the look of a state, not the same word in a sentence
    const box = "#remediation", req = (p) => p.getByTestId("request"), button = (p, name) => p.locator(box).getByRole("button", { name });
    const p = await as("owner");
    await open(p, seed.ids.healthy);
    await go(p, box);
    await p.locator(box).getByText("No fault was found, so there is nothing to repair.").waitFor();
    ok("no cause: no recommendation, but the reason", (await p.locator("[data-testid^=recommendation-]").count()) === 0);
    await shot(p, "30-remediation-insufficient", box);
    await open(p, seed.ids.database);
    await go(p, box);
    await p.getByTestId("recommendation-restore-database").waitFor();
    ok("a database gets dry runs only", !(await text(p, box)).includes("Yes, in the test shop") && (await text(p, box)).includes("Practice only"));
    await open(p, seed.ids.shared);
    await go(p, box);
    await p.getByTestId("recommendation-restart-service").waitFor();
    ok("before the cause is confirmed nothing can be requested", (await text(p, box)).includes("A person has to confirm the cause first.") && (await button(p, /^Request approval/).count()) === 0);
    await p.getByTestId("recommendation-restart-service").locator("summary").click();
    await p.getByTestId("recommendation-restart-service").getByRole("button", { name: /^Open evidence/ }).first().click();
    await p.locator("dialog[open]").waitFor();
    ok("a recommendation opens the saved evidence behind it", (await text(p, "dialog[open]")).length > 40);
    await p.locator("dialog[open]").getByRole("button", { name: "Close" }).click();
    await shot(p, "31-recommendations", box);
    await press(p, "#approvals", "Yes, this is the cause");
    await p.locator("#approvals").getByRole("link", { name: "Repair" }).waitFor();
    ok("the old command text is gone for stored telemetry", (await p.getByRole("button", { name: "Approve the practice run" }).count()) === 0 && !(await text(p, "#approvals")).includes("kubectl"));

    const d = await as("developer");
    await open(d, seed.ids.shared);
    await go(d, box);
    await d.getByTestId("recommendation-restart-service").getByRole("button", { name: /^Request approval/ }).click();
    await badge(d, "Pending approval").waitFor();
    ok("a developer can request, but not approve, reject or execute", (await button(d, /^(Approve|Reject|Repair now…)$/).count()) === 0 && (await text(d, box)).includes("Your role cannot approve or reject"));
    const a = await as("auditor");
    await open(a, seed.ids.shared);
    await go(a, box);
    await req(a).waitFor();
    ok("an auditor only reads", (await a.locator(box).getByRole("button").evaluateAll((all) => all.filter((b) => !/^Open evidence|more$/.test(b.getAttribute("aria-label") ?? b.innerText)).length)) === 0 && (await text(a, box)).includes("not ask for, approve or start a repair"));

    const s = await as("sre");
    await open(s, seed.ids.shared);
    await go(s, box);
    await req(s).waitFor();
    ok("an approval needs a reason", await button(s, "Approve").isDisabled());
    await req(s).getByLabel("Reason (needed)").fill("The evidence is clear");
    await button(s, "Approve").click();
    await badge(s, "Approved").waitFor();
    await badge(d, "Approved").waitFor({ timeout: 15000 });
    ok("the other person's page shows the approval by itself", true);
    ok("the approval shows the person, the reason and its end", await text(s, "[data-testid=request]").then((t) => ["sre@example.com", "The evidence is clear", "Valid until"].every((x) => t.includes(x))));
    ok("no execution before a dry run has passed", (await button(s, "Repair now…").count()) === 0 && (await text(s, box)).includes("It has to pass after the approval"));
    await button(s, "Dry run").click();
    await s.getByTestId("dry-run").waitFor();
    const t = await text(s, "[data-testid=dry-run]");
    ok("the dry run is called a simulation and says what is missing", t.includes("only practice, nothing was changed") && t.includes("Not possible now") && t.includes("No isolated test shop is connected"));
    ok("still no execution, because there is no test shop", (await button(s, "Repair now…").count()) === 0 && (await text(s, box)).includes("Dry runs only."));
    await s.locator(`${box} summary`, { hasText: "History of all incidents" }).click();
    await s.locator(`${box} [aria-label^="History of repairs"] tbody tr`).first().waitFor();
    ok("the history names the simulation", (await text(s, `${box} [aria-label^="History of repairs"]`)).includes("Dry run"));
    await shot(s, "32-approved-dry-run", box);
    await accessible(s, "Remediation");
    // the owner's page still shows the request before the approval
    await p.reload();
    await open(p, seed.ids.shared);
    await go(p, box);
    await req(p).waitFor();
    await req(s).getByLabel("Reason (needed)").fill("Not needed any more");
    await button(s, "Cancel request").click();
    await s.locator(`${box} summary`, { hasText: "Rejected and cancelled (1)" }).waitFor();
    await req(p).getByLabel("Reason (needed)").fill("Too late");
    await button(p, "Cancel request").click();
    await p.locator(`${box} [role=alert]`).waitFor();
    ok("a decision about something that changed meanwhile is refused", (await text(p, `${box} [role=alert]`)).includes("Somebody changed this request meanwhile"));
    await p.getByTestId("recommendation-restart-service").getByRole("button", { name: /^Request approval/ }).click();
    await badge(p, "Pending approval").waitFor();
    await req(p).first().getByLabel("Reason (needed)").fill("Wrong moment");
    await button(p, "Reject").click();
    await p.locator(`${box} summary`, { hasText: "Rejected and cancelled (2)" }).click();
    await badge(p, "Rejected").waitFor();
    ok("a rejected action offers nothing more", (await button(p, /^(Approve|Reject|Dry run|Repair now…)$/).count()) === 0);
    await shot(p, "33-rejected", box);
    await p.route("**/remediation", (r) => (r.request().method() === "GET" ? r.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: "The database is not available." }) }) : r.continue())); // changed on its way to the page
    await p.reload();
    await open(p, seed.ids.shared);
    await go(p, box);
    await p.locator(`${box} [role=alert]`, { hasText: "The database is not available." }).waitFor();
    ok("an error of the server is said", true);
    await p.unroute("**/remediation");

    for (const width of [390, 320]) {
      const m = await as("owner", { viewport: { width, height: 844 }, isMobile: true, hasTouch: true });
      await open(m, seed.ids.shared);
      await go(m, box);
      await m.getByTestId("recommendation-restart-service").locator("summary").click();
      await m.locator(`${box} summary`, { hasText: "Rejected and cancelled" }).click();
      const wide = await m.evaluate((w) => document.documentElement.scrollWidth - w, width);
      ok(`phone ${width}: nothing is wider than the page`, wide <= 0);
      if (width === 390) await shot(m, "34-remediation-phone", box);
    }
    await open(p, seed.ids.pasted);
    await go(p, box);
    await p.getByText("only with data from the app").waitFor();
    ok("pasted text has no remediation section", (await p.locator(box).count()) === 0);
    ok("no error in the browser", ![p, d, a, s].some((x) => x.errors.length)); for (const x of [p, d, a, s]) if (x.errors.length) console.log(x.errors);
  },

  async roles() {
    for (const role of ["owner", "admin", "manager", "sre", "developer", "auditor"]) {
      const p = await as(role), may = !["developer", "auditor"].includes(role);
      await open(p, seed.ids.partial);
      await ready(p);
      const n = (name) => p.getByRole("button", { name }).count();
      const run = await go(p, "#overview").then(() => p.getByRole("button", { name: "Find the cause" }).isEnabled());
      await go(p, "#approvals");
      await p.locator("#approvals section").first().waitFor();
      const see = { confirm: await n("Yes, this is the cause"), acknowledge: (await n(/^I have seen it/)) > 0 ? 1 : 0 };
      await open(p, seed.ids.late);
      await ready(p);
      await go(p, "#related");
      await p.locator("#related li").first().waitFor();
      see.accept = await n(/^Accept the relationship/); see.reject = await n(/^Reject the relationship/);
      ok(`${role}: sees ${may ? "the" : "no"} decision buttons and ${role === "auditor" ? "cannot" : "can"} run`, Object.values(see).every((v) => (v > 0) === may) && run === (role !== "auditor"));
      // the server decides on its own, whatever the page shows
      const answers = await p.evaluate(async ([org, a, b]) => {
        const send = async (url, body) => (await fetch(url, { method: "POST", headers: { "content-type": "application/json", "x-aegis-org": org }, body: JSON.stringify(body) })).status;
        return [await send(`/api/incidents/${a}/related/${b}`, { action: "accept", revision: 999 }), await send("/api/decisions", { incidentId: a, action: "confirm", investigationId: "00000000-0000-0000-0000-000000000000" }), await send("/api/investigate", { incidentId: "sub-none" })];
      }, [seed.org, seed.ids.late, seed.ids.early]);
      ok(`${role}: the server answers ${answers}`, may ? answers.join() === "409,409,404" : role === "developer" ? answers.join() === "403,403,404" : answers.join() === "403,403,403");
      if (role === "auditor") { await shot(p, "11-auditor-related", "#related"); await shot(p, "12-auditor-approvals", "#approvals"); }
      ok(`${role}: no error in the browser`, !p.errors.length);
      await p.context().close();
    }
    // the other company
    const p = await as("rival");
    await p.goto(`${WEB}/workbench`);
    await p.locator("#incident-bar [role=option]").first().waitFor({ state: "attached" });
    const list = await p.locator("#incident-bar [role=listbox]").textContent();
    ok("the other company sees only its own incidents and the samples", !/Checkout errors|Demo shop|False alarm/.test(list) && (await p.locator("#incident-bar [role=option]", { hasText: "RIVAL-SECRET" }).count()) === 1);
    await open(p, seed.ids.theirs);
    await ready(p);
    await go(p, "#related");
    await p.locator("#related section[aria-label=Suggestions]").waitFor();
    ok("its identical incident gets no suggestion from Acme", (await text(p, "#related")).includes("No suggestion."));
    const o = await as("owner");
    await o.goto(`${WEB}/workbench`);
    const got = await o.evaluate(async ([org, other, mine, theirs, run]) => {
      const get = async (u, h) => (await fetch(u, { headers: { "x-aegis-org": h } })).status;
      return [await get(`/api/incidents/${theirs}/runs`, org), await get(`/api/incidents/${theirs}/runs/${run}`, org), await get(`/api/incidents/${mine}/runs/${run}`, org), await get(`/api/incidents/${mine}/related/${theirs}`, org), await get(`/api/incidents/${theirs}/related`, org), await get(`/api/incidents/${theirs}/runs`, other)];
    }, [seed.org, seed.other, seed.ids.again, seed.ids.theirs, seed.rivalRun]);
    ok(`Acme asks for the other company's runs, evidence and relations: ${got}`, got.slice(0, 5).every((s) => s === 404) && got[5] >= 400);
    ok("the page of Acme never contains the other company's text", !(await o.content()).includes("RIVAL-SECRET"));
  },

  /** Duplicate, shared cause, similar, unrelated; accept, reject, reopen; two people at once; outdated pages. */
  async decisions() {
    const p = await as("sre"), q = await as("manager");
    await open(p, seed.ids.again);
    await ready(p);
    const first = p.locator("#related section[aria-label=Suggestions] > ul > li");
    await go(p, "#related");
    await first.first().waitFor();
    let r = await text(p, "#related");
    ok("suggestions: duplicate and shared cause, each with reasons and differences", ["Duplicate", "Same cause, two incidents", "What is the same", "What is different", "likeness is no proof"].every((x) => r.includes(x)));
    await shot(p, "13-related-duplicate", "#related");
    await p.locator('#related [aria-label="Evidence in the other incident"] button').first().click();
    await p.locator("dialog[open] dl").waitFor();
    ok("evidence of the other incident opens too", !(await text(p, "dialog[open]")).includes(`incident ${seed.ids.again},`));
    await p.keyboard.press("Escape");
    // two people have the same page open
    await open(q, seed.ids.again);
    await ready(q);
    await go(q, "#related");
    const shared = (page) => page.locator("#related li", { hasText: "Payment errors two hours ago" }).first();
    await shared(q).waitFor();
    await shared(p).getByLabel("Note (optional)").fill("Same shop release, another day");
    await shared(p).getByRole("button", { name: /^Reject/ }).click();
    await p.locator("#related section[aria-label=Rejected]").waitFor();
    ok("reject: the pair moves to Rejected with the person", (await text(p, "#related section[aria-label=Rejected]")).includes("sre@example.com"));
    await shared(q).getByRole("button", { name: /^Accept/ }).click();
    await q.locator("#related [role=alert]").waitFor();
    r = await text(q, "#related");
    ok("the second person is refused, sees why, and the list is loaded again", r.includes("already rejected by sre@example.com") && r.includes("nothing was decided") && (await q.locator("#related section[aria-label=Rejected]").count()) === 1);
    await shot(q, "14-second-person-refused", "#related [role=alert]");
    await go(p, "#overview").then(() => p.getByRole("button", { name: "Find the cause" }).click());
    await p.waitForURL((u) => u.pathname.endsWith("/investigation"));
    await go(p, "#overview");
    await p.getByText("Earlier results (2)").waitFor();
    await ready(p);
    await go(p, "#related");
    await p.locator("#related section[aria-label=Rejected]").waitFor();
    ok("after a new run the rejected pair stays rejected", (await p.locator("#related section[aria-label=Rejected] li", { hasText: "Payment errors two hours ago" }).count()) > 0);
    await shared(p).getByRole("button", { name: /^Reopen/ }).click();
    await p.getByText("Reopened and written").waitFor();
    await shared(p).getByRole("button", { name: /^Accept/ }).click();
    await p.locator("#related section[aria-label=Accepted]").waitFor();
    ok("reopen, then accept; the audit log has all of it", await text(p, "#audit-log").then((all) => ["Related rejected", "Related reopened", "Related accepted", "Same shop release, another day"].every((x) => all.includes(x))));
    await go(p, "#related");
    await p.locator("#related section[aria-label=Accepted]").waitFor();
    await shot(p, "15-accepted", "#related");
    // the manager's page still shows the first run
    await press(q, "#approvals", "Yes, this is the cause");
    await q.getByText("There is a newer investigation").first().waitFor();
    await go(q, "#investigation");
    await q.getByText("You are looking at an older result").waitFor();
    ok("a decision about an outdated investigation is refused, and the page says so", (await q.getByRole("button", { name: "Yes, this is the cause" }).count()) === 0);
    await shot(q, "16-outdated-investigation", "#investigation");
    await q.locator("#investigation").getByRole("button", { name: "Show the newest" }).click();
    await go(q, "#approvals");
    await q.getByRole("button", { name: "Yes, this is the cause" }).waitFor();
    await go(q, "#overview");
    await q.locator("#overview button[aria-pressed=false]").first().click();
    await go(q, "#investigation");
    await q.getByText("You are looking at an older result").waitFor();
    ok("an earlier investigation opens from the history, only to read", !(await text(q, "#approvals")).includes("Not checked yet") && (await q.locator("#approvals").getByRole("button", { name: /^(Yes, this is|Enter another cause|No, this is wrong|I have seen it)/ }).count()) === 0);
    // similar, unrelated, not comparable
    await open(p, seed.ids.late);
    await ready(p);
    await go(p, "#related");
    await first.first().waitFor();
    r = await text(p, "#related");
    ok("similar: another suspected cause is said", r.includes("Similar, two incidents") && r.includes("Their suspected causes differ"));
    await shot(p, "17-related-similar", "#related");
    await open(p, seed.ids.again);
    await go(p, "#related");
    await choose(p, "Other incident", seed.ids.database);
    await p.getByRole("button", { name: "Compare", exact: true }).click();
    await p.getByTestId("compared").waitFor();
    ok("unrelated incidents can be compared, with reasons, and nothing is saved", await text(p, "[data-testid=compared]").then((c) => ["Not related", "Different suspected services", "not saved"].every((x) => c.includes(x))));
    await shot(p, "18-compare-unrelated", "[data-testid=compared]");
    await choose(p, "Other incident", seed.ids.healthy);
    await p.getByRole("button", { name: "Compare", exact: true }).click();
    await p.getByText("These two cannot be compared.").waitFor();
    ok("two that cannot be compared say why", (await text(p, "[data-testid=compared]")).includes("named no suspected cause"));
    ok("no error in the browser", !p.errors.length && !q.errors.length); if (p.errors.length + q.errors.length) console.log(p.errors, q.errors);
  },

  /** Missing, incomplete, insufficient, healthy, late, damaged and unreachable. */
  async data() {
    const p = await as("owner");
    await open(p, seed.ids.partial);
    await ready(p);
    const o = await text(p, "#overview");
    ok("missing telemetry and incomplete traces are said in the overview", ["✕ Missing", "No data does not mean that all is well", "Request paths with a missing step:"].every((x) => o.includes(x)));
    await shot(p, "19-incomplete-telemetry", "#overview");
    ok("what the data cannot show is said in the timeline", (await text(p, "#timeline")).includes("What the data cannot show"));
    await open(p, seed.ids.memory);
    await ready(p);
    ok("insufficient evidence: no cause, the missing condition, no confirm button", /None named|no cause named/i.test(await text(p, "#investigation")) && (await text(p, "#investigation")).includes("What would help") && (await go(p, "#approvals").then(() => p.getByRole("button", { name: "Enter the cause yourself" }).waitFor())) === undefined && (await p.getByRole("button", { name: "Yes, this is the cause" }).count()) === 0);
    await shot(p, "20-insufficient-evidence", "#investigation");
    await open(p, seed.ids.healthy);
    await ready(p);
    ok("no fault found is said, without a claim of health", (await text(p, "#investigation")).includes("None: no fault was found.") && (await text(p, "#service-map")).includes("not a proof that it is healthy"));
    // the AI agent: this server has no key, so its answers are made here
    const agent = async (body) => { await p.unroute("**/agent"); await p.route("**/agent", (r) => r.fulfill({ json: body })); await p.reload(); await go(p, "#ai-agent"); await p.locator("#ai-agent").getByText(/You decide|About this answer/).first().waitFor(); };
    const last = { id: "x", state: "done", problem: null, at: "2026-12-28T17:00:00Z", model: "made-for-this-check", requests: 1, investigationId: "x" };
    const cause = (service, kind, text) => ({ service, kind, confidence: "high", why: "Because.", supported: true, evidence: [{ id: "A1", text }] });
    const report = { summary: "Something broke.", affected: ["payment-service", "order-service"], missing: ["Logs"], removed: 0, namesChange: true, numbers: ["4711 ms"], agreement: "different", causes: [cause("payment-service", "errors", "payment-service: 18 of 62 requests failed (before: 0%)")], steps: [{ what: "Restart it", why: "It may help.", needsApproval: true }] };
    await go(p, "#ai-agent");
    await p.locator("#ai-agent").getByText(/You decide|About this answer/).first().waitFor();
    const agentText = await text(p, "#ai-agent");
    ok("AI agent without a key: the page says so and explains itself", ["switched off here", "You decide"].every((x) => agentText.includes(x)));
    await agent({ whyNot: null, last: null });
    ok("AI agent before a question: how it works, and one button", (await text(p, "#ai-agent")).includes("It can change nothing by itself") && (await p.getByRole("button", { name: "Ask the AI agent" }).count()) === 1);
    await agent({ whyNot: null, last: { ...last, report } });
    ok("AI agent: cause, proof in plain words, approval, disagreement and both warnings", await text(p, "#ai-agent").then((t) => ["The problem most likely starts in", "18 of 62 requests to payment-service failed", "29%", "Needs approval by a person first", "They disagree", "hint, not a proof", "4711 ms", "It can be wrong"].every((x) => t.includes(x))));
    await accessible(p, "AI agent with an answer");
    await shot(p, "44-agent", "#ai-agent");
    await agent({ whyNot: null, last: { ...last, report: { ...report, causes: [], affected: [], agreement: "both open", namesChange: false, numbers: [] } } });
    ok("AI agent without a cause says so", (await text(p, "#ai-agent")).includes("No clear cause yet"));
    await p.unroute("**/agent");
    // answers changed on the way to the page: cases that the server produces only after days or by damage
    const change = async (f, id = seed.ids.partial) => { await p.route("**/runs/*", async (r) => { const x = await r.fetch(); const j = await x.json(); f(j); await r.fulfill({ json: j }); }); await p.reload(); await open(p, id); };
    await change((j) => { j.lateRecords = 12; j.snapshot.content.scope.preliminary = true; j.snapshot.content.noLongerStored = ["earlier: logs"]; const c = j.snapshot.content.coverage.find((c) => c.window === "incident"); c.status = "no longer stored"; });
    await ready(p);
    const l = await text(p, "#overview");
    ok("late, preliminary and expired data are said (answer changed for this check)", ["12 record(s) for these times arrived after", "Preliminary:", "Deleted: a part", "✕ Deleted"].every((x) => l.includes(x)));
    await p.unroute("**/runs/*");
    await change((j) => { j.snapshot.checksumOk = false; j.snapshot.content = null; });
    await go(p, "#evidence");
    await p.getByText("Checksum wrong").waitFor();
    await go(p, "#approvals");
    const confirm = await p.getByRole("button", { name: "Yes, this is the cause" }).count();
    await go(p, "#timeline");
    ok("damaged evidence is not shown and cannot be confirmed (answer changed for this check)", confirm === 0 && (await p.locator("#timeline ol").count()) === 0);
    await shot(p, "21-checksum-wrong", "#evidence");
    await p.unroute("**/runs/*");
    await p.route("**/api/telemetry/records/*", (r) => r.fulfill({ status: 404, json: { error: "Not found." } }));
    await p.reload();
    await open(p, seed.ids.partial);
    await ready(p);
    await go(p, "#evidence");
    await p.locator("#evidence button", { hasText: "Original records" }).click();
    await p.locator("#evidence tbody button").first().click();
    await p.locator("dialog[open]").getByRole("button", { name: /^Record/ }).first().click();
    await p.locator("dialog[open]").getByText("This record is no longer stored").waitFor();
    ok("an original that was deleted meanwhile is said (answer changed for this check)");
    ok("no error in the browser", !p.errors.length); if (p.errors.length) console.log(p.errors);
  },

  async phone() {
    for (const [name, width, height] of [["phone", 390, 844], ["small phone", 320, 640], ["tablet", 820, 1180]]) {
      const p = await as("owner", { viewport: { width, height }, hasTouch: true, isMobile: width < 500 });
      await open(p, seed.ids.again);
      await ready(p);
      for (const s of Object.keys(PAGE).filter((x) => x !== "#overview")) { await go(p, s); await p.locator(s).first().waitFor(); if (s === "#related") await p.locator("#related li").first().waitFor(); if (s === "#remediation") await p.getByTestId("recommendation-restart-service").first().waitFor(); await accessible(p, `${name}, ${s}`); }
      if (name === "phone") {
        await go(p, "#overview");
        await shot(p, "22-phone-top");
        for (const [n, s] of [["23-phone-timeline", "#timeline"], ["24-phone-related", "#related"], ["25-phone-cause", "#investigation"]]) { await go(p, s); await shot(p, n); }
        await go(p, "#service-map");
        await p.locator("#service-map svg").first().waitFor();
        ok("phone: the service map starts at the suspected cause", await p.evaluate(() => { const box = document.querySelector('#service-map [aria-label^="Service map"]').getBoundingClientRect(), c = document.querySelector('#service-map svg [aria-label*="ikely cause"]').getBoundingClientRect(); return c.left >= box.left - 1 && c.right <= box.right + 1; }));
        await go(p, "#investigation");
        await p.locator('#investigation button[aria-label^="Open evidence"]').first().tap();
        await p.locator("dialog[open] dl").waitFor();
        ok("phone: evidence opens and fits", await p.evaluate(() => document.querySelector("dialog[open]").getBoundingClientRect().right <= screen.width));
        await shot(p, "26-phone-evidence");
      }
      if (name === "tablet") await shot(p, "27-tablet");
      await p.context().close();
    }
  },

  /** The other pages on small screens: nothing sticks out, and the browser reports no error. */
  async pages() {
    for (const [size, width, height] of [["phone", 390, 844], ["small phone", 320, 640], ["tablet", 820, 1180]]) {
      for (const [path, word, who] of [["", "AEGIS", null], ["login", "Sign in", null], ["dashboard", "Can you trust AEGIS?", "owner"], ["telemetry", "Services (", "owner"], ["company", "People (", "owner"], ["monitoring", "Who gets the alarm?", "owner"], ["rehearsal", "What do you want to rehearse?", "owner"], ["start", "Your team", "owner"]]) {
        const p = await as(who, { viewport: { width, height }, hasTouch: true, isMobile: width < 500 });
        await p.goto(`${WEB}/${path}`);
        await p.getByText(word).first().waitFor({ state: "attached" });
        await p.waitForTimeout(500);
        // also what a parent cuts off: a box of the page may not end outside the screen
        const wide = await p.evaluate((screen) => Math.max(document.documentElement.scrollWidth, ...[...document.querySelectorAll(":is(main, [role=main]) .panel")].filter((e) => e.checkVisibility()).map((e) => Math.floor(e.getBoundingClientRect().right))) - screen, width);
        ok(`${size}: /${path} is not wider than the screen, no error in the browser`, wide <= 0 && !p.errors.length);
        if (wide > 0 || p.errors.length) console.log("    ", wide, p.errors);
        await p.context().close();
      }
    }
    // A phone that opens a computer in the same Wi-Fi has no https, and then no clipboard. The page must say so.
    const p = await as("owner", { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await p.addInitScript(() => Object.defineProperty(Navigator.prototype, "clipboard", { get: () => undefined }));
    await p.goto(`${WEB}/telemetry`);
    await p.getByRole("tab", { name: "Connections" }).or(p.getByRole("button", { name: "Connections" })).first().click();
    await p.getByLabel("Name").fill(`Phone ${Date.now()}`);
    await p.getByLabel("Environment").last().fill("lab");
    await choose(p, "Kind of data", "synthetic");
    await p.getByRole("button", { name: "Create connection" }).click();
    await p.getByRole("button", { name: "Copy key" }).click();
    ok("phone without clipboard: \"Copy key\" says that it could not copy", await p.getByText("Could not copy. Select the key and copy it.").isVisible() && !p.errors.length);
    await p.goto(`${WEB}/company`);
    await p.getByLabel("Email").fill(`phone-${Date.now()}@example.com`);
    await p.getByRole("button", { name: "Create invitation link" }).click();
    await p.getByRole("button", { name: "Copy link" }).click();
    ok("phone without clipboard: \"Copy link\" says that it could not copy", await p.getByText("Could not copy. Select the link and copy it.").isVisible() && !p.errors.length);
    await p.context().close();
  },

  /** The amount of saved evidence is set by the caller (see README). WANT says which level it must be. */
  async storage() {
    const want = process.env.WANT, p = await as("rival");
    await open(p, seed.ids.theirs);
    await ready(p);
    await go(p, "#incidents");
    const box = p.locator("#incidents section[aria-label='Storage for saved evidence']");
    await box.waitFor();
    const t = await box.innerText();
    console.log("    ", t.replaceAll("\n", " | "));
    ok(`storage ${want}: the warning of the server is on the page`, t.includes({ notice: "Notice: More than 80%", strong: "Warning: The storage for saved evidence is almost full", full: "Warning: The storage for saved evidence of your company is full" }[want]));
    await shot(p, `28-storage-${want}`, "#incidents section[aria-label='Storage for saved evidence']");
    if (want === "full") {
      const before = (await text(p, "#overview")).match(/Earlier results \((\d+)/)[1];
      await go(p, "#overview").then(() => p.getByRole("button", { name: "Find the cause" }).click());
      await p.locator("[role=alert]", { hasText: "a new telemetry investigation cannot be saved" }).waitFor();
      await ready(p);
      ok("full: the run is refused with a clear message, and earlier results stay", (await text(p, "#overview")).includes(`Earlier results (${before}`) && !(await text(p, "#incidents")).includes("Try again"));
      await shot(p, "29-storage-full-refused", "#incidents");
    }
  },
};

for (const part of parts) {
  console.log(`\n== ${part}`);
  try { await PARTS[part](); } catch (e) { bad++; console.log(`FAIL ${part} stopped: ${e.message.slice(0, 600)}`); }
}
await browser.close();
process.exit(bad ? 1 : 0);
