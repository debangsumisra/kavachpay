# Solution 1c — Trusted Person Approval

## Why
Digital-arrest and investment scams work by **isolating** the victim: "don't tell your family, this is a
secret investigation". The victim passes every check because they *believe* the scammer.
A second, independent human — someone the scammer is not talking to — breaks that isolation.
RBI's 2026 draft directions propose exactly this: a registered **Trusted Person** as an extra authentication factor.

## When the trusted person (TP) is involved
| Situation | What happens |
|---|---|
| Engine says **HOLD** | TP is asked **immediately**, in parallel with the customer's cooling-off. Money moves only if the customer passes the red-flag questions **and** the wait **and** the TP approves |
| **ALLOW / STEP-UP** but amount ≥ customer's chosen limit | Payment waits for TP approval (for STEP-UP: after the customer's fingerprint) |
| Engine says **BLOCK** | TP gets an **urgent alert**: "We blocked a payment by your father — looks like a digital-arrest scam. Call him now." |
| TP **declines** | Payment blocked (`BLOCKED_BY_TRUSTED_PERSON`), customer told to talk to them |
| TP **doesn't answer** in time | Request expires → **nothing is sent** (safe default) |
| Customer answers "yes" to a red-flag question | Blocked even if the TP already approved |

What the TP sees: amount, payee + bank, "new payee", account age, risk score, the scam warning title and
the top 3 reasons — plus: *"Call them on the number you already have, not a number from a message, before you decide."*

## Stopping scammers from abusing the feature
A scammer's obvious counter-moves are "add me as your trusted person" or "remove your son first".

| Attack | Defence |
|---|---|
| Victim coached to add the scammer during the call | Registration **refused during an active call** |
| Attacker with stolen credentials adds themselves | Refused from a **non-registered device** |
| Add a TP right before the scam payment | TP must **accept on their own phone**, then an **activation delay** (demo 20 s; real 24–48 h) |
| Remove the real TP before the payment | Removal refused during calls / from new devices; takes effect only after a **delay**, and the TP is **notified** ("if they're being pressured, call them") and keeps protecting meanwhile |
| Change TP while a payment is on hold | Refused while any payment is waiting for a safety check |
| Customer's (possibly infected) app approves for the TP | Approval needs a **one-time token** delivered only to the TP's app; never in the customer API; single-use; compared in constant time |

## Lifecycle additions
```
HOLD + TP            -> ON_HOLD -> (customer passes) AWAITING_TRUSTED_PERSON -> RELEASED_AFTER_WARNING
ALLOW >= limit       -> AWAITING_TRUSTED_PERSON -> COMPLETED
STEP_UP >= limit     -> AWAITING_STEP_UP -> AWAITING_TRUSTED_PERSON -> COMPLETED
TP declines          -> BLOCKED_BY_TRUSTED_PERSON
TP silent            -> EXPIRED_NO_APPROVAL
```

## Production notes (not in the prototype)
- TP authenticates in their own app (device binding + biometric); here the TP phone is simulated.
- Push notification + SMS fallback containing **no link** (links get spoofed).
- A TP should be an existing bank customer or KYC-verified, to stop fake "relatives".
- Elderly-customer mode: bank suggests a TP at onboarding for customers above 60.
