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
- That it improved diagnosis accuracy. That has not been measured, and the map is not sent to Gemini yet.
- That it works on the ten faults collected in December 2026. They were recorded before calls were collected, so they show an incomplete map or none.
