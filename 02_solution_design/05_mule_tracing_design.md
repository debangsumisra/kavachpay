# Solution 2 — Cross-bank Mule Account Tracing

## Why
Every scam ends in mule accounts. In the Dec 2026 Bank of Maharashtra heist, ₹92.5 crore went out in
~1,113 payments to ~1,100 accounts at ~57 banks in four days. I4C has flagged ~32 lakh mule accounts. Yet each
bank only sees its own slice: an L2 or L3 mule that receives from two other accounts and pays out to an ATM
looks almost normal to its own bank. Police froze only ₹9–17.5 crore of the ₹92.5 crore, because by the time
the trail was followed the money had been cashed out.

## Idea: a shared fund-flow graph
Banks share pseudonymised payment records (HMAC of bank + account number with a consortium key held in an
HSM; names visible only to the account's own bank) with a neutral operator such as I4C, NPCI or an IBA
consortium. On that shared graph we run:

### 1. Money trail from a fraud report
- Start at the victim's payment(s) and follow the money **hop by hop, across banks, in time order**.
- **FIFO taint rule:** stolen money arriving at an account is assumed to leave first, on the account's
  next outgoing payments after it arrived.
- For every account the trail shows what came in, what was passed on, and **what is still sitting there,
  which can be frozen now**. Cash-out points (ATM, crypto exchanges, overseas remittance) are shown as exits.
- **Golden-hour panel:** amount still freezable grouped by bank, with one button that sends freeze requests to all of them.
- **Freezing works going forward:** a frozen account can still receive money but can't send it on, and the trail updates live.

### 2. Explainable mule score per account (0–100)
| Signal | Why it matters |
|---|---|
| Share of inflow that traces back to **reported fraud** (any bank's victims) | the strongest signal, and only visible cross-bank |
| Young account receiving from many different senders | collector mules |
| Passes on ≥85% of what it receives | layering |
| Money leaves within ~90 min | mules don't keep balances |
| Outflow mostly cashed out (ATM / crypto / overseas) | exit mules |
| Phone shared with ≥2 other accounts | mule rings are opened on a few handsets; only visible cross-bank |

Merchants, which also receive from many people, aren't flagged: they are old accounts, keep balances and don't cash out.

### 3. Mule rings
Accounts that are suspicious (score ≥ 40) and share a phone, or pay each other while both score ≥ 60, are
grouped together. A ring usually spans several banks, and it can be frozen as a unit.

## Results on the synthetic network
12 banks, ~1,070 accounts, ~8,300 payments over 72 h, 8 fraud campaigns (investment, digital arrest, task scam,
portal heist), and 116 true mules:

| View | Precision | Recall |
|---|---|---|
| **Shared consortium** | 1.00 | **0.90** |
| Each bank alone | 1.00 | 0.18 |

**Caveat:** the data is synthetic and cleaner than reality, so real precision would be lower. The result to
present is the **gap** between the two views, not the absolute numbers.

## Connected to the rest of KavachPay
- Every KavachPay payment that actually leaves an account is added to the graph. Payments that are blocked or
  held never moved money, so there is nothing to trace for them.
- If the payee is a mule, the money starts moving within seconds (compressed time for the demo), and the trail is live.
- The analyst dashboard has **🔎 Trace where this money went** on every transaction.
- **Freezing a mule that is a KavachPay payee** puts it on the suspect list, so the risk engine blocks the next payment to it (registry floor 85).

## Production notes
- Edges come from banks' payment switches or NPCI in near real time. The operator never sees names.
- Freeze requests go to banks' nodal officers through the CFCFRMS / NCRP workflow, with legal basis (BNSS / PMLA).
- Data minimisation and purpose limitation follow the DPDP Act 2023. The consortium key rotates, and access is audited.
- Scale: graph database or streaming (Kafka + Flink) instead of Python lists, with incremental scoring.
