import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import HTTPException

import app as A
from scam_warnings import QUESTIONS, build_warning, detect_pattern

BASE_F = dict(amount_ratio=1.0, amount_zscore=0, log_amount=3, is_new_beneficiary=0, new_device=0, on_active_call=0,
              odd_hour=0, benef_account_age_days=2000, benef_unique_senders_24h=1, benef_passthrough_ratio=0.2,
              benef_flagged=0, sender_txns_1h=0, sender_new_benef_24h=0, customer_account_age_days=1000)


def f(**kw):
    return {**BASE_F, **kw}


@pytest.mark.parametrize("feats,pattern", [
    (f(on_active_call=1, amount_ratio=50, is_new_beneficiary=1, new_device=1), "digital_arrest"),  # call wins
    (f(new_device=1, odd_hour=1), "account_takeover"),
    (f(sender_new_benef_24h=12, benef_passthrough_ratio=0.9), "fan_out"),
    (f(benef_flagged=1), "mule_payee"),
    (f(benef_account_age_days=10, benef_unique_senders_24h=8), "mule_payee"),
    (f(is_new_beneficiary=1, amount_ratio=10), "large_new_payee"),
    (f(), "generic"),
])
def test_pattern_detection(feats, pattern):
    assert detect_pattern(feats) == pattern


def test_allow_has_no_warning_and_only_hold_has_questions():
    assert build_warning(f(), "ALLOW") is None
    assert "questions" not in build_warning(f(), "BLOCK")
    w = build_warning(f(on_active_call=1, amount_ratio=40), "HOLD")
    assert [q["id"] for q in w["questions"]] == list(QUESTIONS)
    for lang in ("en", "hi"):
        assert w[lang]["title"] and w[lang]["body"] and w[lang]["tips"] and w["helpline"][lang]


def test_mule_warning_mentions_real_numbers():
    w = build_warning(f(benef_account_age_days=9, benef_unique_senders_24h=23, benef_passthrough_ratio=0.95), "HOLD")
    assert "9 days" in w["en"]["body"] and "23" in w["en"]["body"] and "9 दिन" in w["hi"]["body"]


# ---------- hold lifecycle (calls the route functions directly) ----------
@pytest.fixture
def held(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "db", A.CaseDB(tmp_path / "t.db"))
    cust = next(iter(A.store.customers.values()))
    benef = next(b for b in A.store.beneficiaries.values() if b.id not in cust.known_beneficiaries and not b.flagged)

    def make(hold_seconds=0):
        return A.db.insert({"ts": time.time(), "customer_id": cust.id, "customer_name": cust.name,
                            "beneficiary_id": benef.id, "beneficiary_name": benef.name, "beneficiary_bank": benef.bank,
                            "amount": 50000, "device_id": "d", "scenario": "t", "score": 70, "ml_probability": 0.7,
                            "rule_score": 60, "decision": "HOLD", "recommended_action": "", "reasons": [],
                            "features": BASE_F, "status": "ON_HOLD", "analyst_note": "",
                            "warning": build_warning(BASE_F, "HOLD"), "hold_until": time.time() + hold_seconds})
    yield make, cust, benef
    benef.flagged = False
    cust.known_beneficiaries.discard(benef.id)


NO = {q: False for q in QUESTIONS}


def test_any_yes_blocks_even_if_customer_presses_proceed(held):
    make, _, benef = held
    tid = make()
    r = A.customer_response(tid, A.CustomerResponse(action="proceed", answers={**NO, "q_authority": True}))
    assert r["status"] == "BLOCKED_SCAM_CONFIRMED" and r["red_flags"] == ["q_authority"]
    assert benef.flagged
    assert A.db.get(tid)["customer_answers"]["q_authority"] is True


def test_proceed_refused_during_cooling_off(held):
    make, _, _ = held
    tid = make(hold_seconds=60)
    with pytest.raises(HTTPException) as e:
        A.customer_response(tid, A.CustomerResponse(action="proceed", answers=NO))
    assert e.value.status_code == 409 and "cooling-off" in e.value.detail


def test_proceed_requires_all_answers(held):
    make, _, _ = held
    tid = make()
    with pytest.raises(HTTPException) as e:
        A.customer_response(tid, A.CustomerResponse(action="proceed", answers={"q_call": False}))
    assert e.value.status_code == 422


def test_release_after_cooling_off_saves_payee(held):
    make, cust, benef = held
    tid = make()
    assert A.customer_response(tid, A.CustomerResponse(action="proceed", answers=NO))["status"] == "RELEASED_AFTER_WARNING"
    assert benef.id in cust.known_beneficiaries
    with pytest.raises(HTTPException) as e:  # can't respond twice
        A.customer_response(tid, A.CustomerResponse(action="cancel", answers={}))
    assert e.value.status_code == 409


def test_cancel(held):
    make, _, _ = held
    tid = make(hold_seconds=60)
    assert A.customer_response(tid, A.CustomerResponse(action="cancel", answers={}))["status"] == "CANCELLED_BY_CUSTOMER"


def test_process_sets_lifecycle_and_step_up(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "db", A.CaseDB(tmp_path / "t.db"))
    res = A.simulate("big_legit")[0]
    assert res["decision"] == "STEP_UP" and res["status"] == "AWAITING_STEP_UP" and res["warning"]["pattern"] == "large_new_payee"
    assert A.step_up(res["id"], A.StepUpRequest(passed=True))["status"] == "COMPLETED"
    res = A.simulate("digital_arrest")[0]
    assert res["status"] == "OPEN" and res["warning"]["pattern"] == "digital_arrest"
    assert A.simulate("normal")[0]["warning"] is None
