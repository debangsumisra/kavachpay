# KavachPay — AI-Powered Real-Time Transaction Fraud Risk Engine (prototype)

Scores every payment 0–100 **before it is processed** and decides ALLOW / STEP-UP / HOLD / BLOCK,
with human-readable reasons and an investigation history. Design: `../../02_solution_design/01_fraud_risk_engine_design.md`.

## Run
```bash
pip install -r requirements.txt
python model.py                          # (optional) retrain; prints metrics
python -m uvicorn app:app --port 8000
python -m pytest -q tests                # run tests
```
- Analyst dashboard: http://127.0.0.1:8000
- Customer app (scam warning screens): http://127.0.0.1:8000/app — design: `../../02_solution_design/02_scam_warning_screen_design.md`
- Cooling-off on HOLD defaults to 30 s; change with env var `KAVACH_COOLING_OFF_SECONDS`.

## Customer app demo (open dashboard and app side by side)
| Preset | Screen |
|---|---|
| Normal: pay the grocer | ✅ success |
| Genuine: buy a used bike | 👆 fingerprint step-up |
| Investment / task scam payee | ⏸ safety hold — answer "No" to all, wait 30 s to continue; or answer "Yes" to any → blocked |
| Fake CBI officer on video call | ⛔ blocked — "there is no such thing as a digital arrest" |
| Fake KYC app, 2 AM, new phone | ⛔ blocked — account-takeover warning |
Toggle **हिन्दी** to show the same screens in Hindi.

## Trusted Person demo (design: `../../02_solution_design/03_trusted_person_design.md`)
The customer app page now shows **two phones**: the customer's and their trusted person's.
1. Customer phone → **🛡 Safety** → add a trusted person (or use the *Quick setup* preset). Try it with
   "Phone call in progress" ticked first → refused.
2. On the trusted person's phone → **Accept**; it protects after the activation delay.
3. Run **Investment / task scam payee** → hold screen says "We've also asked Meera to approve".
   Answer "No" ×4, wait, continue → "Waiting for Meera…". Approve or decline on the other phone.
4. Run **Fake CBI officer** → blocked, and the trusted person's phone gets an urgent alert.
5. **Remove trusted person** → takes effect only after a delay; the trusted person is notified.

Timers (env vars): `KAVACH_TP_ACTIVATION_SECONDS` (20), `KAVACH_TP_REMOVAL_DELAY_SECONDS` (60),
`KAVACH_TP_APPROVAL_TTL_SECONDS` (300).

## Stop all payments demo (design: `../../02_solution_design/04_stop_switch_design.md`)
1. Start a **safety hold** payment, then tap **⛔ Stop all payments** → the held payment is cancelled and
   the app shows "All payments are stopped — money can still come in".
2. Try to pay again → "This payment was not sent". **Monthly EMI auto-debit** still goes through (mandate exception).
3. **Turn payments back on** with "Phone call in progress" ticked → refused. Untick → a delay starts, and the
   trusted person's phone shows **"Keep payments stopped"**.
4. Trusted person's phone → **⛔ Stop Arjun's payments** works from their side too.
5. Run **Fake KYC app (2 AM, new phone)** → blocked **and** payments auto-stopped.

Env vars: `KAVACH_STOP_REENABLE_DELAY_SECONDS` (60), `KAVACH_AUTO_STOP_ON_TAKEOVER` (1),
`KAVACH_DB_PATH` (default `data/fraud_cases.db`; point it elsewhere for a clean demo).

## Cross-bank mule tracing demo (design: `../../02_solution_design/05_mule_tracing_design.md`)
Open http://127.0.0.1:8000/trace
1. Top tiles: mules caught with the **shared view (~90%) vs one bank alone (~18%)** (synthetic data).
2. **Reports** tab → pick the *Corporate portal heist*: money fans out to 60+ accounts at 12 banks, then ATMs.
   The right panel shows what's still freezable per bank.
3. **⚡ Simulate a scam happening now** → watch money move from L1 to L2 to cash-out over ~2 minutes (the page
   re-traces every 3 s). Press **🧊 Send freeze requests** early, and the freezable amount turns into "frozen".
4. **Rings** tab → mule rings spanning banks; freeze a whole ring.
5. From the analyst dashboard, any transaction → **🔎 Trace where this money went**. Release an
   investment-scam payment in the customer app, trace it, and freeze the mule: the next payment to that
   mule is then **blocked** by the risk engine.

## Demo script (for presentation)
1. Click **Normal payment** a few times → ALLOW, score ~0.
2. **Genuine big purchase** → STEP-UP (extra verification, not blocked).
3. **Digital arrest scam** → BLOCK. Show the reasons: on active call + 76× usual amount + young mule account.
4. **Account takeover** → BLOCK: new device, 2 AM, new payee.
5. Click **Mule account inflow** repeatedly → the same new account receives money from more and more victims; risk climbs HOLD → BLOCK and the account is auto-flagged.
6. **Corporate portal heist** → 12-payment fan-out (Bank of Maharashtra / MahaPay pattern) — all held/blocked.
7. Open a case → **Confirm fraud / False positive** (analyst feedback = future training data).
8. Turn on **Auto-stream** to show it working on mixed live traffic.

## Files
| File | Role |
|---|---|
| `features.py` | 14 features, shared by training and live scoring |
| `rules.py` | explainable rules → reasons |
| `data_generator.py` | synthetic data: 4 fraud + 4 legit scenarios (incl. hard negatives) |
| `model.py` | trains HistGradientBoosting, saves `model/fraud_model.joblib` |
| `engine.py` | blend 0.6×ML + 0.4×rules, policy floors, decision |
| `store.py` | in-memory customers/accounts + rolling activity windows |
| `simulator.py` | live attack scenarios |
| `app.py` | FastAPI API + SQLite case history (`data/fraud_cases.db`) |
| `mule_network.py` | shared fund-flow graph, FIFO money tracing, mule scores, rings, single-bank vs consortium evaluation |
| `stop_switch.py` | Stop Switch state, audit log, re-enable delay |
| `trusted_person.py` | trusted person registration, approvals, alerts, expiry, anti-abuse rules |
| `scam_warnings.py` | picks the scam pattern, builds EN/HI warning text + red-flag questions |
| `static/index.html` | analyst dashboard |
| `static/trace.html` | cross-bank mule trace page |
| `static/customer.html` | customer phone app with warning screens |

## API
`POST /api/score` `{customer_id, beneficiary_id, amount, hour?, device_id?, on_call?}` ·
`POST /api/simulate/{scenario}` · `GET /api/transactions` · `POST /api/transactions/{id}/resolve` ·
`GET /api/stats` · `GET /api/model` · `GET /api/customers` · `GET /api/beneficiaries`

## Honest limits
- Model metrics (AUC ≈ 0.98) are on **synthetic** data and overstate real-world accuracy.
- Customer/account state is in memory and resets on restart; "Clear history" clears only the case log.
- "On active call" would come from the bank's mobile app; it is simulated here.
