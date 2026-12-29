// Connects a Node.js or Next.js app to AEGIS. Run it in the folder of the app:
//   node aegis-connect.mjs --to <address> --as <name of the environment> --key <connection key>
// What it does: checks the key, installs the free OpenTelemetry helper, adds one small file, changes the start command
// and saves the settings in a file that git ignores. It sends nothing about your code to anyone.
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const HELPER = "aegis.cjs";
const MANAGERS = [["pnpm-lock.yaml", "pnpm", "add"], ["yarn.lock", "yarn", "add"], ["bun.lock", "bun", "add"], ["bun.lockb", "bun", "add"]];

/** The same rule as on the AEGIS website, so that a name is safe everywhere. */
export const cleanName = (name) => name.trim().toLowerCase().replace(/[^a-z0-9._]+/g, "-").replace(/^[-.]+|-+$/g, "").slice(0, 60);

/** The start command with the helper in front of the app; null when it does not start with node. */
export function withHelper(command) {
  if (command.includes(HELPER)) return command;
  const at = [...command.matchAll(/(^|[\s;&|])node(?=\s+\S)/g)].pop();
  if (!at) return null;
  const end = at.index + at[0].length;
  return `${command.slice(0, end)} --require ./${HELPER}${command.slice(end)}`;
}

/** Replaces the AEGIS lines of a settings file and leaves every other line alone. */
export function withSettings(old, settings) {
  const names = settings.map((l) => l.split("=")[0]);
  const kept = old.split(/\r?\n/).filter((l) => !names.includes(l.split("=")[0].trim()));
  while (kept.length && !kept.at(-1).trim()) kept.pop();
  return [...kept, ...settings, ""].join("\n");
}

export const helperFile = (service) => `// Sends the health data of this app to AEGIS, with OpenTelemetry. It does nothing without the settings.
// Settings: .env.aegis on your computer (never in git), the environment variables on your server.
const { existsSync } = require("node:fs");
const { join } = require("node:path");
const { pathToFileURL } = require("node:url");
const file = join(__dirname, ".env.aegis");
if (existsSync(file)) process.loadEnvFile(file);
if (process.env.OTEL_EXPORTER_OTLP_ENDPOINT) {
  const usual = { OTEL_SERVICE_NAME: ${JSON.stringify(service)}, OTEL_EXPORTER_OTLP_PROTOCOL: "http/protobuf", OTEL_TRACES_EXPORTER: "otlp", OTEL_METRICS_EXPORTER: "otlp", OTEL_LOGS_EXPORTER: "otlp" };
  for (const [name, value] of Object.entries(usual)) process.env[name] ??= value;
  // Apps that use "import" need this, or the helper cannot see their web framework and database.
  require("node:module").register("@opentelemetry/instrumentation/hook.mjs", pathToFileURL(require.resolve("@opentelemetry/auto-instrumentations-node/register")));
  require("@opentelemetry/auto-instrumentations-node/register");
  // The helper listens to the stop signal, and then Node.js does not stop by itself any more. If the app does not handle it, stop after the last data is sent.
  const helper = process.listenerCount("SIGTERM");
  const stop = () => { if (process.listenerCount("SIGTERM") <= helper + 1) setTimeout(() => process.exit(143), 2000).unref(); };
  process.on("SIGTERM", stop);
}
`;

export const nextFile = (service) => `import { registerOTel } from "@vercel/otel";

// Sends the health data of this app to AEGIS, with OpenTelemetry. It does nothing without the settings.
export function register() {
  if (process.env.OTEL_EXPORTER_OTLP_ENDPOINT) registerOTel({ serviceName: process.env.OTEL_SERVICE_NAME ?? ${JSON.stringify(service)} });
}
`;

class Stop extends Error {}
const say = (text) => console.log(text);

function options(args) {
  const o = {};
  for (let i = 0; i < args.length; i += 2) o[args[i].replace(/^--/, "")] = args[i + 1];
  if (!/^https?:\/\/\S+$/.test(o.to ?? "") || !/^[\w.-]+$/.test(o.as ?? "") || !/^[\w-]+$/.test(o.key ?? "")) throw new Stop("The command is not complete. Copy it again from the AEGIS website.");
  return o;
}

/** An empty message: AEGIS answers whether it knows the key, and stores nothing. */
async function checkKey(o) {
  let status;
  try {
    status = (await fetch(`${o.to}/v1/logs`, { method: "POST", headers: { authorization: `Bearer ${o.key}`, "content-type": "application/json" }, body: '{"resourceLogs":[]}', signal: AbortSignal.timeout(60_000) })).status;
  } catch { return say("! AEGIS did not answer. The set-up goes on, but check your internet connection."); }
  if (status === 401 || status === 403) throw new Stop("AEGIS does not accept this key. On the set-up page, make a new key and copy the command again. Nothing was changed.");
  say(status < 300 ? "✓ AEGIS accepts your key" : `! AEGIS answered with ${status}. The set-up goes on.`);
}

function readPackage(dir) {
  const path = join(dir, "package.json");
  if (!existsSync(path)) {
    const inside = readdirSync(dir, { withFileTypes: true }).filter((d) => d.isDirectory() && d.name !== "node_modules" && existsSync(join(dir, d.name, "package.json"))).map((d) => d.name);
    throw new Stop(inside.length ? `Your app is in a folder inside this one: ${inside.join(", ")}. Go into it (for example: cd ${inside[0]}) and run the same command there, once for every part.`
      : "There is no package.json here. Go into the folder of your app and run the command again. For other languages, choose another way on the set-up page.");
  }
  const text = readFileSync(path, "utf8");
  return { path, text, json: JSON.parse(text) };
}

