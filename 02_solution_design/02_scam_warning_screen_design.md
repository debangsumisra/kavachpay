# Solution 1b — In-App Scam Warning Screen

## Why
In APP fraud and digital-arrest scams the customer *wants* to pay — a scammer is coaching them live.
Blocking silently makes them try another bank; a generic "beware of fraud" banner gets clicked past.
What works is **friction + a message that names the exact scam they are in**, at the moment of payment.

## Screen per engine decision
| Decision | Customer sees |
|---|---|
| ALLOW | Normal success screen |
| STEP_UP | Short tailored note + **in-app fingerprint** confirmation (not SMS OTP — OTPs get phished/forwarded) |
| HOLD | **Safety hold**: tailored warning, "what to do now" tips, 4 red-flag questions, cooling-off timer. *Cancel* is the big green button; *Continue* is greyed until all answered **and** timer ends |
| BLOCK | Blocked screen: "Your money is safe — nothing was sent", tailored explanation, 1930 helpline + cybercrime.gov.in |

## Tailored messages (English + Hindi)
Pattern chosen from the engine's features, in priority order:
1. **digital_arrest** — on a call + large/new payee → "Police/CBI/ED never arrest anyone over a video call."
2. **account_takeover** — new device → "Did you install an app from a WhatsApp link (KYC, card activation, challan)?"
3. **fan_out** — many new payees in 24h → portal compromise.
4. **mule_payee** — payee young / many senders / passes money on / on registry → shows real numbers: "opened 12 days ago, paid by 23 people today".
5. **large_new_payee** — "This is 10x your usual payment and the first time you're paying this person."

## Red-flag questions (HOLD)
1. Is someone on a call or chat asking you to make this payment right now?
2. Did someone say they are from police, CBI, ED, customs, RBI, TRAI or your bank?
3. Were you promised high returns, a job, a prize or a refund?
4. Did you install an app or share your screen because someone asked you to?

Any **yes** → payment blocked, payee flagged, case noted for analysts — even if the customer pressed "continue".
Framed as "the bank will never blame you" so coached victims answer honestly.

## Enforced on the server, not the app
The app can be tampered with (malware, modified APK), so `/api/transactions/{id}/customer_response` enforces:
cooling-off time, all questions answered, any-yes-blocks, one response per transaction.
Cooling-off is 30 s in the demo (`KAVACH_COOLING_OFF_SECONDS`); a bank would use hours.

## Payment lifecycle
```
ALLOW   → COMPLETED
STEP_UP → AWAITING_STEP_UP → COMPLETED | CANCELLED_BY_CUSTOMER
HOLD    → ON_HOLD → CANCELLED_BY_CUSTOMER | BLOCKED_SCAM_CONFIRMED | RELEASED_AFTER_WARNING
BLOCK   → OPEN (fraud case) → CONFIRMED_FRAUD | FALSE_POSITIVE (analyst)
```
A payee becomes a "saved payee" only after a payment actually completes.

## Next hooks
- **Trusted Person** (RBI draft): on HOLD, also ask a registered relative to approve.
- **Stop Switch** button on the account-takeover screen.
- Real call-state detection via Android `TelephonyManager` / iOS `CallKit`; detect active screen-sharing.
