// Usage: node harness/secret-scan.mjs [--history]   Fails if a tracked file (or, with --history, any commit) holds something shaped like a secret.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

const RULES = [
  ["Google API key", /AIza[0-9A-Za-z_-]{35}/],
  ["AWS access key id", /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/],
  ["GitHub token", /\bgh[pousr]_[A-Za-z0-9]{36}/],
  ["private key block", /-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/]{40}/],
  ["live payment key", /\b[sr]k_live_[0-9A-Za-z]{24,}/],
  // a password in a database URL. Allowed are only exact pairs of documented throwaway password and host, and obvious placeholders.
  ["database URL with password", /postgres(?:ql)?(?:\+\w+)?:\/\/[^\s/:@"'`<>$]+:(?!aegis_local_dev_only@(?:localhost|127\.0\.0\.1|db)[:\/]|shop_lab_only@stock-db[:\/]|s3cretpw@db[:\/]|(?:password|pw|x|s3cret|postgres)@|\*+@|\.\.\.@)[^\s/@"'`<>$[\\{]+@/i],
  ["AEGIS connection key", /\baegis_it_(?!(.)\1{20})[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])/],
  ["Neon key or password", /\b(?:npg_[A-Za-z0-9]{10,}|napi_[A-Za-z0-9]{30,})/],
  ["Render key", /\brnd_[A-Za-z0-9]{24,}/],
  ["Vercel token", /\bvc[pkir]_[A-Za-z0-9]{24,}/],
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
