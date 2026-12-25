"""Synthetic training data modelled on fraud patterns reported in Indian banking (2025-26).

Each scenario produces a raw transaction context (see features.CTX_KEYS) and a label.
Legitimate "hard negatives" (big purchases, new phones, late-night payments, merchants with
many payers) are included so the model doesn't learn naive rules like "big amount = fraud".
"""
import random

import numpy as np

from features import FEATURES, build_features

SCENARIOS = {
    # name: (weight, is_fraud)
    "normal": (0.80, 0),
    "big_legit": (0.05, 0),          # buying a bike / paying rent deposit to new payee
    "legit_new_device": (0.03, 0),   # customer changed phone
    "legit_odd_hour": (0.02, 0),     # late-night genuine payment
    "digital_arrest": (0.025, 1),    # victim on a call with fake "CBI officer"
    "account_takeover": (0.025, 1),  # fake KYC APK / SIM swap, attacker's device
    "mule_payment": (0.03, 1),       # investment / task scam paying into mule account
    "portal_heist": (0.02, 1),       # compromised corporate portal fanning out (MahaPay-style)
}


def _customer(rng: random.Random, corporate: bool = False) -> dict:
    if corporate:
        avg = rng.uniform(1e5, 1e6)
        std = avg * rng.uniform(0.3, 0.7)
    else:
        avg = rng.uniform(500, 10000)
        std = avg * rng.uniform(0.3, 0.8)
    return {
        "cust_avg": avg,
        "cust_std": std,
        "usual_start": rng.randint(7, 10),
        "usual_end": rng.randint(20, 23),
        "customer_account_age_days": rng.choice([rng.randint(5, 60), rng.randint(60, 5000), rng.randint(300, 5000)]),
    }


def _usual_hour(rng, c):
    return rng.randint(c["usual_start"], c["usual_end"])


def _legit_payee(rng) -> dict:
    if rng.random() < 0.3:  # merchant: many payers, old account, settles slowly
        return {"benef_age_days": rng.randint(400, 5000), "benef_unique_senders_24h": rng.randint(10, 500),
                "benef_passthrough": rng.uniform(0.05, 0.5), "benef_flagged": False}
    return {"benef_age_days": rng.randint(60, 5000), "benef_unique_senders_24h": rng.randint(0, 3),
            "benef_passthrough": rng.uniform(0.0, 0.5), "benef_flagged": False}


def _mule_payee(rng) -> dict:
    return {"benef_age_days": rng.randint(2, 120), "benef_unique_senders_24h": rng.randint(1, 80),
            "benef_passthrough": rng.uniform(0.6, 0.99), "benef_flagged": rng.random() < 0.25}


def sample_context(scenario: str, rng: random.Random) -> dict:
    corporate = scenario == "portal_heist" or (scenario == "normal" and rng.random() < 0.05)
    c = _customer(rng, corporate)
    avg, std = c["cust_avg"], c["cust_std"]
    ctx = dict(c)
    ctx.update(on_call=False, new_device=False, is_new_beneficiary=False,
               sender_txns_1h=rng.randint(0, 2), sender_new_benef_24h=rng.randint(0, 1))

    if scenario == "normal":
        ctx.update(_legit_payee(rng))
        ctx.update(amount=max(10.0, rng.gauss(avg, std)), hour=_usual_hour(rng, c),
                   is_new_beneficiary=rng.random() < 0.15, new_device=rng.random() < 0.02,
                   on_call=rng.random() < 0.05)
        if corporate:
            ctx["sender_new_benef_24h"] = rng.randint(0, 5)
            ctx["sender_txns_1h"] = rng.randint(0, 6)
    elif scenario == "big_legit":
        ctx.update(_legit_payee(rng))
        ctx.update(amount=avg * rng.uniform(5, 25), hour=_usual_hour(rng, c),
                   is_new_beneficiary=rng.random() < 0.7, on_call=rng.random() < 0.15)
    elif scenario == "legit_new_device":
        ctx.update(_legit_payee(rng))
        ctx.update(amount=max(10.0, avg * rng.uniform(0.3, 3)), hour=_usual_hour(rng, c),
                   new_device=True, is_new_beneficiary=rng.random() < 0.2)
    elif scenario == "legit_odd_hour":
        ctx.update(_legit_payee(rng))
        ctx.update(amount=max(10.0, rng.gauss(avg, std)), hour=rng.randint(0, 5),
                   is_new_beneficiary=rng.random() < 0.2)
    elif scenario == "digital_arrest":
        ctx.update(_mule_payee(rng))
        ctx.update(amount=min(5e6, avg * rng.uniform(15, 200)),
                   hour=_usual_hour(rng, c) if rng.random() < 0.9 else rng.randint(0, 6),
                   is_new_beneficiary=True, on_call=rng.random() < 0.85,
                   new_device=rng.random() < 0.05, sender_txns_1h=rng.randint(1, 5))
    elif scenario == "account_takeover":
        ctx.update(_mule_payee(rng))
        ctx.update(amount=avg * rng.uniform(3, 50),
                   hour=rng.randint(0, 5) if rng.random() < 0.6 else _usual_hour(rng, c),
                   is_new_beneficiary=True, new_device=rng.random() < 0.9,
                   on_call=rng.random() < 0.1, sender_txns_1h=rng.randint(1, 8),
                   sender_new_benef_24h=rng.randint(1, 4))
    elif scenario == "mule_payment":
        ctx.update(_mule_payee(rng))
        ctx["benef_unique_senders_24h"] = rng.randint(3, 80)
        ctx.update(amount=avg * rng.uniform(0.5, 6), hour=_usual_hour(rng, c),
                   is_new_beneficiary=rng.random() < 0.85, on_call=rng.random() < 0.2)
    elif scenario == "portal_heist":
        payee = _mule_payee(rng) if rng.random() < 0.7 else {
            "benef_age_days": rng.randint(1, 30), "benef_unique_senders_24h": rng.randint(0, 5),
            "benef_passthrough": rng.uniform(0.3, 0.99), "benef_flagged": False}
        ctx.update(payee)
        ctx.update(amount=avg * rng.uniform(0.2, 3), hour=rng.randint(0, 23),
                   is_new_beneficiary=True, new_device=rng.random() < 0.7,
                   sender_txns_1h=rng.randint(5, 60), sender_new_benef_24h=rng.randint(5, 300))
    else:
        raise ValueError(f"unknown scenario {scenario}")
    return ctx


def generate(n: int = 60000, seed: int = 42, label_noise: float = 0.005):
    rng = random.Random(seed)
    names = list(SCENARIOS)
    weights = [SCENARIOS[s][0] for s in names]
    X, y, scen = [], [], []
    for _ in range(n):
        s = rng.choices(names, weights)[0]
        feats = build_features(sample_context(s, rng))
        label = SCENARIOS[s][1]
        if rng.random() < label_noise:
            label = 1 - label
        X.append([feats[f] for f in FEATURES])
        y.append(label)
        scen.append(s)
    return np.array(X, dtype=float), np.array(y), scen
