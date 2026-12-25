"""Cross-bank mule account tracing (consortium view).

Each bank only sees its own slice of a fraud: in the 2026 Bank of Maharashtra heist, money fanned out to
~1,100 accounts at 57 banks within hours. This module models a shared fund-flow graph that banks feed with
pseudonymised payment records (as an I4C / NPCI-run consortium could), and runs three analytics on it:

  1. trace()  - follow stolen money hop by hop across banks from a fraud report; show what is still
                sitting in accounts (freezable now) vs already cashed out (ATM / crypto / overseas).
  2. scores() - explainable mule-likelihood score per account from graph behaviour.
  3. rings()  - groups of mule accounts linked by shared devices and layered money flows.

Privacy: account ids are keyed hashes (HMAC) of bank+account number, and holder names are shown only for
the viewing bank's own accounts.
All data here is synthetic.
"""
import bisect
import hashlib
import hmac
import random
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush

BANKS = ["SBI", "HDFC", "ICICI", "Axis", "PNB", "Bank of Baroda", "Kotak", "Canara", "Union Bank",
         "IDFC First", "Yes Bank", "IndusInd"]
VIEWER_BANK = "KavachPay Bank"
EXIT = "EXIT"
EXIT_CHANNELS = ("ATM", "CRYPTO", "INTL")
CITIES = ["Jamtara", "Nuh", "Bharatpur", "Deoghar", "Kolkata", "Delhi", "Mumbai", "Hyderabad", "Jaipur", "Patna"]
CONSORTIUM_KEY = b"demo-consortium-key"  # production: held in an HSM, never by a single bank
MULE_THRESHOLD = 60

FIRST = ["Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Sneha", "Arjun", "Kavya", "Rahul", "Meera", "Imran",
         "Fatima", "Suresh", "Lakshmi", "Deepak", "Pooja", "Karan", "Nisha", "Manoj", "Divya", "Sunil", "Rekha"]
LAST = ["Sharma", "Patel", "Reddy", "Iyer", "Singh", "Das", "Khan", "Nair", "Gupta", "Joshi", "Mehta", "Rao",
        "Yadav", "Kumar", "Mondal", "Verma"]


def pseudonym(bank: str, account_no: str) -> str:
    return hmac.new(CONSORTIUM_KEY, f"{bank}|{account_no}".encode(), hashlib.sha256).hexdigest()[:12]


@dataclass
class Account:
    id: str
    bank: str
    name: str
    kind: str            # personal | merchant | corporate | mule | exit
    age_days: int
    device: str
    city: str
    truth_mule: bool = False   # ground truth, used only for evaluation; never shown
    frozen_ts: float | None = None
    channel: str = ""          # for exit nodes: ATM | CRYPTO | INTL


@dataclass
class Edge:
    id: int
    ts: float
    src: str
    dst: str
    amount: float
    channel: str
    campaign: str | None = None


