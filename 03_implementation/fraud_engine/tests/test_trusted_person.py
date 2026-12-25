import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import HTTPException

import app as A
from scam_warnings import QUESTIONS
from trusted_person import TPError

NO = {q: False for q in QUESTIONS}


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = A.CaseDB(tmp_path / "t.db")
    db.tp.activation_seconds = 0
    monkeypatch.setattr(A, "db", db)
    monkeypatch.setattr(A, "store", A.Store())  # fresh customer activity per test
    monkeypatch.setattr(A, "COOLING_OFF_SECONDS", 0)
    return db


CID = "C005"


def tp_req(**kw):
    base = dict(name="Meera Sharma", relation="Daughter", phone="9876543210", threshold_amount=50000)
    base.update(kw)
    return A.TrustedPersonRequest(**base)


def add_active_tp(threshold=50000):
    tp = A.register_trusted_person(CID, tp_req(threshold_amount=threshold))
    A.trusted_invite(tp["id"], A.InviteResponse(accept=True))
    return A.get_trusted_person(CID)


def pay(benef_id, mult=1.5, hour=19, **kw):
    c = A.store.customers[CID]
    return A.process(A.TxnRequest(customer_id=CID, beneficiary_id=benef_id, amount=round(c.avg_amount * mult), hour=hour, **kw))


def hold_payment():
    r = pay(A.demo_fresh_mule()["id"])
    assert r["decision"] == "HOLD", r["score"]
    return r


def pending_token(tp_id, txn_id):
    item = next(i for i in A.trusted_inbox(tp_id)["items"] if i["txn_id"] == txn_id and i["kind"] == "APPROVAL")
    return item["id"], item["token"]


# ---------- registration guards ----------
@pytest.mark.parametrize("ctx,code", [
    (dict(on_call=True), 403),                     # scammer on the line coaching the victim
    (dict(device_id="dev-attacker"), 403),         # taken-over account on a new phone
])
def test_registration_refused_in_risky_context(env, ctx, code):
    with pytest.raises(HTTPException) as e:
        A.register_trusted_person(CID, tp_req(**ctx))
    assert e.value.status_code == code


def test_bad_phone_and_relation_rejected(env):
    with pytest.raises(ValueError):
        tp_req(phone="12345")
    with pytest.raises(HTTPException) as e:
        A.register_trusted_person(CID, tp_req(relation="Officer"))
    assert e.value.status_code == 422


def test_invite_must_be_accepted_then_activation_delay(env):
    env.tp.activation_seconds = 60
    tp = A.register_trusted_person(CID, tp_req())
    assert tp["status"] == "INVITED" and not tp["protecting"]
    with pytest.raises(TPError):
        A.register_trusted_person(CID, tp_req(name="Someone Else"))  # only one at a time
    A.trusted_invite(tp["id"], A.InviteResponse(accept=True))
    assert A.get_trusted_person(CID)["status"] == "ACTIVATING"
    r = hold_payment()
    assert r["trusted_approval"] is None  # not protecting yet


# ---------- HOLD + trusted person ----------
def test_hold_needs_both_customer_checks_and_tp_approval(env):
    tp = add_active_tp()
    r = hold_payment()
    assert r["trusted_approval"]["status"] == "PENDING"
    assert "token" not in json.dumps(r)  # customer's app never sees the approval token

    res = A.customer_response(r["id"], A.CustomerResponse(action="proceed", answers=NO))
    assert res["status"] == "AWAITING_TRUSTED_PERSON"

    aid, token = pending_token(tp["id"], r["id"])
    out = A.decide_approval(aid, A.ApprovalDecision(token=token, approve=True))
    assert out["payment_status"] == "RELEASED_AFTER_WARNING"
    assert r_status(r["id"]) == "RELEASED_AFTER_WARNING"


def r_status(tid):
    return A.transaction(tid)["status"]


def test_tp_decline_blocks_and_tokens_are_checked(env):
    tp = add_active_tp()
    r = hold_payment()
    aid, token = pending_token(tp["id"], r["id"])
    with pytest.raises(TPError) as e:
        A.decide_approval(aid, A.ApprovalDecision(token="forged", approve=True))
    assert e.value.code == 403
    A.decide_approval(aid, A.ApprovalDecision(token=token, approve=False, note="He is on a call with 'CBI'"))
    assert r_status(r["id"]) == "BLOCKED_BY_TRUSTED_PERSON"
    with pytest.raises(TPError):  # token is single-use
        A.decide_approval(aid, A.ApprovalDecision(token=token, approve=True))
    with pytest.raises(HTTPException):  # customer can no longer push it through
        A.customer_response(r["id"], A.CustomerResponse(action="proceed", answers=NO))


