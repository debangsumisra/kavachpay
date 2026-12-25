"""In-memory state of customers and beneficiary accounts (stands in for the bank's core/CBS data).

Keeps the rolling activity windows the engine needs: a customer's recent transactions and
every beneficiary's recent inbound payments (who paid it, when).
"""
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field

HOUR = 3600
DAY = 24 * HOUR

BANKS = ["SBI", "HDFC", "ICICI", "Axis", "PNB", "Bank of Baroda", "Kotak", "Canara", "Union Bank", "IDFC First"]
FIRST = ["Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Sneha", "Arjun", "Kavya", "Rahul", "Meera", "Imran",
         "Fatima", "Suresh", "Lakshmi", "Deepak", "Pooja", "Karan", "Nisha", "Manoj", "Divya", "Harpreet", "Joseph"]
LAST = ["Sharma", "Patel", "Reddy", "Iyer", "Singh", "Das", "Khan", "Nair", "Gupta", "Joshi", "Mehta", "Rao",
        "Banerjee", "Kulkarni", "Pillai", "Verma", "Gill", "D'Souza"]
MERCHANTS = ["FreshMart Groceries", "City Medicals", "Metro Electricity Board", "QuickFuel Petrol Pump",
             "Annapurna Restaurant", "BrightKids School Fees", "Galaxy Mobiles", "Sai Hardware"]
CORPORATES = ["Sahyadri Infra Pvt Ltd", "Deccan Rural Roads Agency (demo)", "Konkan Facilities Services"]


@dataclass
class Customer:
    id: str
    name: str
    kind: str  # retail | corporate
    avg_amount: float
    std_amount: float
    usual_start: int
    usual_end: int
    account_age_days: int
    known_devices: set = field(default_factory=set)
    known_beneficiaries: set = field(default_factory=set)
    txns: deque = field(default_factory=lambda: deque(maxlen=1000))  # (ts, amount, benef_id, was_new)


@dataclass
class Beneficiary:
    id: str
    name: str
    bank: str
    kind: str  # personal | merchant | mule
    account_age_days: int
    passthrough_ratio: float
    flagged: bool = False
    inbound: deque = field(default_factory=lambda: deque(maxlen=5000))  # (ts, sender_id, amount)


class Store:
    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)
        self.lock = threading.RLock()
        self.customers: dict[str, Customer] = {}
        self.beneficiaries: dict[str, Beneficiary] = {}
        self._seed()

    # ---------- seeding ----------
    def _name(self):
        return f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}"

    def add_beneficiary(self, kind: str, name: str | None = None, **kw) -> Beneficiary:
        r = self.rng
        bid = f"B{len(self.beneficiaries) + 1:04d}"
        if kind == "merchant":
            defaults = dict(account_age_days=r.randint(800, 5000), passthrough_ratio=r.uniform(0.1, 0.4))
        elif kind == "mule":
            defaults = dict(account_age_days=r.randint(3, 60), passthrough_ratio=r.uniform(0.85, 0.99))
        else:
            defaults = dict(account_age_days=r.randint(200, 5000), passthrough_ratio=r.uniform(0.0, 0.4))
        defaults.update(kw)
        b = Beneficiary(id=bid, name=name or self._name(), bank=r.choice(BANKS), kind=kind, **defaults)
        self.beneficiaries[bid] = b
        return b

    def _seed(self):
        r = self.rng
        now = time.time()
        personal = [self.add_beneficiary("personal") for _ in range(150)]
        merchants = [self.add_beneficiary("merchant", name=m) for m in MERCHANTS]
        mules = [self.add_beneficiary("mule", flagged=(i % 4 == 0)) for i in range(16)]

        # merchants and some mules already have inbound traffic from strangers today
        for m in merchants:
            for _ in range(r.randint(30, 200)):
                m.inbound.append((now - r.uniform(0, DAY), f"EXT{r.randint(1, 10**6)}", r.uniform(50, 3000)))
        for m in mules[: len(mules) // 2]:
            for _ in range(r.randint(8, 40)):
                m.inbound.append((now - r.uniform(0, DAY), f"EXT{r.randint(1, 10**6)}", r.uniform(2000, 50000)))

        for i in range(40):
            avg = r.uniform(800, 9000)
            c = Customer(id=f"C{i + 1:03d}", name=self._name(), kind="retail", avg_amount=avg,
                         std_amount=avg * r.uniform(0.3, 0.7), usual_start=r.randint(7, 10),
                         usual_end=r.randint(20, 23), account_age_days=r.randint(90, 5000))
            c.known_devices.add(f"dev-{c.id}")
            c.known_beneficiaries.update(b.id for b in r.sample(personal, r.randint(3, 7)))
            c.known_beneficiaries.update(b.id for b in r.sample(merchants, 3))
            self.customers[c.id] = c

        for j, name in enumerate(CORPORATES):
            avg = r.uniform(2e5, 8e5)
            c = Customer(id=f"K{j + 1:02d}", name=name, kind="corporate", avg_amount=avg,
                         std_amount=avg * 0.5, usual_start=9, usual_end=19,
                         account_age_days=r.randint(1500, 6000))
            c.known_devices.add(f"dev-{c.id}")
            c.known_beneficiaries.update(b.id for b in r.sample(personal, 10))
            self.customers[c.id] = c

    # ---------- live use ----------
    def context_for(self, customer_id: str, beneficiary_id: str, amount: float, hour: int,
                    device_id: str, on_call: bool, now: float | None = None) -> dict:
        now = now or time.time()
        with self.lock:
            c = self.customers[customer_id]
            b = self.beneficiaries[beneficiary_id]
            recent_1h = [t for t in c.txns if t[0] > now - HOUR]
            new_benefs_24h = {t[2] for t in c.txns if t[0] > now - DAY and t[3]}
            senders_24h = {s for ts, s, _ in b.inbound if ts > now - DAY}
            return {
                "amount": amount, "hour": hour,
                "cust_avg": c.avg_amount, "cust_std": c.std_amount,
                "usual_start": c.usual_start, "usual_end": c.usual_end,
                "customer_account_age_days": c.account_age_days,
                "is_new_beneficiary": beneficiary_id not in c.known_beneficiaries,
                "new_device": device_id not in c.known_devices,
                "on_call": on_call,
                "benef_age_days": b.account_age_days,
                "benef_unique_senders_24h": len(senders_24h),
                "benef_passthrough": b.passthrough_ratio,
                "benef_flagged": b.flagged,
                "sender_txns_1h": len(recent_1h),
                "sender_new_benef_24h": len(new_benefs_24h),
            }

    def record(self, customer_id: str, beneficiary_id: str, amount: float, completed: bool,
               now: float | None = None):
        """Record an attempt. Attempts count toward velocity even when blocked."""
        now = now or time.time()
        with self.lock:
            c = self.customers[customer_id]
            b = self.beneficiaries[beneficiary_id]
            was_new = beneficiary_id not in c.known_beneficiaries
            c.txns.append((now, amount, beneficiary_id, was_new))
            b.inbound.append((now, customer_id, amount))
            if completed:
                c.known_beneficiaries.add(beneficiary_id)

    def mark_known(self, customer_id: str, beneficiary_id: str):
        """Payee becomes a saved payee once a payment to it actually completes."""
        with self.lock:
            self.customers[customer_id].known_beneficiaries.add(beneficiary_id)

    def flag_beneficiary(self, beneficiary_id: str):
        with self.lock:
            self.beneficiaries[beneficiary_id].flagged = True
