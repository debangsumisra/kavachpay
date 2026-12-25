# Solution 1 — AI-Powered Real-Time Transaction Fraud Risk Engine ("KavachPay")

## Problem
A correct PIN + OTP proves *who is typing*, not *whether the payment is safe*. In India's biggest
2026 fraud types (UPI APP fraud, digital arrest, fake-APK account takeover, the ₹92.5 cr
Bank of Maharashtra portal heist) the credentials were valid — the **behaviour** was not.

## Idea
Score **every transaction before it is processed** (0–100) and take a graded action.

```
 Payment request ──► Context builder ──► Feature engine ──► ┌─ Rule engine (explainable) ─┐
 (customer, payee,     (customer profile,   (14 features)     │                             ├─► Risk score 0-100 ─► Decision ─► Case history
  amount, device,       payee profile,                        └─ ML model (gradient boost) ─┘      + reasons           (SQLite)
  call status)          recent activity)
```

## Signals used (features)
| # | Feature | Catches |
|---|---|---|
| 1 | `amount_ratio` – amount ÷ customer's average | unusual amount |
| 2 | `amount_zscore` | unusual amount (spread-aware) |
| 3 | `log_amount` | absolute size |
| 4 | `is_new_beneficiary` | first payment to this payee |
| 5 | `new_device` | fake-APK / SIM-swap account takeover |
| 6 | `on_active_call` | digital-arrest & vishing (victim coached on the phone) |
| 7 | `odd_hour` | outside the customer's normal hours |
| 8 | `benef_account_age_days` | freshly opened mule accounts |
| 9 | `benef_unique_senders_24h` | mule receiving from many strangers |
| 10 | `benef_passthrough_ratio` | money leaves the payee account immediately |
| 11 | `benef_flagged` | payee in I4C Suspect Registry / MuleHunter list |
| 12 | `sender_txns_1h` | velocity / burst |
| 13 | `sender_new_benef_24h` | fan-out to many new payees (portal-compromise pattern) |
| 14 | `customer_account_age_days` | new customers are riskier |

Merchants also receive from many senders — so "many senders" is only suspicious when combined
with a **young account** and/or **high pass-through**. The model learns this; the rules encode it explicitly.

## Scoring
`score = 0.6 × ML_probability × 100 + 0.4 × rule_score`, with a floor of 85 when the payee is on a suspect registry.

- **ML model** (HistGradientBoosting) — catches combinations of signals rules miss.
- **Rules** — give human-readable *reasons* (needed for RBI/auditors and for the customer message).

## Decisions
| Score | Decision | Action |
|---|---|---|
| 0–29 | **ALLOW** | Process normally |
| 30–59 | **STEP_UP** | Extra in-app authentication (biometric / device-bound confirmation) — *not* an SMS OTP the fraudster can phish |
| 60–79 | **HOLD** | Cooling-off hold, in-app warning screen ("Police never ask you to transfer money"), notify Trusted Person, analyst review |
| 80–100 | **BLOCK** | Block, freeze credit to the payee, open case, report to NCRP / 1930 |

Every scored transaction is stored with features + reasons → **fraud investigation history**; analysts mark cases as *Confirmed fraud* or *False positive* (this becomes future training data).

## Fit with RBI 2026 direction
- Risk-based authentication (RBI Authentication Directions, Apr 2026) → our STEP_UP tier.
- Debit hold on suspected fraud → our HOLD tier.
- Trusted Person / Stop Switch drafts → hooks in the HOLD action.
- MuleHunter.AI / I4C Suspect Registry → `benef_flagged` input.

## Prototype limits (be honest in the pitch)
- Trained on **synthetic** data modelled on reported fraud patterns; a real bank would retrain on its labelled history.
- "On active call" would come from the bank's mobile app (Android telephony state) — simulated here.
- Single-bank view; Phase 2 = cross-bank mule graph (Solution idea #1 from research).
