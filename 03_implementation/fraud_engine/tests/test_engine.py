import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from engine import FraudEngine, decide
from features import build_features, is_odd_hour
from simulator import Simulator
from store import Store


@pytest.fixture(scope="module")
def engine():
    return FraudEngine.load_or_train()


def base_ctx(**kw):
    ctx = dict(amount=3000, hour=14, cust_avg=3000, cust_std=1200, usual_start=8, usual_end=22,
               customer_account_age_days=1500, is_new_beneficiary=False, new_device=False, on_call=False,
               benef_age_days=2000, benef_unique_senders_24h=1, benef_passthrough=0.2, benef_flagged=False,
               sender_txns_1h=0, sender_new_benef_24h=0)
    ctx.update(kw)
    return ctx


def test_odd_hour_wraps_midnight():
    assert is_odd_hour(3, 8, 22)
    assert not is_odd_hour(10, 8, 22)
    assert not is_odd_hour(23, 21, 2) and not is_odd_hour(1, 21, 2) and is_odd_hour(12, 21, 2)


def test_missing_context_key_raises():
    ctx = base_ctx()
    del ctx["amount"]
    with pytest.raises(KeyError):
        build_features(ctx)


def test_decision_thresholds():
    assert decide(0)[0] == "ALLOW" and decide(29)[0] == "ALLOW"
    assert decide(30)[0] == "STEP_UP" and decide(60)[0] == "HOLD" and decide(80)[0] == "BLOCK"


def test_normal_payment_allowed(engine):
    r = engine.score(base_ctx())
    assert r["decision"] == "ALLOW", r


def test_merchant_with_many_payers_not_flagged(engine):
    r = engine.score(base_ctx(benef_unique_senders_24h=300, benef_age_days=3000, benef_passthrough=0.3,
                              is_new_beneficiary=True))
    assert r["decision"] in ("ALLOW", "STEP_UP"), r


def test_the_example_from_the_brief_is_held_or_blocked(engine):
    # ₹2.5 lakh from a ₹3k/day customer to a 5-day-old account that received from 50 people today
    r = engine.score(base_ctx(amount=250000, is_new_beneficiary=True, benef_age_days=5,
                              benef_unique_senders_24h=50, benef_passthrough=0.95, hour=2))
    assert r["decision"] in ("HOLD", "BLOCK") and r["score"] >= 80, r
    assert any("mule" in x["text"] for x in r["reasons"])


def test_digital_arrest_pattern_blocked(engine):
    r = engine.score(base_ctx(amount=300000, is_new_beneficiary=True, on_call=True, benef_age_days=20,
                              benef_unique_senders_24h=3, benef_passthrough=0.9))
    assert r["decision"] == "BLOCK", r
    assert any("call" in x["text"] for x in r["reasons"])


def test_registry_flag_forces_block(engine):
    r = engine.score(base_ctx(benef_flagged=True))
    assert r["score"] >= 85 and r["decision"] == "BLOCK"


@pytest.mark.parametrize("scenario,allowed", [
    ("normal", {"ALLOW"}),
    ("big_legit", {"STEP_UP"}),
    ("digital_arrest", {"HOLD", "BLOCK"}),
    ("account_takeover", {"HOLD", "BLOCK"}),
])
def test_simulated_scenarios(engine, scenario, allowed):
    store = Store(seed=1)
    sim = Simulator(store, seed=2)
    for _ in range(15):
        for req in sim.generate(scenario):
            ctx = store.context_for(req["customer_id"], req["beneficiary_id"], req["amount"], req["hour"],
                                    req["device_id"], req["on_call"])
            r = engine.score(ctx)
            assert r["decision"] in allowed, (scenario, r["score"], r["reasons"])


def test_portal_heist_escalates_to_block(engine):
    store = Store(seed=3)
    sim = Simulator(store, seed=4)
    decisions = []
    for req in sim.generate("portal_heist"):
        ctx = store.context_for(req["customer_id"], req["beneficiary_id"], req["amount"], req["hour"],
                                req["device_id"], req["on_call"])
        r = engine.score(ctx)
        store.record(req["customer_id"], req["beneficiary_id"], req["amount"], r["decision"] in ("ALLOW", "STEP_UP"))
        decisions.append(r["decision"])
    assert decisions[-1] == "BLOCK"
    assert decisions.count("ALLOW") == 0, decisions


def test_mule_inflow_score_rises_with_victims(engine):
    store = Store(seed=5)
    sim = Simulator(store, seed=6)
    scores = []
    for _ in range(20):
        req = sim.generate("mule_inflow")[0]
        ctx = store.context_for(req["customer_id"], req["beneficiary_id"], req["amount"], req["hour"],
                                req["device_id"], req["on_call"])
        r = engine.score(ctx)
        store.record(req["customer_id"], req["beneficiary_id"], req["amount"], r["decision"] in ("ALLOW", "STEP_UP"))
        scores.append(r["score"])
    assert scores[-1] >= 80, scores


def test_api_end_to_end(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app as app_module

    monkeypatch.setattr(app_module, "db", app_module.CaseDB(tmp_path / "t.db"))
    try:
        client = TestClient(app_module.app)
    except TypeError as e:  # old starlette + new httpx; fix with: pip install -U fastapi starlette
        pytest.skip(f"TestClient incompatible with installed httpx: {e}")
    res = client.post("/api/simulate/digital_arrest").json()
    assert res[0]["decision"] in ("HOLD", "BLOCK")
    tid = res[0]["id"]
    assert client.post(f"/api/transactions/{tid}/resolve", json={"status": "CONFIRMED_FRAUD", "note": "x"}).json()["ok"]
    assert client.get(f"/api/transactions/{tid}").json()["status"] == "CONFIRMED_FRAUD"
    assert client.get("/api/stats").json()["total"] == 1
    assert client.post("/api/score", json={"customer_id": "NOPE", "beneficiary_id": "B0001", "amount": 10}).status_code == 404