function add(dir, packages) {
  const [, tool, word] = MANAGERS.find(([lock]) => existsSync(join(dir, lock))) ?? [null, "npm", "install"];
  say(`… Installing the free helper with ${tool}. This can take a minute.`);
  // One string and a shell, because npm is a .cmd file on Windows. Nothing in it comes from outside this file.
  const r = spawnSync([tool, word, ...packages].join(" "), { cwd: dir, shell: true, encoding: "utf8" });
  if (r.status !== 0) throw new Stop(`${tool} could not install the helper:\n${`${r.stderr || r.stdout}`.trim().split("\n").slice(-8).join("\n")}`);
  say("✓ Helper installed");
}

function ignore(dir, name) {
  const path = join(dir, ".gitignore");
  const old = existsSync(path) ? readFileSync(path, "utf8") : "";
  if (old.split(/\r?\n/).some((l) => [name, `/${name}`, ".env*", ".env.*", "*.local", ".env*.local"].includes(l.trim()) && (l.trim() !== "*.local" && l.trim() !== ".env*.local" || name.endsWith(".local")))) return;
  writeFileSync(path, `${old}${old && !old.endsWith("\n") ? "\n" : ""}${name}\n`);
}

function saveSettings(dir, name, o) {
  const path = join(dir, name);
  ignore(dir, name); // first, so that the key is never in a file that git can see
  writeFileSync(path, withSettings(existsSync(path) ? readFileSync(path, "utf8") : "", [
    `OTEL_EXPORTER_OTLP_ENDPOINT=${o.to}`, `OTEL_EXPORTER_OTLP_HEADERS=authorization=Bearer%20${o.key}`, `OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=${o.as}`,
  ]), { mode: 0o600 });
  say(`✓ Settings saved in ${name} (your secret key is in it, so git ignores this file)`);
}

function connectNext(dir, service, o) {
  const src = ["app", "pages"].some((d) => existsSync(join(dir, "src", d))) ? "src" : ".";
  const there = ["ts", "js", "mjs", "tsx", "jsx"].map((e) => join(src, `instrumentation.${e}`)).find((f) => existsSync(join(dir, f)));
  const mine = there && readFileSync(join(dir, there), "utf8").includes("AEGIS");
  if (there && !mine) throw new Stop(`Your app already has the file ${there}. Add registerOTel from "@vercel/otel" there yourself, or let your coding assistant do it. Nothing was changed.`);
  add(dir, ["@vercel/otel", "@opentelemetry/api"]);
  const file = there ?? join(src, `instrumentation.${existsSync(join(dir, "tsconfig.json")) ? "ts" : "js"}`);
  writeFileSync(join(dir, file), nextFile(service));
  say(`✓ File ${file} added`);
  saveSettings(dir, ".env.local", o);
  return "Start your app as always, for example: npm run dev";
}

function connectNode(dir, service, o) {
  const [major, minor] = process.versions.node.split(".").map(Number);
  if (major < 22 || (major === 22 && minor < 15)) throw new Stop(`The helper needs Node.js 22.15 or newer. You have ${process.versions.node}. Nothing was changed.`);
  add(dir, ["@opentelemetry/api", "@opentelemetry/auto-instrumentations-node"]);
  writeFileSync(join(dir, HELPER), helperFile(service));
  say(`✓ File ${HELPER} added`);
  saveSettings(dir, ".env.aegis", o);
  const p = readPackage(dir); // again, because the installation has changed it
  const scripts = { ...p.json.scripts };
  if (!scripts.start && existsSync(join(dir, "server.js"))) scripts.start = "node server.js"; // what npm start does without one
  const changed = ["start", "start:prod"].filter((name) => scripts[name] && withHelper(scripts[name]));
  if (!changed.length) return `! One step is left: AEGIS could not change your start command${scripts.start ? ` ("${scripts.start}")` : ""}. Start your app like this: node --require ./${HELPER} your-file.js`;
  for (const name of changed) {
    scripts[name] = withHelper(scripts[name]);
    say(`✓ Start command: npm run ${name} is now "${scripts[name]}"`);
  }
  p.json.scripts = scripts;
  writeFileSync(p.path, `${JSON.stringify(p.json, null, /^([ \t]+)"/m.exec(p.text)?.[1] ?? 2)}\n`);
  return `Start your app with: npm run ${changed.at(-1)}`;
}

export async function connect(dir, args) {
  const o = options(args);
  const { json } = readPackage(dir);
  const service = cleanName((json.name ?? "").replace(/^@[^/]+\//, "")) || cleanName(basename(resolve(dir))) || "my-app";
  await checkKey(o);
  const next = json.dependencies?.next || json.devDependencies?.next;
  const last = (next ? connectNext : connectNode)(dir, service, o);
  say(`\nDone. Your app has the name "${service}" in AEGIS.\n${last}\nThen use it a little. The set-up page shows when the first data arrives.\nIs it on a server? Push the changed files, and add the settings there. The set-up page shows how.`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    await connect(process.cwd(), process.argv.slice(2));
  } catch (e) {
    if (!(e instanceof Stop)) throw e;
    console.error(`✕ ${e.message}`);
    process.exitCode = 1;
  }
  if (basename(process.argv[1]) === "aegis-connect.mjs") unlinkSync(process.argv[1]); // the downloaded copy is not needed any more
}
