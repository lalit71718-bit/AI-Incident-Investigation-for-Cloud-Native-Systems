// Usage: node harness/gen-scenarios.mjs   Writes docs/SCENARIOS.md from harness/faults.json (so the docs cannot drift from the catalog).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const { faults } = JSON.parse(fs.readFileSync(path.join(here, "faults.json"), "utf8"));
const types = [...new Set(faults.map((f) => f.type))];
const rows = faults.map((f) => `| ${f.id} | ${f.type} | \`${f.flag}\` = ${f.variant} | ${f.rootCauseService} | ${f.expected} |`);
const md = `# Fault scenarios with known root causes

Generated from \`harness/faults.json\` by \`node harness/gen-scenarios.mjs\`. ${faults.length} faults across ${types.length} types (${types.join(", ")}), injected into the OpenTelemetry Demo with its feature flags.

**Status:** none of these has been executed live yet (Docker is available, the demo has not been started). Flag names are unverified against a real demo version. Until a fault has a collected run it is listed as "not evaluated" in every evaluation report.

| Fault | Type | Flag | Root-cause service (ground truth) | Expected symptom |
|---|---|---|---|---|
${rows.join("\n")}

## What a correct investigation should show

For every fault the scorer only checks that the root-cause service appears in the top 1 / top 3 ranked services. A good investigation additionally cites, from the bounded window:

- logs, metrics or spans **from the root-cause service itself** that show the expected symptom (column above), and
- the neutral change event ("Feature flag configuration changed"), which does not name the fault;
- not only symptoms in callers such as \`frontend\` or \`checkout\`, which are downstream effects.

Evidence is checked mechanically (the cited item must exist and belong to the cited service); whether it truly supports the claim is a human judgement in the workbench.

## Coverage and limits

- Types covered: ${types.join(", ")}. Four types on one demo application is a narrow coverage, not a general claim.
- Faults are single-cause and injected one at a time; concurrent faults, cascading failures and slow-burn degradations are not covered.
- Ground truth is the injected service name, not a human-labelled causal chain.
- The OpenTelemetry Demo is an open-source reference application, not a production system.
`;
fs.mkdirSync(path.join(here, "..", "docs"), { recursive: true });
fs.writeFileSync(path.join(here, "..", "docs", "SCENARIOS.md"), md);
console.log(`wrote docs/SCENARIOS.md (${faults.length} faults, ${types.length} types)`);
