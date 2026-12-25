# Solution 1d — "Stop All Payments" (Stop Switch)

## Why
When a customer realises something is wrong (they installed a strange APK, a "CBI officer" is still on the
line, their phone was stolen) they need **one action that freezes every outgoing debit right now**,
without having to call a helpline and wait. RBI's 2026 draft directions propose exactly this "Stop Switch":
immediately disable customer-initiated debits, subject to specified exceptions, without affecting credits.

## Core idea: asymmetric friction
| | Turning ON | Turning OFF |
|---|---|---|
| Who | Customer (app, SMS "STOP", IVR, branch), **trusted person**, **bank risk engine** | Customer only |
| Device | Any | Registered phone only |
| During a call | Allowed | **Refused** (a scammer may be coaching) |
| Speed | Instant | After a **delay** (demo 60 s; real e.g. 24 h) |
| Oversight | Trusted person notified | Trusted person notified and can press **"Keep payments stopped"** |

Pressing STOP can only ever *protect* the account, so it should have no friction at all, even if an attacker presses it.
Turning payments back on is what a scammer wants, so it gets every safeguard.

## What happens when it's ON
- Every new customer-initiated debit is **rejected before scoring** (`STOPPED` / `REJECTED_STOP_SWITCH`), with no side effects.
- Payments still waiting (step-up, safety hold, trusted-person approval) are **cancelled** (`CANCELLED_BY_STOP_SWITCH`) and pending trusted-person requests are closed.
- **Exceptions:** pre-registered mandates (EMI, SIP, insurance auto-debits) still run, so the customer doesn't default on a loan.
- **Inward credits are unaffected**: salary, refunds and pensions still arrive.
- State is stored in the database, so it survives restarts.

## Automatic activation
If the engine **blocks** a payment whose pattern is **account takeover** (new device + high risk), the bank
turns the Stop Switch on automatically (`bank_auto`). The attacker's next attempt is rejected outright, and
they can't re-enable it because re-enabling only works from the customer's registered phone.
Digital-arrest blocks do *not* auto-stop: there the device is genuine and the block itself already stops the scam.
Toggle with `KAVACH_AUTO_STOP_ON_TAKEOVER`.

## Where the button appears
- Customer app home: **⛔ Stop all payments** (two taps: button, then confirm).
- On every **blocked** screen ("Stop all payments now").
- Trusted person's app: **⛔ Stop Arjun's payments**, also on the urgent-alert card.
- Demo panel: simulate an SMS "STOP" to the bank.

## Audit trail
Every activation, re-enable request, veto and re-enable is logged (`stop_events`) with channel and actor,
visible at `GET /api/customers/{id}/stop`.
