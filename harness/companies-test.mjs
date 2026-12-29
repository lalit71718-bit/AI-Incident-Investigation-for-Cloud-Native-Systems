// The list of companies: names that appear twice must be told apart. Usage: node harness/companies-test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { closedLine, companyItems } from "../lib/companies.ts";

const org = (id, name, more = {}) => ({ id, name, role: "owner", ...more });
const three = [org("1", "roshan"), org("2", "FraudScope", { created: "2026-12-28T22:48:20.9+00:00", site: "https://shop.example/" }), org("3", "fraudscope", { created: "2026-12-29T05:20:19+05:30", site: null })];

test("only companies with the same name get a second line", () => {
  assert.deepEqual(companyItems(three), [{ id: "1", label: "roshan" }, { id: "2", label: "FraudScope", hint: "shop.example · made 2026-12-28 22:48 UTC" }, { id: "3", label: "fraudscope", hint: "no website yet · made 2026-12-28 23:50 UTC" }]);
});
test("an older server without the time or the website does no harm", () => assert.equal(companyItems([org("1", "A"), org("2", "A", { created: "nonsense" })])[1].hint, "no website yet"));
test("a closed company says when it was closed", () => assert.equal(closedLine(org("1", "A", { site: "https://a.example/", closed: "2026-12-29T03:00:00+00:00" })), "a.example · closed 2026-12-29 03:00 UTC"));
