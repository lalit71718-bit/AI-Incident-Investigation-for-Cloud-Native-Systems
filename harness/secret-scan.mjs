// Usage: node harness/secret-scan.mjs [--history]   Fails if a tracked file (or, with --history, any commit) holds something shaped like a secret.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

const RULES = [
  ["Google API key", /AIza[0-9A-Za-z_-]{35}/],
  ["AWS access key id", /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/],
  ["GitHub token", /\bgh[pousr]_[A-Za-z0-9]{36}/],
  ["private key block", /-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/]{40}/],
  ["live payment key", /\b[sr]k_live_[0-9A-Za-z]{24,}/],
  // a real password in a database URL (two documented throwaway passwords are allowed: local development and the test shop in lab/)
  ["database URL with password", /postgres(?:ql)?:\/\/[^\s/:@"'`<>$]+:(?!aegis_local_dev_only@|shop_lab_only@|password@|\*+@)[^\s/@"'`<>$\[\\{]{8,}@(?!localhost|127\.0\.0\.1|db[:\/])/i],
  ["env file with a value", /^[ \t]*(?:GEMINI|GOOGLE)_API_KEY=(?!\$|<|\s|$|["']?$)[A-Za-z0-9_-]{20,}/m],
];

const git = (...args) => execFileSync("git", args, { encoding: "utf8", maxBuffer: 512 * 1024 * 1024 });
const findings = [];
const check = (where, text) => {
  for (const [name, re] of RULES) if (re.test(text)) findings.push(`${where}: ${name}`); // the match itself is never printed
};

const files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0").filter(Boolean);
for (const f of files) {
  let text;
  try {
    text = readFileSync(f, "utf8");
  } catch {
    continue; // deleted but still indexed
  }
  check(f, text);
}
if (process.argv.includes("--history")) {
  for (const commit of git("rev-list", "--all").split("\n").filter(Boolean)) {
    check(`commit ${commit.slice(0, 7)}`, git("show", "--format=", "--unified=0", commit).replace(/^\+/gm, ""));
  }
}

if (findings.length) {
  console.error(`secret scan FAILED:\n${findings.join("\n")}`);
  process.exit(1);
}
console.log(`secret scan ok: ${files.length} files${process.argv.includes("--history") ? " and full history" : ""}`);
