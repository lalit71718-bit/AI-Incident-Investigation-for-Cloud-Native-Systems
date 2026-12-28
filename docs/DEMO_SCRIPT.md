# Demo script

First [set up the demo computer](#set-up-the-demo-computer), then the [mentor demo in 10 minutes](#mentor-demo-in-10-minutes), then every feature by itself: how to check it, what to say, and what not to claim. A feature is added here only after it works in the platform.

## Set up the demo computer

For macOS and Linux. Do this the day before, with an internet connection: the first start downloads a lot.

**1. Install the tools.** On a Mac with Homebrew: `brew install python@3.12 node git`, then `brew install --cask docker-desktop` (needs macOS 14 or newer). Open Docker Desktop and wait until it runs.

**2. Get the code and set it up (once)**

```bash
git clone -b feature/b-demo-docs https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems.git aegis
cd aegis
bash harness/demo/demo.sh setup
```

**3. Start AEGIS**

```bash
bash harness/demo/demo.sh start
```

Open http://localhost:3000, create an account and a company with an invented name. Then **Telemetry**, tab **Connections**: any name, environment `lab`, kind of data "Synthetic demonstration". Copy the key; it is shown only once. Lost it? "New key" on the same page makes another one; then also delete the old line in `.env.demo`.

**4. Start the test shop.** The first time it asks for the key and saves it in `.env.demo`, a private file that Git ignores:

```bash
bash harness/demo/demo.sh shop
```

**5. Send normal orders** in a second window, 25 minutes before the fault. The window says when it is ready:

```bash
bash harness/demo/demo.sh orders
```

**6. Start the fault.** Half of the payments fail for two minutes:

```bash
bash harness/demo/demo.sh fault          # now
bash harness/demo/demo.sh fault 16:05    # or: wait and start at that time
```

Report the incident in the Workbench: "Began" is the time that the command shows, "Ended" stays empty. For the recovery, wait until payments were normal for 5 minutes, report it once more with an end time 6 minutes after the fault, and run the investigation again.

**Storage.** The orders fill about 3 MB a minute, measured on a Mac. The normal limit of 100 MB per company would be reached after about 33 minutes, before the recovery, so `start` gives the local AEGIS 1000 MB. Telemetry is kept for 7 days. For many rehearsals, use a new company. `bash harness/demo/demo.sh restart` starts the API and the website again without stopping the shop.

**On a real phone.** With AEGIS running, this shows the address for a phone on the same Wi-Fi. Use your own Wi-Fi or a hotspot, because everybody in it can open the page:

```bash
bash harness/demo/demo.sh phone
```

Sign in on the phone and look at Dashboard, Workbench, Telemetry and Company. Nothing may stick out at the side, and every button must react.

**7. Stop everything.** Accounts and incidents are kept:

```bash
bash harness/demo/demo.sh stop
```

<details><summary>The same steps without the script</summary>

**Get the code and install it**

```bash
git clone -b feature/b-demo-docs https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems.git aegis
cd aegis
npm install
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
BACKEND_URL=http://localhost:8000 npm run build
```

**Start AEGIS.** Three terminal windows, all in the folder `aegis`:

| Window | Command |
|---|---|
| Database | `docker compose up -d --wait db` |
| API | `AEGIS_REQUIRE_AUTH=1 backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000` (on Linux add `--host 0.0.0.0`, or the test shop cannot reach it) |
| Website | `BACKEND_URL=http://localhost:8000 npm start` |

Open http://localhost:3000, create an account and a company with an invented name.

**Start the test shop.** On the page **Telemetry**, tab **Connections**, make a new connection: environment `lab`, kind of data "Synthetic demonstration". Copy the key; it is shown only once.

```bash
export AEGIS_CONNECTION_KEY=<the key>
docker compose -f lab/compose.yaml -f lab/compose.faults.yaml up -d --build --wait
```

**Check that everything arrives.** All lines must say PASS:

```bash
AEGIS_EMAIL=<email> AEGIS_PASSWORD=<password> python3 lab/check.py
```

**Send normal orders** in a window of its own, 25 minutes before the fault. Start the API with `AEGIS_TELEMETRY_MAX_MB=1000 AEGIS_TELEMETRY_TOTAL_MB=2000`, or its storage is full after about 33 minutes. The window says when it is ready:

```bash
python3 harness/demo/orders.py
```

**Start the fault.** Half of the payments fail for two minutes:

```bash
python3 lab/fault.py errors payment-service --share 0.5 --seconds 120
```

Then report the incident in the Workbench: "Began" is the time of the fault, "Ended" stays empty. For the recovery, wait until payments were normal for 5 minutes, report it once more with an end time 6 minutes after the fault, and run the investigation again.

**Stop everything.** `AEGIS_CONNECTION_KEY=x docker compose -f lab/compose.yaml down -v` (without a key, any value, Docker refuses the command), then `docker compose stop db`, and Ctrl+C in the other windows.

</details>

**Tried on 28 December 2026, Stage 2.2.** On a Mac with Apple silicon, with this script, the original images and 27 minutes of orders before the fault (Indian time; the page shows UTC):

| Time | Result |
|---|---|
| 16:36:00 | The fault begins: half of the payments fail for two minutes |
| 16:37:15 | First investigation, in 0.7 seconds: `payment-service`, confidence "medium" |
| 16:46:14 | Second investigation, with an end time of 16:44, in 0.9 seconds: `payment-service`, confidence "high", 109 failed requests, "Recovered" since 16:38:01 |

Afterwards the cause was confirmed and the dry run approved on the Mac. The page says: "Nothing was executed".

While an incident goes on, AEGIS never says more than "medium", because data may still arrive. "High" is possible 2 minutes after the end time at the earliest. The rules compare with the 15 minutes that end 10 minutes before the fault, so 25 minutes of orders fill this time completely. With 10 minutes or less there is nothing to compare with, and the confidence stays "medium" also afterwards.

The same steps also worked on Linux, from a fresh copy: 110 failed orders, and AEGIS counted 110. There the Collector was a stand-in and Jaeger was left out, because their images could not be downloaded. The repair of Stage 3 needs the steps in [lab/README.md](../lab/README.md) of that version.

![The run on the Mac: the suspected cause, and the recovery in the timeline](screenshots/16-mac-run.png)

![The live incident after the recovery](screenshots/15-live-test-shop.png)

## Mentor demo in 10 minutes

**Everything runs on your computer.** The live site is an older version and cannot show steps 3 to 8.

| When | Prepare |
|---|---|
| The day before | Build the website with an internet connection. Do the whole demo once. Take a screenshot of every step, as a plan B |
| 40 minutes before | Start everything and the normal orders ([steps 2 to 5](#set-up-the-demo-computer)). The rules compare with about 25 minutes of normal orders |
| 5 minutes before | Sign in. Open the Dashboard, the Telemetry page and the Workbench in three tabs. Close everything else |
| Just before step 1 | Start the fault ([step 6](#set-up-the-demo-computer)). After about one minute there are enough failed orders. For step 4 to work, the fault must have begun, but it may already be over |

| Step | Minutes | Show | Say |
|---|---|---|---|
| 1 | 1 | Landing page | "When a cloud system breaks, engineers search logs by hand. An AI can guess fast, but it can also invent a cause. AEGIS shows proof for everything it says." |
| 2 | 1 | Dashboard | "First we are honest: this page shows what is proven and what is not." |
| 3 | 1 | Telemetry page | "This is our test shop with four services. It sends logs, metrics and traces all the time. The data is synthetic, and the page says so." |
| 4 | 1 | Report the incident in the Workbench | "Payments in our shop have started to fail. A person reports it. AEGIS does not detect it by itself yet." |
| 5 | 2 | Run Investigation: observed facts, suspected cause, service map | "No AI model here, only fixed rules. Three services have errors, but the trouble starts in payment. The other two are only affected. The confidence is 'medium', because the incident is still going on. After it ends, AEGIS can say 'high'." |
| 6 | 1 | Click a small label like R1, then the checksum | "Every sentence has proof. This is the original record. The checksum shows that nobody changed it." |
| 7 | 1 | Confirm the cause, then approve the repair | "AEGIS waits. A person must confirm the cause and approve the repair." |
| 8 | 1 | Dry run, restart, recovery check | "The dry run changes nothing. Then one service restarts, only in our test shop. A restart is not proof, so AEGIS checks new telemetry." |
| 9 | 1 | Report, then the limits | "What is missing: real company data, automatic detection, and Stage 4. We would like your advice on what to do first." |

**The recovery check needs about 5 minutes of new orders, and the whole repair about 13 minutes.** So run one full repair before the mentor arrives, and show its finished result in step 8.

**If something goes wrong**

| Problem | Do |
|---|---|
| "Insufficient evidence" | Say: "This is an honest answer: AEGIS does not guess." Then open the finished run from before |
| The test shop does not start | Show steps 5 to 9 with the finished run from before |
| The computer fails | Use the screenshots |

**Do not claim:** automatic detection, use in production, accuracy on real systems, or that the restart is proven to be the reason for the recovery.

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

| Role | Read | Submit and investigate | Review a diagnosis, approve a fix | Invite and manage people |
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

## Feature 4: investigation of stored telemetry (Stage 2.2)

![Suspected cause](screenshots/09-suspected-cause.png)

**What it does.** AEGIS reads the logs, metrics and traces around the incident and compares them with the time before. Fixed rules find what is abnormal, follow the calls between the services, and name a suspected cause. No AI model is used, so the same data always gives the same answer.

**Check it**
1. **Workbench**, *Submit your own alert*, "Stored in AEGIS". Fill in the time. The form uses **your local time**; all other times on the page are **UTC**.
2. **Run Investigation**. It takes a few seconds.
3. Look at the four boxes: observed facts, suspected cause, confirmed by a person, acknowledged faults.
4. Open **Service map**: suspected cause in black, affected services in pink.
5. Click a small label such as `R1`. The saved evidence opens, and from there the original record.

**Show it to the judges (about 60 seconds)**

| Do | Say |
|---|---|
| Point at the first two boxes | "Facts and guesses are never mixed. Left is measured. Right is a suspicion." |
| Point at the service map | "The gateway and the order service also have errors. But they only suffer, because payment fails." |
| Open one label and the checksum | "You can check every sentence yourself." |

**Likely questions**
- *Why no AI here?* A rule gives the same answer every time, and everybody can check it. Gemini is still used for pasted text.
- *What do the points mean?* How well the evidence fits. They are not the chance of being right.
- *What if it does not know?* It says "insufficient evidence", and which data would help.
- *How good is it?* 20 of 23 live test runs named the right cause, with no false alarm in 30 runs. All data was synthetic.

**Do not claim**
- That it was tested with real company data. It was not.
- That it always names the kind of failure. A paused database is found, but called "errors" instead of "not reachable".

## Feature 5: storage for saved evidence

![Full storage](screenshots/14-storage-full.png)

**What it does.** Every investigation saves its evidence, and AEGIS never deletes it. The page shows how much room is left: a notice from 80%, a warning from 95%, and "full" when no further investigation fits. Then a new run is refused before it starts, and all earlier results stay.

**Say:** "Evidence is never thrown away in silence. When the storage is full, AEGIS says so and stops."

**Check it:** [`harness/browser`](../harness/browser/README.md), part `storage`, at 80%, 95% and full.

## Feature 6: repair and recovery check (Stage 3)

> Written from the project handover of 28 December 2026. Compare the button names with the Stage 3 version before the demo.

**What it does.** After a person has confirmed the cause, fixed rules recommend one of four allowed actions and explain the risk. An Owner, Admin, Manager or SRE approves or rejects with a reason; an approval lasts 60 minutes. The dry run checks five conditions and changes nothing. Then AEGIS can restart one service, only in the test shop. At the end it compares normal times, up to 5 minutes before and 5 minutes after the action.

| Result | Meaning |
|---|---|
| Recovered | The new telemetry is normal again |
| Partially recovered | Better, but not normal |
| Not recovered | The trouble is still there, or came back |
| Insufficient evidence | Not enough new telemetry to say |

**Likely questions**
- *Can AEGIS break our production?* No. It has no credentials for any cluster. The restart works only in our test shop on this computer.
- *Can one person approve their own request?* Today yes. Approval by two people is an idea for Stage 4.
- *How often did it work?* 4 of 4 live repairs were judged correctly: three recovered, and one "not recovered" when the fault came back.

**Do not claim**
- That the restart is proven to be the reason for the recovery.
- That other faults were repaired live. Only failing requests in `payment-service` were tested.
