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