def test_red_flag_answer_beats_tp_approval(env):
    tp = add_active_tp()
    r = hold_payment()
    aid, token = pending_token(tp["id"], r["id"])
    A.decide_approval(aid, A.ApprovalDecision(token=token, approve=True))
    assert r_status(r["id"]) == "ON_HOLD"  # still needs customer's own checks
    res = A.customer_response(r["id"], A.CustomerResponse(action="proceed", answers={**NO, "q_call": True}))
    assert res["status"] == "BLOCKED_SCAM_CONFIRMED"


def test_unanswered_request_expires_and_nothing_is_sent(env):
    env.tp.approval_ttl_seconds = 0
    add_active_tp()
    r = hold_payment()
    assert r_status(r["id"]) == "EXPIRED_NO_APPROVAL"


# ---------- limit, step-up and block ----------
def test_normal_payment_over_limit_needs_approval(env):
    tp = add_active_tp(threshold=1000)
    c = A.store.customers[CID]
    saved = sorted(c.known_beneficiaries)[0]
    r = A.process(A.TxnRequest(customer_id=CID, beneficiary_id=saved, amount=max(1000, round(c.avg_amount)), hour=12))
    assert r["decision"] == "ALLOW" and r["status"] == "AWAITING_TRUSTED_PERSON"
    aid, token = pending_token(tp["id"], r["id"])
    A.decide_approval(aid, A.ApprovalDecision(token=token, approve=True))
    assert r_status(r["id"]) == "COMPLETED"


def test_payment_under_limit_unaffected(env):
    add_active_tp(threshold=10_000_000)
    c = A.store.customers[CID]
    r = A.process(A.TxnRequest(customer_id=CID, beneficiary_id=sorted(c.known_beneficiaries)[0], amount=round(c.avg_amount), hour=12))
    assert r["status"] == "COMPLETED" and r["trusted_approval"] is None


def test_step_up_then_tp(env):
    tp = add_active_tp(threshold=1000)
    new_payee = A.store.add_beneficiary("personal", account_age_days=3000).id
    r = pay(new_payee, mult=10, hour=17)
    assert r["decision"] == "STEP_UP" and r["trusted_approval"] is None
    assert A.step_up(r["id"], A.StepUpRequest(passed=True))["status"] == "AWAITING_TRUSTED_PERSON"
    aid, token = pending_token(tp["id"], r["id"])
    A.decide_approval(aid, A.ApprovalDecision(token=token, approve=True))
    assert r_status(r["id"]) == "COMPLETED"


def test_block_sends_alert_to_tp(env):
    tp = add_active_tp()
    mule = next(b for b in A.store.beneficiaries.values() if b.kind == "mule")
    r = pay(mule.id, mult=60, hour=13, on_call=True)
    assert r["decision"] == "BLOCK" and r["trusted_approval"]["kind"] == "ALERT"
    alert = next(i for i in A.trusted_inbox(tp["id"])["items"] if i["kind"] == "ALERT")
    assert alert["summary"]["pattern"] == "digital_arrest" and "token" not in alert


# ---------- removal ----------
def test_removal_is_delayed_and_notifies_tp(env):
    env.tp.removal_delay_seconds = 60
    tp = add_active_tp()
    out = A.remove_trusted_person(CID, A.DeviceContext())
    assert out["status"] == "REMOVAL_PENDING" and out["protecting"]
    assert any(i["kind"] == "NOTICE" for i in A.trusted_inbox(tp["id"])["items"])
    assert hold_payment()["trusted_approval"]["status"] == "PENDING"  # still protected meanwhile


def test_removal_refused_on_call_and_while_payment_waiting(env):
    add_active_tp()
    with pytest.raises(HTTPException) as e:
        A.remove_trusted_person(CID, A.DeviceContext(on_call=True))
    assert e.value.status_code == 403
    hold_payment()
    with pytest.raises(HTTPException) as e:
        A.remove_trusted_person(CID, A.DeviceContext())
    assert e.value.status_code == 409
