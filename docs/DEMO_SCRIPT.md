# Demo script, feature by feature

One section per feature: how to check it, what to say, and what not to claim. A feature is added here only after it works in the platform.

## Feature 1: service map

![Service map](screenshots/05-service-map.png)

**What it does.** Shows which service called which, where calls failed, and the last service in the chain that shows trouble.

**Check it**
1. Open the workbench, choose *Checkout latency spike* and click **Run Investigation**.
2. Scroll to **Service map**. `frontend` and `checkoutservice` are pink, `paymentservice` is black and marked "Deepest trouble · changed".
3. Click `paymentservice`. The evidence behind its status is listed below the map.
4. Choose *Cart service restarts* and run again. `cartservice` should be the black box.

**Show it to the judges (about 40 seconds)**

| Do | Say |
|---|---|
| Point at the alerts | "The alerts blame checkout and the frontend." |
| Follow the pink arrows from left to right | "Failures travel from service to service. AEGIS follows the failed calls: frontend, checkout, payment." |
| Click the black box | "Payment is where the trouble stops. Here is the evidence, and its configuration was changed just before." |

**Likely questions**
- *Does AI draw this map?* No. Plain code builds it from the recorded calls, so it cannot be invented by the model.
- *Is the black box the root cause?* It is a hint. The diagnosis is separate, and a person confirms it.
- *Is this real data?* The two samples are synthetic and labelled "fixture". Use a freshly collected fault to show real data.

**Do not claim**
- That it improved diagnosis accuracy. That has not been measured.
- That it works on the ten faults collected in December 2026. They were recorded before calls were collected, so they show an incomplete map or none.

## Feature 2: guided investigation (SOP)

**What it does.** Every incident goes through the same seven checks: alerts, changes, service calls, metrics, requests, logs, then "cause or victim?". Plain code runs them. The first six findings go to Gemini with the telemetry. The seventh tests Gemini's answers against the service map. If its first answer looks like a victim or shows no trouble, Gemini is asked once to reconsider, and the page says what happened.

**Check it**
1. Run *Checkout latency spike*. Under the answers, **Standard checks** lists seven steps.
2. Step 2 names the changed payment timeout. Step 3 says the trouble goes as deep as `paymentservice`.
3. The payment answer is labelled **FITS AS A CAUSE**. If Gemini also lists checkout, that answer is labelled **LIKELY A VICTIM**. Gemini may word or choose its answers differently each time.
4. Choose any `[collected]` incident. Step 3 says that service calls were not recorded, and the answers are marked **UNCLEAR**. AEGIS says what it does not know.

**Show it to the judges (about 45 seconds)**

| Do | Say |
|---|---|
| Point at the seven steps | "A good engineer follows a procedure, so AEGIS does too. The same seven checks, every time." |
| Point at step 3, then step 7 | "It follows the calls to payment, then tests the AI's answer: cause, or just a victim?" |
| Point at a victim label, or a "Second look" note if there is one | "If the AI blames a victim, our code objects and makes it think again." |

**Likely questions**
- *Can the AI skip a step?* No. Code runs the checks. In the optional agent mode, reading logs is refused until service calls and changes were looked at.
- *What if the AI insists?* Its answer stays, with a visible warning. A person decides.
- *What does the second look cost?* One extra model call at most, and it counts towards the daily limit.

**Do not claim**
- That accuracy improved. The 3-of-10 result is from before this feature; the real faults must be collected and scored again.
- That "fits as a cause" means proven.

## Feature 3: private company workspaces (Phase 1 of the multi-company platform)

**What it does.** Every company has its own workspace: people, incidents, investigations, decisions and audit history. People have one of six roles. The server checks the company and the role on every request; hiding a button is never the protection.

| Role | Read | Submit, investigate, request a fix, dry run | Review a diagnosis, approve and execute a fix | Invite and manage people |
|---|---|---|---|---|
| Organization Owner | yes | yes | yes | yes, including owners |
| Organization Admin | yes | yes | yes | yes, except owners |
| Engineering Manager, SRE / DevOps Engineer | yes | yes | yes | no |
| Developer | yes | yes | no | no |
| Auditor / Viewer | yes, with downloads | no | no | no |

**Check it** (use two browsers, or one normal and one private window)
1. Window 1: create an account and the company *Acme Foods*. Window 2: another account and *Bolt Rides*.
2. Window 1, **Workbench**: submit an alert and investigate it. Window 2: the alert is not in the list.
3. Window 1, **Company**: invite a third address as Developer, copy the link and open it in a new private window. Sign up with that address and accept.
4. As the developer, investigate the alert. There is no confirm or approve button.

**Show it to the judges (about 60 seconds).** Have both windows ready.

| Do | Say |
|---|---|
| Show the alert in Acme, then the Bolt window without it | "Two companies, one platform. Bolt cannot see that this incident exists." |
| Show the developer's screen without approve buttons | "A developer can investigate, but only an SRE or a manager can approve a fix." |
| Point at the audit log | "Every decision has a name on it, and entries can only be added, not edited." |

**Likely questions**
- *How do you know it is isolated?* Automated tests try to read and change Company A's data as Company B. Another test fails if anyone adds an endpoint without the company check. We removed the protection on purpose in six places, and the tests caught every one.
- *What if a page has a bug?* The server decides, not the page. The database also refuses a record that belongs to one company but points at another company's incident.

**Do not claim**
- That AEGIS sends invitation emails. It makes a private link, and you send it.
- That email addresses are verified, or that there is password reset or multi-factor sign-in. There is not, yet.
- That it had an outside security audit. It has our own automated tests.
- Use made-up company names, not real customers.

## Feature: from the cause to a checked recovery (Stage 3)

**What it does.** AEGIS recommends an action from the saved evidence. A person approves it, AEGIS simulates it, restarts the service in the isolated test shop and then looks at new telemetry to see whether the trouble is over.

**Show it** (preparation, at least 25 minutes before: [lab/README.md](../lab/README.md#remediation-demo))
1. Run `python lab/remediation_demo.py fault` 6 minutes before you begin. Report the incident as the developer and investigate it. The cause names `payment-service`.
2. Owner: confirm the diagnosis. Developer: **Request approval**. There is no Approve button for the developer.
3. Owner: approve with a reason, then **Dry run**. Point at "A simulation, nothing was changed" and the five conditions.
4. **Execute…**, type the name of the service. The page says "This is not a recovery".
5. While the clock runs (5 minutes), show the audit log and the history. Then **Check recovery**: the table shows failed requests before and after.
6. Download the report.

**Say honestly:** only one action can be executed, and only in the test shop. A restart does not repair the reason behind the failure. If the fault comes back, AEGIS says "Not recovered", although the restart worked ([report of such a run](results/stage3/not-recovered.md)).
