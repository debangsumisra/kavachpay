"""Generates live demo transactions for each attack scenario, using real entities from the Store."""
import random

from store import Store

SCENARIO_INFO = {
    "normal": "Everyday payment to a known payee or shop",
    "big_legit": "Genuine large payment (e.g. bike purchase) to a new but long-standing account",
    "digital_arrest": "Victim on a video call with a fake 'CBI officer' transfers savings to a mule",
    "account_takeover": "Fake KYC APK stole credentials; attacker pays from a new device at night",
    "mule_inflow": "Many different victims of an investment/task scam pay the same new account",
    "portal_heist": "Compromised corporate payment portal fans out money to many new accounts (MahaPay-style)",
}


class Simulator:
    def __init__(self, store: Store, seed: int = 11, is_stopped=lambda cid: False):
        self.s = store
        self.rng = random.Random(seed)
        self.hot_mule_id: str | None = None
        self.hot_mule_uses = 0
        self.is_stopped = is_stopped  # skip customers whose Stop Switch is on, so the demo keeps flowing

    def _pick(self, kind):
        pool = [c for c in self.s.customers.values() if c.kind == kind]
        live = [c for c in pool if not self.is_stopped(c.id)]
        return self.rng.choice(live or pool)

    def _retail(self):
        return self._pick("retail")

    def _corporate(self):
        return self._pick("corporate")

    def _of_kind(self, kind, unflagged=False):
        pool = [b for b in self.s.beneficiaries.values() if b.kind == kind and not (unflagged and b.flagged)]
        return self.rng.choice(pool)

    def _req(self, c, b, amount, hour, device, on_call, scenario):
        return {"customer_id": c.id, "beneficiary_id": b.id, "amount": round(amount, 2), "hour": hour,
                "device_id": device, "on_call": on_call, "scenario": scenario}

    def generate(self, scenario: str) -> list[dict]:
        r = self.rng
        if scenario == "normal":
            c = self._retail()
            bid = r.choice(sorted(c.known_beneficiaries))
            amt = max(50.0, r.gauss(c.avg_amount, c.std_amount))
            return [self._req(c, self.s.beneficiaries[bid], amt, r.randint(c.usual_start, c.usual_end),
                              f"dev-{c.id}", False, scenario)]
        if scenario == "big_legit":
            c = self._retail()
            b = self.s.add_beneficiary("personal", account_age_days=r.randint(1500, 4000))
            return [self._req(c, b, c.avg_amount * r.uniform(8, 15), r.randint(c.usual_start, c.usual_end),
                              f"dev-{c.id}", False, scenario)]
        if scenario == "digital_arrest":
            c = self._retail()
            b = self._of_kind("mule", unflagged=True)
            return [self._req(c, b, min(4.5e6, c.avg_amount * r.uniform(40, 120)), r.randint(11, 16),
                              f"dev-{c.id}", True, scenario)]
        if scenario == "account_takeover":
            c = self._retail()
            b = self._of_kind("mule", unflagged=True)
            return [self._req(c, b, c.avg_amount * r.uniform(10, 30), r.randint(1, 4),
                              f"dev-attacker-{r.randint(1000, 9999)}", False, scenario)]
        if scenario == "mule_inflow":
            # same fresh mule keeps receiving from different victims -> its score climbs
            if self.hot_mule_id is None or self.hot_mule_uses >= 25:
                self.hot_mule_id = self.s.add_beneficiary("mule", account_age_days=r.randint(5, 20)).id
                self.hot_mule_uses = 0
            self.hot_mule_uses += 1
            c = self._retail()
            return [self._req(c, self.s.beneficiaries[self.hot_mule_id], c.avg_amount * r.uniform(0.8, 3),
                              r.randint(c.usual_start, c.usual_end), f"dev-{c.id}", False, scenario)]
        if scenario == "portal_heist":
            c = self._corporate()
            device = f"dev-portal-session-{r.randint(1000, 9999)}"
            hour = r.randint(0, 23)
            out = []
            for i in range(12):
                b = (self._of_kind("mule") if i % 3 == 0 else
                     self.s.add_beneficiary("mule", account_age_days=r.randint(2, 25), passthrough_ratio=r.uniform(0.6, 0.95)))
                out.append(self._req(c, b, c.avg_amount * r.uniform(0.3, 1.2), hour, device, False, scenario))
            return out
        raise ValueError(f"unknown scenario '{scenario}'. Options: {list(SCENARIO_INFO)}")