class Network:
    def __init__(self, seed: int = 21, now: float | None = None, generate: bool = True, scale: float = 1.0):
        self.rng = random.Random(seed)
        self.accounts: dict[str, Account] = {}
        self.edges: list[Edge] = []
        self.out: dict[str, list[Edge]] = defaultdict(list)
        self.inn: dict[str, list[Edge]] = defaultdict(list)
        self.cases: dict[str, dict] = {}
        self.campaigns: dict[str, dict] = {}
        self.store_map: dict[str, str] = {}  # live store beneficiary/customer id -> account id
        self._n = 0
        self._score_cache: tuple[float, dict] | None = None
        self.now0 = now or time.time()
        if generate:
            self._generate(scale)
            self.eval_metrics = self.evaluate()

    # ------------------------------------------------------------------ building
    def add_account(self, bank, kind, name=None, age_days=None, device=None, city=None, truth_mule=False,
                    channel="", acct_no=None) -> Account:
        r = self.rng
        self._n += 1
        aid = pseudonym(bank, acct_no or f"{self._n:09d}")
        a = Account(aid, bank, name or f"{r.choice(FIRST)} {r.choice(LAST)}", kind,
                    age_days if age_days is not None else r.randint(200, 5000),
                    device or f"dev{self._n}", city or r.choice(CITIES), truth_mule, None, channel)
        self.accounts[aid] = a
        return a

    def add_edge(self, ts, src, dst, amount, channel="UPI", campaign=None) -> Edge:
        e = Edge(len(self.edges), ts, src, dst, round(amount, 2), channel, campaign)
        self.edges.append(e)
        bisect.insort(self.out[src], e, key=lambda x: x.ts)
        bisect.insort(self.inn[dst], e, key=lambda x: x.ts)
        self._score_cache = None
        return e

    def _exit_nodes(self):
        r = self.rng
        self.exits = {"ATM": [self.add_account("—", "exit", f"ATM cash-out · {c}", channel="ATM", city=c) for c in CITIES],
                      "CRYPTO": [self.add_account("—", "exit", n, channel="CRYPTO") for n in
                                 ("P2P crypto exchange A", "P2P crypto exchange B", "USDT OTC desk")],
                      "INTL": [self.add_account("—", "exit", n, channel="INTL") for n in
                               ("Overseas remittance (Dubai)", "Overseas remittance (Cambodia)")]}
        for lst in self.exits.values():
            for a in lst:
                a.age_days = 0

    def _generate(self, scale: float):
        r, now = self.rng, self.now0
        start = now - 72 * 3600
        self._exit_nodes()
        # ---- legitimate economy ----
        n_personal = int(900 * scale)
        personal = [self.add_account(r.choice(BANKS), "personal") for _ in range(n_personal)]
        for i in range(0, n_personal // 10, 2):  # some couples share a phone (legit shared device)
            personal[i + 1].device = personal[i].device
        for a in r.sample(personal, n_personal // 15):  # some genuinely new accounts
            a.age_days = r.randint(5, 60)
        merchants = [self.add_account(r.choice(BANKS), "merchant", f"Merchant #{i}", age_days=r.randint(500, 5000))
                     for i in range(int(50 * scale))]
        corporates = [self.add_account(r.choice(BANKS), "corporate", n, age_days=r.randint(2000, 8000))
                      for n in ("Sahyadri Infra Pvt Ltd", "Deccan Rural Roads Agency", "Konkan Facilities", "Indus Textiles",
                                "Narmada Logistics", "Ganga Foods")]
        for p in personal:
            if r.random() < 0.3:
                self.add_edge(r.uniform(start, now), r.choice(corporates).id, p.id, r.uniform(15000, 90000), "NEFT")
            for _ in range(r.randint(2, 10)):
                self.add_edge(r.uniform(start, now), p.id, r.choice(merchants).id, r.uniform(50, 4000))
            for _ in range(r.randint(0, 3)):
                self.add_edge(r.uniform(start, now), p.id, r.choice(personal).id, r.uniform(200, 15000))
            if r.random() < 0.25:  # legit ATM use (a hard negative for "cash-out" signals)
                self.add_edge(r.uniform(start, now), p.id, r.choice(self.exits["ATM"]).id, r.uniform(500, 10000), "ATM")
        for m in merchants:  # merchants settle to a supplier occasionally
            for _ in range(r.randint(1, 3)):
                self.add_edge(r.uniform(start, now), m.id, r.choice(corporates).id, r.uniform(20000, 200000), "NEFT")
        # ---- fraud campaigns ----
        plan = ["investment", "investment", "investment", "digital_arrest", "digital_arrest", "task", "task", "portal_heist"]
        for i, kind in enumerate(plan):
            self._campaign(f"F{i + 1}", kind, r.uniform(start + 3600, now - 3 * 3600), personal, corporates)

    def _new_mules(self, n, ring_devices, cid, age=(3, 90)):
        r = self.rng
        return [self.add_account(r.choice(BANKS), "mule", age_days=r.randint(*age),
                                 device=r.choice(ring_devices) if r.random() < 0.8 else None, truth_mule=True)
                for _ in range(n)]

    def _campaign(self, cid, kind, t0, personal, corporates, live=False):
        r = self.rng
        P = {  # victims, victim amount, L1, L2, L3, exit channels, victim spread (h)
            "investment": ((15, 40), (5000, 200000), (4, 6), (2, 3), (1, 2), ("CRYPTO", "ATM"), 24),
            "digital_arrest": ((1, 3), (300000, 3000000), (3, 5), (2, 4), (0, 1), ("INTL", "CRYPTO"), 6),
            "task": ((20, 50), (1000, 30000), (2, 3), (1, 2), (0, 0), ("ATM",), 24),
            "portal_heist": ((1, 1), (0, 0), (40, 70), (6, 10), (0, 0), ("ATM",), 0),
            "live": ((1, 1), (40000, 250000), (1, 1), (2, 3), (0, 1), ("ATM", "CRYPTO"), 0),
        }[kind]
        ring = [f"ring-{cid}-{k}" for k in range(r.randint(1, 3))]
        layers = [self._new_mules(r.randint(*P[2]), ring, cid)]
        for rng_n in (P[3], P[4]):
            n = r.randint(*rng_n)
            if n:
                layers.append(self._new_mules(n, ring, cid, age=(10, 400)))
        self.campaigns[cid] = {"id": cid, "kind": kind, "layers": [[a.id for a in L] for L in layers], "exits": P[5]}

        victims, seeds = [], []
        if kind == "portal_heist":
            victim = r.choice(corporates)
            for i, m in enumerate(layers[0]):
                seeds.append(self.add_edge(t0 + i * r.uniform(20, 90), victim.id, m.id, r.uniform(50000, 300000), "IMPS", cid))
            victims = [victim]
        else:
            for _ in range(r.randint(*P[0])):
                v = r.choice(personal) if not live else self.add_account(r.choice(BANKS), "personal")
                victims.append(v)
                for _ in range(r.randint(1, 3) if kind == "digital_arrest" else 1):
                    ts = t0 + r.uniform(0, P[6] * 3600)
                    seeds.append(self.add_edge(ts, v.id, r.choice(layers[0]).id, r.uniform(*P[1]), "IMPS", cid))

        # forward money layer by layer: each credit is passed on 85-98% after a short dwell
        queue = [(e.ts, e.dst, e.amount, 0) for e in seeds]
        layer_of = {a.id: i for i, L in enumerate(layers) for a in L}
        while queue:
            ts, acc, amt, _ = queue.pop()
            li = layer_of[acc]
            fwd = amt * r.uniform(0.85, 0.98)
            parts = 1 if fwd < 20000 else r.randint(1, 2)
            for _ in range(parts):
                dwell = r.uniform(*((8, 40) if live else (120, 3600)))
                share = fwd / parts
                if li + 1 < len(layers):
                    nxt = r.choice(layers[li + 1])
                    queue.append((ts + dwell, nxt.id, share, 0))
                    self.add_edge(ts + dwell, acc, nxt.id, share, "IMPS", cid)
                else:
                    ch = r.choice(P[5])
                    self.add_edge(ts + dwell, acc, r.choice(self.exits[ch]).id, share, ch, cid)

        # most victims report (to NCRP / their bank) within hours; reports drive tracing and scoring
        for v in victims:
            v_seeds = [e for e in seeds if e.src == v.id]
            if not v_seeds or (kind != "portal_heist" and not live and r.random() > 0.7):
                continue
            case_id = f"{cid}-{len(self.cases) + 1}"
            first_ts = min(e.ts for e in v_seeds)
            self.cases[case_id] = {
                "id": case_id, "campaign": cid, "kind": kind, "victim": v.id, "victim_bank": v.bank,
                "ts": first_ts, "report_ts": first_ts + (r.uniform(600, 6 * 3600) if not live else 0),
                "amount": round(sum(e.amount for e in v_seeds), 2), "seed_edges": [e.id for e in v_seeds],
                "live": live}
        return victims, seeds

    # ------------------------------------------------------------------ live integration
    def ensure_store_account(self, store_id: str, bank: str, name: str, kind: str) -> str:
        if store_id not in self.store_map:
            a = self.add_account(bank, kind, name, age_days=12 if kind == "mule" else None,
                                 truth_mule=kind == "mule", acct_no=store_id)
            self.store_map[store_id] = a.id
        return self.store_map[store_id]

    def record_payment(self, customer_id, customer_name, benef_id, benef_name, benef_bank, benef_kind,
                       amount, txn_id, now=None) -> str | None:
        """A KavachPay payment actually left the customer's account. If the payee is a mule, the money starts
        moving on within seconds (compressed time for the demo). Returns a case id when it is traceable."""
        now = now or time.time()
        r = self.rng
        src = self.ensure_store_account(customer_id, VIEWER_BANK, customer_name, "personal")
        dst = self.ensure_store_account(benef_id, benef_bank, benef_name, "mule" if benef_kind == "mule" else "personal")
        e = self.add_edge(now, src, dst, amount, "UPI", f"T{txn_id}")
        if benef_kind != "mule":
            return None
        # layering by the mule ring: to 1-2 existing mules of another campaign, then cash-out
        donor = r.choice([c for c in self.campaigns.values() if c["kind"] != "live"])
        l2 = [r.choice(donor["layers"][min(1, len(donor["layers"]) - 1)]) for _ in range(r.randint(1, 2))]
        fwd = amount * r.uniform(0.9, 0.98) / len(l2)
        for acc in l2:
            t1 = now + r.uniform(8, 40)
            self.add_edge(t1, dst, acc, fwd, "IMPS", f"T{txn_id}")
            ch = r.choice(donor["exits"])
            self.add_edge(t1 + r.uniform(30, 120), acc, r.choice(self.exits[ch]).id, fwd * 0.97, ch, f"T{txn_id}")
        case_id = f"T{txn_id}"
        self.cases[case_id] = {"id": case_id, "campaign": None, "kind": "kavachpay_payment", "victim": src,
                               "victim_bank": VIEWER_BANK, "ts": now, "report_ts": now, "amount": amount,
                               "seed_edges": [e.id], "live": True}
        return case_id

    def simulate_live_scam(self, now=None) -> dict:
        """Demo: a new scam where the victim's money left 15 s ago and is moving through mules right now."""
        now = now or time.time()
        cid = f"L{len(self.campaigns) + 1}"
        self._campaign(cid, "live", now - 15, [], [], live=True)
        return max((c for c in self.cases.values() if c["campaign"] == cid), key=lambda c: c["ts"])

    def freeze(self, account_ids: list[str], at: float | None = None) -> list[str]:
        at = at or time.time()
        done = []
        for aid in account_ids:
            a = self.accounts.get(aid)
            if a and a.kind != "exit" and a.frozen_ts is None:
                a.frozen_ts = at
                done.append(aid)
        self._score_cache = None
        return done

    def store_ids_for(self, account_ids) -> list[str]:
        rev = {v: k for k, v in self.store_map.items()}
        return [rev[a] for a in account_ids if a in rev]

    # ------------------------------------------------------------------ tracing
    def _blocked(self, e: Edge) -> bool:
        a = self.accounts[e.src]
        return a.frozen_ts is not None and e.ts >= a.frozen_ts

    def trace(self, seed_edges: list[Edge], now: float | None = None, max_depth: int = 8,
              visible=None) -> dict:
        """FIFO taint tracing: stolen money arriving at an account is assumed to leave first, on the account's
        next outgoing payments (only those after it arrived and already executed). Whatever is not passed on
        is still in the account: freezable."""
        now = now or time.time()
        cap: dict[int, float] = {}
        tedge: dict[int, float] = defaultdict(float)
        node = defaultdict(lambda: {"in": 0.0, "out": 0.0, "held": 0.0, "depth": 99, "first_ts": None})
        heap = []
        for e in seed_edges:
            if e.ts <= now:
                heappush(heap, (e.ts, e.id, e.dst, e.amount, 1))
                tedge[e.id] += e.amount
                v = node[e.src]
                v["out"] += e.amount
                v["depth"] = 0
        while heap:
            t, _, acc, amt, depth = heappop(heap)
            n = node[acc]
            n["in"] += amt
            n["depth"] = min(n["depth"], depth)
            n["first_ts"] = t if n["first_ts"] is None else min(n["first_ts"], t)
            if self.accounts[acc].kind == "exit" or depth >= max_depth:
                n["held"] += amt
                continue
            remaining = amt
            outs = self.out[acc]
            i = bisect.bisect_left(outs, t, key=lambda x: x.ts)
            for e in outs[i:]:
                if e.ts > now or remaining <= 0.01:
                    break
                if self._blocked(e) or (visible and not visible(e)):
                    continue
                c = cap.get(e.id, e.amount)
                if c <= 0.01:
                    continue
                take = min(c, remaining)
                cap[e.id] = c - take
                tedge[e.id] += take
                n["out"] += take
                remaining -= take
                heappush(heap, (e.ts, e.id, e.dst, take, depth + 1))
            n["held"] += remaining
        return {"nodes": dict(node), "edges": dict(tedge)}

    def case_edges(self, case: dict) -> list[Edge]:
        return [self.edges[i] for i in case["seed_edges"]]

    def trace_case(self, case_id: str, now: float | None = None) -> dict:
        now = now or time.time()
        case = self.cases[case_id]
        raw = self.trace(self.case_edges(case), now)
        scores = self.scores(now)
        nodes, held_by_bank, exited = [], defaultdict(lambda: {"amount": 0.0, "accounts": []}), defaultdict(float)
        frozen_total = held_total = 0.0
        for aid, n in raw["nodes"].items():
            a = self.accounts[aid]
            status = "victim" if n["depth"] == 0 else "exit" if a.kind == "exit" else \
                "frozen" if a.frozen_ts is not None and n["held"] > 0.5 else "held" if n["held"] > 0.5 else "passed"
            if status == "exit":
                exited[a.channel] += n["in"]
            elif status == "frozen":
                frozen_total += n["held"]
            elif status == "held":
                held_total += n["held"]
                hb = held_by_bank[a.bank]
                hb["amount"] += n["held"]
                hb["accounts"].append({"id": aid, "amount": round(n["held"], 2)})
            s = scores.get(aid)
            nodes.append({**self.display(aid), "depth": n["depth"], "tainted_in": round(n["in"], 2),
                          "tainted_out": round(n["out"], 2), "held": round(n["held"], 2), "status": status,
                          "score": s["score"] if s else None})
        edges = [{"src": self.edges[i].src, "dst": self.edges[i].dst, "amount": round(v, 2),
                  "channel": self.edges[i].channel, "ts": self.edges[i].ts} for i, v in raw["edges"].items()]
        banks = {n["bank"] for n in nodes if n["status"] not in ("victim", "exit")}
        return {
            "case": {**case, "victim_display": self.display(case["victim"])},
            "now": now, "elapsed_seconds": round(now - case["ts"]),
            "nodes": nodes, "edges": edges,
            "summary": {
                "stolen": case["amount"], "held": round(held_total, 2), "frozen": round(frozen_total, 2),
                "exited": round(sum(exited.values()), 2), "exited_by_channel": {k: round(v, 2) for k, v in exited.items()},
                "banks_involved": len(banks), "accounts_involved": sum(1 for n in nodes if n["status"] not in ("victim", "exit")),
                "max_depth": max((n["depth"] for n in nodes if n["status"] != "exit"), default=0),
                "held_by_bank": sorted(({"bank": b, "amount": round(v["amount"], 2), "accounts": v["accounts"]}
                                        for b, v in held_by_bank.items()), key=lambda x: -x["amount"]),
            }}

    # ------------------------------------------------------------------ scoring
    def _features(self, aid, now, taint_in, device_count, visible=None):
        ins = [e for e in self.inn[aid] if e.ts <= now and (not visible or visible(e))]
        outs = [e for e in self.out[aid] if e.ts <= now and not self._blocked(e) and (not visible or visible(e))]
        tin, tout = sum(e.amount for e in ins), sum(e.amount for e in outs)
        dwell = []
        for e in ins:
            j = bisect.bisect_left(outs, e.ts, key=lambda x: x.ts)
            if j < len(outs):
                dwell.append(outs[j].ts - e.ts)
        a = self.accounts[aid]
        return {
            "unique_senders": len({e.src for e in ins}), "unique_receivers": len({e.dst for e in outs}),
            "total_in": round(tin, 2), "total_out": round(tout, 2),
            "passthrough": round(tout / tin, 3) if tin else 0.0,
            "median_dwell_min": round(statistics.median(dwell) / 60, 1) if dwell else None,
            "exit_share": round(sum(e.amount for e in outs if self.accounts[e.dst].kind == "exit") / tout, 3) if tout else 0.0,
            "fraud_inflow_share": round(min(1.0, taint_in.get(aid, 0) / tin), 3) if tin else 0.0,
            "shared_device_accounts": device_count.get(a.device, 1) - 1,
            "account_age_days": a.age_days,
        }

    @staticmethod
    def _score(f) -> tuple[int, list[str]]:
        pts, why = 0, []

        def add(p, txt):
            nonlocal pts
            pts += p
            why.append(txt)
        if f["fraud_inflow_share"] >= 0.5:
            add(35, f"{f['fraud_inflow_share']:.0%} of money received traces back to reported fraud")
        elif f["fraud_inflow_share"] >= 0.1:
            add(25, f"{f['fraud_inflow_share']:.0%} of money received traces back to reported fraud")
        if f["unique_senders"] >= 10 and f["account_age_days"] < 120:
            add(25, f"Young account ({f['account_age_days']} days) received from {f['unique_senders']} different senders")
        elif f["unique_senders"] >= 5 and f["account_age_days"] < 120:
            add(10, f"Young account received from {f['unique_senders']} senders")
        if f["passthrough"] >= 0.85 and f["total_in"] >= 10000:
            add(20, f"Passes on {f['passthrough']:.0%} of what it receives")
        if f["median_dwell_min"] is not None and f["median_dwell_min"] < 90 and f["total_in"] >= 10000:
            add(15, f"Money leaves within ~{f['median_dwell_min']:.0f} min of arriving")
        if f["exit_share"] >= 0.5 and f["total_out"] >= 10000 and f["passthrough"] >= 0.5:
            add(15, f"{f['exit_share']:.0%} of outflow is cashed out (ATM / crypto / overseas)")
        if f["shared_device_accounts"] >= 2:
            add(15, f"Opened/used on a phone shared with {f['shared_device_accounts']} other accounts")
        if f["account_age_days"] < 60:
            add(5, "Account opened less than 60 days ago")
        return min(100, pts), why

    def _taint_index(self, now, cases, visible=None) -> dict:
        taint = defaultdict(float)
        for c in cases:
            raw = self.trace(self.case_edges(c), now, visible=visible)
            for aid, n in raw["nodes"].items():
                if n["depth"] > 0:
                    taint[aid] += n["in"]
        return taint

    def scores(self, now: float | None = None) -> dict:
        now = now or time.time()
        if self._score_cache and now - self._score_cache[0] < 3:
            return self._score_cache[1]
        reported = [c for c in self.cases.values() if c["report_ts"] <= now]
        taint = self._taint_index(now, reported)
        devices = defaultdict(int)
        for a in self.accounts.values():
            if a.kind != "exit":
                devices[a.device] += 1
        out = {}
        for aid, a in self.accounts.items():
            if a.kind in ("exit", "corporate"):
                continue
            f = self._features(aid, now, taint, devices)
            s, why = self._score(f)
            out[aid] = {"score": s, "reasons": why, "features": f}
        self._score_cache = (now, out)
        return out

    # ------------------------------------------------------------------ evaluation
    def evaluate(self, now: float | None = None) -> dict:
        """Mule detection with the shared consortium view vs. each bank alone (ground truth is synthetic)."""
        now = now or time.time()

        def prf(pred, truth):
            tp = sum(1 for k in pred if pred[k] and truth[k])
            fp = sum(1 for k in pred if pred[k] and not truth[k])
            fn = sum(1 for k in pred if not pred[k] and truth[k])
            return {"precision": round(tp / (tp + fp), 3) if tp + fp else 0.0,
                    "recall": round(tp / (tp + fn), 3) if tp + fn else 0.0, "tp": tp, "fp": fp, "fn": fn}

        scored = {k: v for k, v in self.scores(now).items() if self.accounts[k].kind != "corporate"}
        truth = {k: self.accounts[k].truth_mule for k in scored}
        consortium = prf({k: v["score"] >= MULE_THRESHOLD for k, v in scored.items()}, truth)

        # single bank: sees only payments touching its own accounts, only its own customers' fraud reports,
        # and only device links among its own accounts
        pred = {}
        for bank in BANKS:
            own = {aid for aid, a in self.accounts.items() if a.bank == bank}

            def visible(e, own=own):
                return e.src in own or e.dst in own
            reported = [c for c in self.cases.values() if c["report_ts"] <= now and c["victim_bank"] == bank]
            taint = self._taint_index(now, reported, visible)
            devices = defaultdict(int)
            for aid in own:
                devices[self.accounts[aid].device] += 1
            for aid in own & scored.keys():
                pred[aid] = self._score(self._features(aid, now, taint, devices, visible))[0] >= MULE_THRESHOLD
        single = prf(pred, {k: truth[k] for k in pred})
        return {"threshold": MULE_THRESHOLD, "consortium": consortium, "single_bank": single,
                "mules_in_network": sum(truth.values()), "accounts_scored": len(scored)}

    # ------------------------------------------------------------------ rings
    def rings(self, now: float | None = None) -> list[dict]:
        sc = self.scores(now)
        sus = {k for k, v in sc.items() if v["score"] >= 40}
        parent = {k: k for k in sus}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            parent[find(a)] = find(b)
        by_dev = defaultdict(list)
        for k in sus:
            by_dev[self.accounts[k].device].append(k)
        for members in by_dev.values():
            for m in members[1:]:
                union(members[0], m)
        for k in sus:
            for e in self.out[k]:
                if e.dst in sus and sc[k]["score"] >= MULE_THRESHOLD and sc[e.dst]["score"] >= MULE_THRESHOLD:
                    union(k, e.dst)
        groups = defaultdict(list)
        for k in sus:
            groups[find(k)].append(k)
        rings = []
        for members in groups.values():
            if len(members) < 3:
                continue
            ms = sorted(members, key=lambda k: -sc[k]["score"])
            exits = defaultdict(float)
            for k in ms:
                for e in self.out[k]:
                    if self.accounts[e.dst].kind == "exit" and not self._blocked(e):
                        exits[self.accounts[e.dst].channel] += e.amount
            rings.append({
                "size": len(ms), "banks": sorted({self.accounts[k].bank for k in ms}),
                "avg_score": round(sum(sc[k]["score"] for k in ms) / len(ms)),
                "total_in": round(sum(sc[k]["features"]["total_in"] for k in ms), 2),
                "shared_devices": len({self.accounts[k].device for k in ms}),
                "cashed_out": {k: round(v, 2) for k, v in exits.items()},
                "members": [{**self.display(k), "score": sc[k]["score"]} for k in ms],
                "frozen": sum(1 for k in ms if self.accounts[k].frozen_ts is not None)})
        rings.sort(key=lambda g: (-g["avg_score"], -g["size"]))
        for i, g in enumerate(rings, 1):
            g["id"] = f"R{i}"
        return rings

    # ------------------------------------------------------------------ display
    def display(self, aid: str) -> dict:
        a = self.accounts[aid]
        own = a.bank == VIEWER_BANK
        label = a.name if (own or a.kind in ("exit", "corporate", "merchant")) else f"{a.bank} ••{aid[-5:]}"
        return {"id": aid, "bank": a.bank, "label": label, "kind": "exit" if a.kind == "exit" else "account",
                "channel": a.channel or None, "frozen": a.frozen_ts is not None, "own_bank": own}

    def account_detail(self, aid: str, now: float | None = None) -> dict:
        now = now or time.time()
        a = self.accounts[aid]
        sc = self.scores(now).get(aid)
        ring = next((g["id"] for g in self.rings(now) if any(m["id"] == aid for m in g["members"])), None)

        def lst(edges, other):
            return [{"ts": e.ts, "amount": e.amount, "channel": e.channel, **{other: self.display(getattr(e, other))}}
                    for e in edges if e.ts <= now][-15:]
        return {**self.display(aid), "age_days": a.age_days, "score": sc["score"] if sc else None,
                "reasons": sc["reasons"] if sc else [], "features": sc["features"] if sc else None, "ring": ring,
                "incoming": lst(self.inn[aid], "src"), "outgoing": lst(self.out[aid], "dst")}

    def list_cases(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        out = []
        for c in self.cases.values():
            if c["report_ts"] <= now:
                out.append({k: c[k] for k in ("id", "kind", "ts", "report_ts", "amount", "victim_bank", "live")}
                           | {"victim": self.display(c["victim"])["label"]})
        return sorted(out, key=lambda c: -c["ts"])

    def summary(self, now: float | None = None) -> dict:
        now = now or time.time()
        sc = self.scores(now)
        return {"viewer_bank": VIEWER_BANK, "banks": len(BANKS),
                "accounts": sum(1 for a in self.accounts.values() if a.kind != "exit"),
                "payments": sum(1 for e in self.edges if e.ts <= now),
                "flagged": sum(1 for v in sc.values() if v["score"] >= MULE_THRESHOLD),
                "frozen": sum(1 for a in self.accounts.values() if a.frozen_ts is not None),
                "reports": len(self.list_cases(now)), "rings": len(self.rings(now)),
                "evaluation": self.eval_metrics if hasattr(self, "eval_metrics") else None}
