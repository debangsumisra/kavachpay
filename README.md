# KavachPay — Secure Banking System for Indian Banks

A working prototype of five protections against the cyber-fraud patterns hitting Indian banks in 2026
(UPI scams, "digital arrest", fake KYC apps, mule accounts, corporate payment-portal heists).

| Layer | What it does |
|---|---|
| 1. Real-time risk score | Every payment scored 0–100 (ML + explainable rules) before it moves: Allow / Step-up / Hold / Block |
| 2. Scam warning screen | Red-flag questions in English and Hindi, cooling-off timer, enforced server-side |
| 3. Trusted person approval | A relative the customer chose must approve payments above a limit; guarded against coercion |
| 4. Stop Switch | Stop all payments instantly from any channel; turning it off is deliberately slow |
| 5. Cross-bank mule tracing | Shared pseudonymised money map: trace stolen money hop by hop, score mules, find rings, freeze |

## Repository layout
- `01_research/` — research brief on current threats to Indian banking (with sources)
- `02_solution_design/` — one design document per layer
- `03_implementation/fraud_engine/` — the FastAPI app, dashboards and tests (see its README for the demo scripts)
- `04_pitch_deck/KavachPay_pitch_deck.pdf` — 15-slide pitch deck for bank / RBI officials

## Quick start
```bash
cd 03_implementation/fraud_engine
pip install -r requirements.txt
python -m uvicorn app:app --port 8000
```
- Analyst dashboard: http://127.0.0.1:8000/
- Customer + trusted-person app: http://127.0.0.1:8000/app
- Cross-bank mule trace: http://127.0.0.1:8000/trace

The model trains automatically on first start (synthetic data, ~1 minute). Run tests with `python -m pytest tests`.

## Honest limits
All data is synthetic, so accuracy figures will be lower on real bank data. Not built yet: device-integrity
checks, payment-portal anomaly detection, tamper-proof maker-checker.
