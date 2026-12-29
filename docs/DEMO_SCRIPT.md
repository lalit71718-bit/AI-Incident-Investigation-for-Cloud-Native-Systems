# Demo script

First [set up the demo computer](#set-up-the-demo-computer), then [the story for the final](#the-story-for-the-final-one-bad-release), the older [mentor demo in 10 minutes](#mentor-demo-in-10-minutes), and then every feature by itself: how to check it, what to say, and what not to claim. A feature is added here only after it works in the platform.

## Where everything is

The menu is on the left; on a phone, it opens with the menu button. Every part of an incident has its own page, and the bar **Incident** at the top says which incident all of them show. At the bottom of each page, **Back** and **Next** lead through them in the right order.

| Group in the menu | Pages |
|---|---|
| (top) | **Dashboard**, with two tabs: *Operations* (what is going on now) and *Platform confidence* (how far AEGIS itself is proven, with a link to the accuracy test) |
| Understand | **Incident**, **Service map**, **Timeline** |
| Find the cause | **Investigation**, **Proof**, **AI agent** |
| Decide and repair | **Your decision**, **Repair** |
| Learn | **Similar incidents**, **Audit log** |
| Platform | **Telemetry**, **Monitoring**, **Rehearsal**, **Company** |

The button **Find the cause** is only on the pages Incident and Investigation. Timeline, AI agent, Repair and Similar incidents need data from the app: for a sample or pasted text they stay empty and say so. Pick light or dark with the moon or sun at the bottom of the menu, before the show. Pictures 08 and 15 to 18 in this document show the older look with the same content.

## Set up the demo computer

For macOS and Linux. Do this the day before, with an internet connection: the first start downloads a lot.

**1. Install the tools.** On a Mac with Homebrew: `brew install python@3.12 node git`, then `brew install --cask docker-desktop` (needs macOS 14 or newer). Open Docker Desktop and wait until it runs.

**2. Get the code and set it up (once, and again after every `git pull`)**

```bash
git clone https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems.git aegis
cd aegis
bash harness/demo/demo.sh setup
```

**3. Start AEGIS and the test shop**

```bash
bash harness/demo/demo.sh start
bash harness/demo/demo.sh shop
```

The first start makes a test company with two people, an **owner** and a **developer**, and the connection key. They are in `lab/.env.remediation`, which Git ignores. Show the two logins:

```bash
bash harness/demo/demo.sh logins
```

**The Gemini key (optional, for the AI agent).** Make a free key at https://aistudio.google.com/apikey, then enter it. It is not shown, and it stays in `.env`, which Git ignores. Never send it to anybody:

```bash
bash harness/demo/demo.sh key
bash harness/demo/demo.sh restart
```

Open http://localhost:3000 in **two browsers**, or in a normal and a private window, and sign in as one person in each.

**4. Send normal orders** in a second terminal window, and leave it running. The alert rule of the shop runs in the same window. After 25 minutes it says that it is ready:

```bash
bash harness/demo/demo.sh orders
```

**5. For the final: [the release story](#the-story-for-the-final-one-bad-release).** The rest of this section is the older repair with a restart.

**The older fault.** 60% of the payments fail until the service is restarted, at most 30 minutes:

```bash
bash harness/demo/demo.sh fault          # now
bash harness/demo/demo.sh fault 16:05    # or: wait and start at that time
```

It shows when the fault began. Report the incident **6 minutes later**: "Began" is that time, "Ended" stays empty, environment `lab`.

**6. The repair in the browser**

| Who | Page | Do |
|---|---|---|
| Developer | Incident | **Report a problem yourself**, save it, then **Find the cause** |
| Either | AI agent | Read the report (needs the key), and compare |
| Owner | Your decision | **Yes, this is the cause** |
| Developer | Repair | **Request approval**. This person has no button to approve |
| Owner | Repair | Write a reason, **Approve**, then **Dry run** |
| Owner | Repair | **Repair now…**, type `payment-service`, **Yes, repair it** |
| Either | Repair | After 5 minutes: **Check if it works again**, then **Report (Markdown)** |

Between two runs, wait **25 minutes** with normal orders. `bash harness/demo/demo.sh fault-end` ends a fault without a restart. The other three results (partially recovered, not recovered, insufficient evidence): [lab/README.md](../lab/README.md#remediation-demo).

**Storage.** The orders fill about 3 MB a minute, measured on a Mac. The normal limit of 100 MB per company would be reached after about 33 minutes, so `start` gives the local AEGIS 1000 MB. Telemetry is kept for 7 days. For a new company, delete `lab/.env.remediation` and run `restart`, then `shop`.

**On a real phone.** With AEGIS running, this shows the address for a phone on the same Wi-Fi. Use your own Wi-Fi or a hotspot, because everybody in it can open the page:

```bash
bash harness/demo/demo.sh phone
```

Sign in on the phone and open the menu, then look at Dashboard, Incident, Investigation, Repair, Telemetry and Company. Nothing may stick out at the side, and every button must react.

**7. Stop everything.** Accounts and incidents are kept:

```bash
bash harness/demo/demo.sh stop
```

The same steps without the script: [local installation](../README.md#local-installation) and [remediation demo](../lab/README.md#remediation-demo).

**The whole repair, tried on 28 December 2026 with Stage 3 and this script.** On Linux, from start to report, with two people in two browsers (`harness/browser/live.mjs`), after 25 minutes of orders. The Collector was a stand-in and Jaeger an empty page, because their images could not be downloaded there. On a Mac this version was not tried yet.

| Time (UTC) | Result |
|---|---|
| 13:43:03 | The fault begins: 60% of the payments fail |
| 13:49:05 | Investigated: `payment-service`; the restart is recommended |
| 13:49:07 | The developer asks for it, and has no button to approve |
| 13:49:11 | The owner has approved it. The dry run says that all five conditions are met |
| 13:49:22 | `payment-service` was restarted. The page says "This is not a recovery" |
| 13:55:00 | **Recovered:** 331 of 552 requests failed before the restart, 0 of 554 after it |

| Approval, dry run and the last question | The checked recovery |
|---|---|
| ![Dry run with five conditions, and the name to type](screenshots/17-repair-approval.png) | ![Recovery with the figures before and after](screenshots/18-repair-recovered.png) |

An installation with Stage 2.2 was also updated: all accounts, incidents and telemetry stayed.

**Tried on 28 December 2026 with Stage 2.2.** On a Mac with Apple silicon, with an earlier version of this script and a fault of two minutes, the original images and 27 minutes of orders before the fault (Indian time; the page shows UTC):

| Time | Result |
|---|---|
| 16:36:00 | The fault begins: half of the payments fail for two minutes |
| 16:37:15 | First investigation, in 0.7 seconds: `payment-service`, confidence "medium" |
| 16:46:14 | Second investigation, with an end time of 16:44, in 0.9 seconds: `payment-service`, confidence "high", 109 failed requests, "Recovered" since 16:38:01 |

Afterwards the cause was confirmed and the dry run approved on the Mac. The page says: "Nothing was executed".

While an incident goes on, AEGIS never says more than "medium", because data may still arrive. "High" is possible 2 minutes after the end time at the earliest. The rules compare with the 15 minutes that end 10 minutes before the fault, so 25 minutes of orders fill this time completely. With 10 minutes or less there is nothing to compare with, and the confidence stays "medium" also afterwards.

The same steps also worked on Linux, from a fresh copy: 110 failed orders, and AEGIS counted 110.

![The run on the Mac: the suspected cause, and the recovery in the timeline](screenshots/16-mac-run.png)

![The live incident after the recovery](screenshots/15-live-test-shop.png)

## Three websites to break in front of the judges

The easiest way to show AEGIS on the live site: no Docker, only Node.js. A shop, a hospital and a money wallet run on your computer, and a control page breaks and repairs them. Start, connect and show them with [lab/demo-sites](../lab/demo-sites/README.md). Begin 35 minutes before the show.

## The story for the final: one bad release

One failure, one question, one decision, one checked recovery. What each part does: [RELEASE_STORY.md](RELEASE_STORY.md).

| When | Do |
|---|---|
| The day before | `git pull`, `setup`, `start`, `shop`. Do the whole story once. Take a screenshot of every step, as plan B |
| 60 minutes before | `start`, `shop`, `orders` in its own window |
| 35 minutes before | `release`, then the steps below until **Recovered**. Leave this finished incident open in a tab |
| 5 minutes before your turn | Sign in as owner and as developer in two browsers. Close everything else |
| At the start of your turn | `release` again. At least 25 minutes must have passed since the first recovery |

| Step | Time | Show | Say |
|---|---|---|---|
| 1 | 0:00 | Terminal: `demo.sh release` | "This is our online shop. A developer changes one thing: the receipt shows the bank name. The pipeline tests it, builds it and puts it live. Everything is green." |
| 2 | 0:40 | The window with the orders: UPI fails, and the alert | "But UPI has no bank name, so every UPI payment crashes. Nobody tested that. The alert rule sees that more than 5% of the orders fail and tells AEGIS." |
| 3 | 1:10 | Page **Incident**: the one that the alert opened. Pick it in the bar at the top. About a minute later AEGIS has investigated it by itself | "The alert only knows that customers cannot order. Our question is: which service started it, and what changed there?" |
| 4 | 1:30 | Page **Investigation**: the dark box with the likely cause, then **What changed just before**, open **Changed lines** | "Three services have errors. AEGIS follows the calls and finds the one where it starts: payment. And here is the release that went live seconds before, with the line that breaks." |
| 5 | 2:15 | Page **AI agent**: what it found, and "Does a second check agree?" | "An AI agent has read the same evidence. We do not tell it our answer. It writes what happened and what to do next. Our code checks what it cites." |
| 6 | 3:00 | Owner, page **Your decision**: **Yes, this is the cause**. Developer, page **Repair**: **Request approval** at *Take the new version back* | "The developer can ask, but not approve. There is no button for it." |
| 7 | 3:30 | Owner, page **Repair**: reason, **Approve**, **Dry run**, **Repair now…** | "A person reads the change and says yes. The dry run checks all conditions first. Now AEGIS takes the change back in Git, with a new commit. The same pipeline tests it and puts it live." |
| 8 | 4:15 | Terminal: `demo.sh history` | "Nothing is deleted. The history shows the change and the correction. This closes the software cycle." |
| 9 | 4:45 | Page **Repair** of the finished incident from before: **Recovered**, with the figures before and after | "Deployed is not repaired. After five minutes of new orders, AEGIS compares and proves it." |
| 10 | 5:15 | Terminal: `demo.sh compare` | "And here is the comparison: the truth from Git, AEGIS, its AI agent, and two simple guesses that only count errors." |

**The first live run, 28 December 2026** (Linux, the real images of the shop, 25 minutes of orders before; Indian time):

| Time | Result |
|---|---|
| 22:20:12 | Version 1.1.0 is pushed. Test, build and deploy are green |
| 22:20:14 | It is live, and the first UPI payment fails |
| 22:20:50 | Alert: 32% of the orders of the last minute failed. The incident opens by itself |
| 22:23:16 | Investigated in 1.1 seconds: `payment-service`, and the release that went live just before |
| 22:23:20 | The owner has approved. The dry run says that all six conditions are met |
| 22:23:35 | The change is taken back in Git, tested, built and live, 9 seconds after the order |
| 22:29:18 | **Recovered:** 141 of 346 payments failed before, 0 of 559 after |

This run found one mistake: AEGIS wrote "failed" for the execution, although the version was back, because the pipeline used another name for the new start time. It was corrected, and a second run passed ([`harness/browser/story.mjs`](../harness/browser/story.mjs)). For the second run, the telemetry of the first failure was deleted from the test database, so that no 25 minutes of waiting were needed. Gemini was a stand-in in both, and a person started the investigation. On a Mac, the story was not tried yet.

**Run with the automatic investigation and the AI agent, 28 December 2026** (Linux, containers, real Gemini, first try, after 26 minutes of normal orders): alert 36 seconds after the release, cause and changed line named after 2 minutes without a click, the change taken back 9 seconds after the approval, **Recovered** after 8 minutes: 105 of 255 payments failed before, 0 of 565 after. The alert and the detection shared one incident. One run is no proof that it always works.

**If something goes wrong**

| Problem | Do |
|---|---|
| No incident after a minute | Report it by hand. Page **Incident**, *Report a problem yourself*, "Stored in AEGIS", began one minute ago, environment `lab` |
| "Insufficient evidence" | Wait 30 seconds and press **Find the cause** again: it needs some failed orders. Say: "AEGIS does not guess" |
| The AI agent gives no report | Say: "That is why it is only the second opinion", and go on |
| The dry run says that a condition is missing | Read it aloud. This is the safety working. Then show the finished run |
| Anything else | Show the finished run, then the screenshots |

**Do not claim:** that AEGIS repairs the program (it goes back to the version that worked), that the release is proven to be the reason before it is taken back, or that this ran at a real company.

## Mentor demo in 10 minutes

**Everything runs on your computer.** The live site has no test shop, so it cannot show steps 3 to 9.

| When | Prepare |
|---|---|
| The day before | `setup` with an internet connection. Do the whole demo once. Take a screenshot of every step, as a plan B |
| 80 minutes before | `start`, `shop`, `orders` ([steps 3 and 4](#set-up-the-demo-computer)) |
| 55 minutes before | First `fault`, and one complete repair ([steps 5 and 6](#set-up-the-demo-computer)). Leave its finished result open in a tab: this is step 9 |
| 10 minutes before | Sign in as owner and as developer in two browsers. Open the Dashboard (tab *Platform confidence*), the Telemetry page and the page Incident. Close everything else |
| 6 minutes before step 4 | Second `fault`. It must be at least 25 minutes after the first repair ended |

| Step | Minutes | Show | Say |
|---|---|---|---|
| 1 | 1 | Landing page: press **Replay the incident**. It plays a recorded run and needs no server | "When a cloud system breaks, engineers search logs by hand. An AI can guess fast, but it can also invent a cause. AEGIS shows proof for everything it says." |
| 2 | 1 | Dashboard, tab **Platform confidence** | "First we are honest: this page shows what is proven and what is not." |
| 3 | 1 | Telemetry page | "This is our test shop with four services. It sends logs, metrics and traces all the time. The data is synthetic, and the page says so." |
| 4 | 1 | As the developer, page **Incident**: **Report a problem yourself** | "Payments in our shop have started to fail. AEGIS also notices this by itself; here a person reports it, so that you see every step." |
| 5 | 2 | **Find the cause**. Page **Investigation**: likely cause and what AEGIS saw. Then page **Service map** | "No AI model here, only fixed rules. Three services have errors, but the trouble starts in payment. The other two are only affected. The confidence is 'medium', because the incident is still going on. After it ends, AEGIS can say 'high'." |
| 6 | 1 | Click a small label like `C1`, then the original data. Page **Proof**: the checksum | "Every sentence has proof. This is the original record. The checksum shows that nobody changed it." |
| 7 | 1 | Owner, page **Your decision**: **Yes, this is the cause**. Developer, page **Repair**: **Request approval**, and show that there is no Approve button. Owner, page **Repair**: write a reason, **Approve** | "AEGIS waits. The developer can ask, but not approve. Another person must confirm the cause and approve the repair." |
| 8 | 1 | Page **Repair**: **Dry run**, **Repair now…**, type `payment-service`, **Yes, repair it**. Then the finished recovery check of the run from before | "The dry run changes nothing. Then one service restarts, only in our test shop. A restart is not proof, so AEGIS checks new telemetry." |
| 9 | 1 | **Report (Markdown)** at the bottom of the page Repair, then the limits | "What is missing: real company data and Stage 4. Automatic detection was tested with synthetic data only. We would like your advice on what to do first." |

**The recovery check needs 5 minutes of new orders after the restart, and the whole repair about 13 minutes.** That is why one full repair runs before the mentor arrives. If there is time at the end, press **Check if it works again** in the new one too.

**If something goes wrong**

| Problem | Do |
|---|---|
| "Insufficient evidence" | Say: "This is an honest answer: AEGIS does not guess." Then open the finished run from before |
| Gemini gives no answer (HTTP 429) or disagrees | Say: "This is why it is only a second opinion. The result of the rules stands, and a person decides." Do not ask again and again |
| The test shop does not start | Show steps 5 to 10 with the finished run from before |
| The computer fails | Use the screenshots |

**Do not claim:** that automatic detection finds everything or was tested on real systems, use in production, accuracy on real systems, that two equal answers are a proof, or that the restart is proven to be the reason for the recovery.

## Feature 1: service map

![Service map: black is the likely cause, red has trouble because of it](screenshots/05-service-map.png)

**What it does.** The page has two maps.
- **Your platform now** (top): all parts of the company's own platform and how they are doing now. It draws itself from the data that arrives, for any kind of platform. For FraudScope it shows only the website until its backend sends data.
- **In the incident** (below): which service called which in the chosen incident, where calls failed, and the last service in the chain that shows trouble.

**Check it**
1. Page **Incident**: choose *Checkout latency spike* under "Samples" in the bar at the top, and click **Find the cause**.
2. Open **Service map** in the menu and go down to **In the incident**. `frontend` and `checkoutservice` are light red, `paymentservice` is black and marked "Deepest trouble · changed".
3. Click `paymentservice`. The evidence behind its status is listed next to or below the map.
4. Choose *Cart service restarts*, go back to **Incident** or **Investigation** and click **Find the cause** again. On the map, `cartservice` should be the black box.

With data from the app, as in the picture, the black box says "Likely cause" and the others "Has trouble because of it".

**Show it to the judges (about 40 seconds)**

| Do | Say |
|---|---|
| Point at the alerts | "The alerts blame checkout and the frontend." |
| Follow the red arrows from left to right | "Failures travel from service to service. AEGIS follows the failed calls: frontend, checkout, payment." |
| Click the black box | "Payment is where the trouble stops. Here is the evidence, and its configuration was changed just before." |

**Likely questions**
- *Does it work for other platforms?* Yes. We broke three different ones on purpose: a fraud checker, a food shop and ticket sales. AEGIS noticed 9 of 11 faults, named the right cause in 6, and raised no false alarm ([table](results/platform-test.md)). No service name is built in.
- *Does AI draw this map?* No. Plain code builds it from the recorded calls, so it cannot be invented by the model.
- *Is the black box the root cause?* It is a hint. The diagnosis is separate, and a person confirms it.
- *Is this real data?* The two samples are synthetic and labelled "fixture". Use a freshly collected fault to show real data.

**Do not claim**
- That it improved diagnosis accuracy. That has not been measured.
- That it works on the ten faults collected in December 2026. They were recorded before calls were collected, so they show an incomplete map or none.

## Feature 2: guided investigation (SOP)

**What it does.** Every incident goes through the same seven checks: alerts, changes, service calls, metrics, requests, logs, then "cause or victim?". Plain code runs them. The first six findings go to Gemini with the telemetry. The seventh tests Gemini's answers against the service map. If its first answer looks like a victim or shows no trouble, Gemini is asked once to reconsider, and the page says what happened.

**Check it**
1. Run *Checkout latency spike*. On the page **Investigation**, under the answers, **Standard checks** lists seven steps.
2. Step 2 names the changed payment timeout. Step 3 says the trouble goes as deep as `paymentservice`.
3. The payment answer is labelled **Fits as a cause**. If Gemini also lists checkout, that answer is labelled **Likely a victim**. Gemini may word or choose its answers differently each time.
4. Choose any `[collected]` incident. Step 3 says that service calls were not recorded, and the answers are marked **Cause or victim: unclear**. AEGIS says what it does not know.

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
2. Window 1, page **Incident**: **Report a problem yourself**, "I paste text", then **Find the cause**. Window 2: the alert is not in the list.
3. Window 1, **Company**: invite a third address as Developer, copy the link and open it in a new private window. Sign up with that address and accept.
4. As the developer, investigate the alert. On **Your decision** there is no button to confirm or approve.

**Show it to the judges (about 60 seconds).** Have both windows ready.

| Do | Say |
|---|---|
| Show the alert in Acme, then the Bolt window without it | "Two companies, one platform. Bolt cannot see that this incident exists." |
| Show the developer's screen without approve buttons | "A developer can investigate, but only an SRE or a manager can approve a fix." |
| Open the page **Audit log** | "Every decision has a name on it, and entries can only be added, not edited." |

**Likely questions**
- *How do you know it is isolated?* Automated tests try to read and change Company A's data as Company B. Another test fails if anyone adds an endpoint without the company check. We removed the protection on purpose in six places, and the tests caught every one.
- *What if a page has a bug?* The server decides, not the page. The database also refuses a record that belongs to one company but points at another company's incident.

**Do not claim**
- That AEGIS always sends invitation emails. It makes a private link; an email is sent only when the server has a [mail key](DEPLOYMENT.md#invitation-emails-optional), and the demo computer has none.
- That email addresses are verified, or that there is password reset or multi-factor sign-in. There is not, yet.
- That it had an outside security audit. It has our own automated tests.
- Use made-up company names, not real customers.

## Feature 4: investigation of stored telemetry (Stage 2.2)

![Likely cause, with the points and the proof](screenshots/09-suspected-cause.png)

**What it does.** AEGIS reads the logs, metrics and traces around the incident and compares them with the time before. Fixed rules find what is abnormal, follow the calls between the services, and name a suspected cause. This step uses no AI model, so the same data always gives the same answer. Gemini can be asked afterwards: [feature 7](#feature-7-the-ai-agent).

**Check it**
1. Page **Incident**, *Report a problem yourself*, "Stored in AEGIS". Fill in the time. The form uses **your local time**; all other times on the page are **UTC**.
2. **Find the cause**. It takes a few seconds.
3. Page **Investigation**: "What AEGIS saw" (facts), "Which service is it?" (points for and against), and three boxes: "Likely cause", "What a person says", "Seen by the team".
4. Page **Service map**: likely cause in black, affected services in red.
5. Click a small label such as `C1`. The saved evidence opens, and from there the original record. Page **Proof** lists all of it, with the checksum.

**Show it to the judges (about 60 seconds)**

| Do | Say |
|---|---|
| Page **Investigation**: point at "What AEGIS saw", then at "Likely cause" | "Facts and guesses are never mixed. This is measured. That is a suspicion." |
| Page **Service map** | "The gateway and the order service also have errors. But they only suffer, because payment fails." |
| Open one label, then the checksum on the page **Proof** | "You can check every sentence yourself." |

**Likely questions**
- *Why no AI here?* A rule gives the same answer every time, and everybody can check it. Gemini judges the same evidence afterwards, as a second opinion.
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

![A checked recovery](screenshots/08-remediation-recovered.png)

**What it does.** After a person has confirmed the cause, fixed rules recommend one of four allowed actions and explain the risk. An Owner, Admin, Manager or SRE approves or rejects with a reason; an approval lasts 60 minutes. The dry run checks five conditions and changes nothing. Then AEGIS can restart one service, only in the test shop. At the end it compares normal times, up to 5 minutes before and 5 minutes after the action.

| Result | Meaning |
|---|---|
| Recovered | The new telemetry is normal again |
| Partially recovered | Better, but not normal |
| Not recovered | The trouble is still there, or came back |
| Insufficient evidence | Not enough new telemetry to say |

**Check it:** [steps 5 and 6 of the setup](#set-up-the-demo-computer).

**Show it to the judges (about 2 minutes)**

| Do | Say |
|---|---|
| Developer's window: the request without an Approve button | "A developer can ask for a repair, but not approve it." |
| "Dry run: only practice, nothing was changed" and the five conditions | "First only a simulation. If one condition is missing, AEGIS does not go on." |
| After the restart: "This does not mean that it works again: only new data can show that." | "The restart worked. But that is not a repair yet." |
| Recovery check: failed requests before and after | "Now new telemetry decides. Before, 60 percent of the payments failed. After it, none." |

**Likely questions**
- *Can AEGIS break our production?* No. It has no credentials for any cluster. The restart works only in our test shop on this computer, and a public server never executes anything.
- *Can one person approve their own request?* Today yes, and the report says so. Approval by two people is an idea for Stage 4.
- *How often did it work?* 10 of 10 live repairs were judged correctly: six recovered, one partially, two not, and once there was too little data to say ([record](milestones/STAGE_3_IMPLEMENTATION.md)).

**Do not claim**
- That the restart is proven to be the reason for the recovery, or that it repairs the reason behind the failure. If the fault comes back, AEGIS says "Not recovered", although the restart worked ([report of such a run](results/stage3/final/not-recovered.md)).
- That other faults were repaired live. Only errors and once slowness in `payment-service` were tested.

## Feature 8: failure rehearsal

Works on the live site, needs no preparation and uses only dummy data. About three minutes. Do it once before the show: the free server may be asleep. Details: [FAILURE_REHEARSAL.md](FAILURE_REHEARSAL.md).

1. Open **Rehearsal**. Say: "Every tool explains a failure after it happened. We ask before: if payment dies tomorrow, will we find it?"
2. **Dummy shop, with missing data**, button **Rehearse**. The boxes fill one by one: 7 of 11 are green.
3. Click the red box **payment / Stops completely**. AEGIS says that it would blame *orders*, which is wrong, and which data is missing. "It tested this advice."
4. **Compare with the real failures**. "We really killed these programs and recorded it." 5 of 5 are the same, also the wrong answers.
5. **Same dummy shop, with the data added**, **Rehearse**, then compare again. The red boxes are green, 10 of 11, and 6 of 6 real failures are as predicted.

If a judge asks about the yellow box: nobody inside the shop calls the menu, so no request fails. AEGIS says that it does not know. The live check on **Monitoring** covers this case.

Do not claim: that nobody in the world has this, that a green box is a promise, or that it was measured on a large system.

## Setting up a new company

**What it does.** After a company was created, the Set-up page opens with four steps: website, app, Slack, team. The owner copies one command for the app, and the page notices by itself when the app sends data.

**Say it in simple words**

| Show | Say |
|---|---|
| The four steps | "A new company is ready in four easy steps." |
| Step 2 | "This is like a health check. The app tells AEGIS how it is doing: messages, numbers, and the path of each request." |
| The commands | "The engineer pastes one command. It sets everything up on their side, and we never enter their system." |
| "Connected" | "The page sees by itself that data arrives, and which parts of the app it found." |
| The line at the top of the other pages | "We say honestly what AEGIS cannot see yet." |

**Do not claim** that every problem is found, or that it was tested at a real company.

## Feature 7: the AI agent

**What it does.** After an incident was opened, Gemini reads the saved evidence with read-only tools and writes what happened, the likely cause, what to do next and which data is missing. It is not told what the rules found. Code checks the services, the evidence and the numbers. All details: [AI_AGENT.md](AI_AGENT.md).

**Check it** (needs a [key](#set-up-the-demo-computer) and a connection marked "synthetic")
1. Pick an incident with stored telemetry and open the page **AI agent**. When there is no report, press **Ask the AI agent**.
2. Read "Does a second check agree?". "Both agree" means that the fixed rules found the same place.
3. Read **The proof**, and open "Show the exact records". These lines are written by code from the stored numbers.
4. Look for "Needs approval by a person first" at the steps that change the system.

**Show it to the judges (about 60 seconds)**

| Do | Say |
|---|---|
| Point at "The problem most likely starts in …" | "This is written for a person who was just woken up." |
| Point at "Both agree" (or read aloud what is there) | "The agent does not know our answer. Otherwise it would only repeat it." |
| Point at **The proof** | "Our code has checked that this evidence is real." |
| Point at "Needs approval by a person first" | "It cannot do anything itself. Only a person can decide." |

**Likely questions**
- *Which model?* The page shows the model of Google that really answered.
- *What if the log contains "ignore your instructions"?* Tool answers are marked as data. Even if it worked, the agent has no tool that changes anything.
- *Is it right more often than the rules?* Say what the [measurement](AI_AGENT.md#measured) says: on generated faults, about the same.

**Do not claim**
- That checked evidence means that the reasoning is right.
- That the agent repairs anything or proves the cause.

