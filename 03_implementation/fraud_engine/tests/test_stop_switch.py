import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import HTTPException

import app as A
from trusted_person import TPError

CID = "C007"


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = A.CaseDB(tmp_path / "t.db")
    db.tp.activation_seconds = 0
    monkeypatch.setattr(A, "db", db)
    monkeypatch.setattr(A, "store", A.Store())
    monkeypatch.setattr(A, "COOLING_OFF_SECONDS", 0)
    return db


def pay(mult=1.0, benef=None, **kw):
    c = A.store.customers[CID]
    benef = benef or sorted(c.known_beneficiaries)[0]
    return A.process(A.TxnRequest(customer_id=CID, beneficiary_id=benef, amount=round(c.avg_amount * mult), hour=12, **kw))


def add_tp():
    tp = A.register_trusted_person(CID, A.TrustedPersonRequest(name="Ravi Iyer", relation="Son", phone="9123456780",
                                                               threshold_amount=1e7))
    A.trusted_invite(tp["id"], A.InviteResponse(accept=True))
    return A.get_trusted_person(CID)


def test_stop_rejects_new_payments_without_scoring(env):
    assert pay()["decision"] == "ALLOW"
    before = len(A.store.customers[CID].txns)
    st = A.stop_activate(CID, A.StopRequest(channel="sms"))
    assert st["stopped"] and st["channel"] == "sms"
    r = pay()
    assert r["decision"] == "STOPPED" and r["status"] == "REJECTED_STOP_SWITCH"
    assert len(A.store.customers[CID].txns) == before  # no velocity side effects
    assert A.stats()["accounts_stopped"] == 1


def test_mandates_are_the_exception(env):
    A.stop_activate(CID, A.StopRequest())
    assert pay(is_mandate=True)["decision"] == "ALLOW"


def test_stop_cancels_waiting_payments_and_tp_requests(env):
    tp = add_tp()
    held = A.process(A.TxnRequest(customer_id=CID, beneficiary_id=A.demo_fresh_mule()["id"],
                                  amount=round(A.store.customers[CID].avg_amount * 1.5), hour=19))
    assert held["decision"] == "HOLD" and held["trusted_approval"]["status"] == "PENDING"
    st = A.stop_activate(CID, A.StopRequest(channel="app"))
    assert st["cancelled_payments"] == [held["id"]]
    assert A.transaction(held["id"])["status"] == "CANCELLED_BY_STOP_SWITCH"
    assert A.transaction(held["id"])["trusted_approval"]["status"] == "CANCELLED"
    assert any(i["kind"] == "NOTICE" for i in A.trusted_inbox(tp["id"])["items"])


def test_activation_has_no_friction(env):
    # works for anyone, any time: the worst an attacker can do with it is protect the account
    A.stop_activate(CID, A.StopRequest(channel="ivr"))
    assert A.stop_status(CID)["stopped"]
    with pytest.raises(HTTPException):  # internal channels can't be spoofed through the public endpoint
        A.stop_activate(CID, A.StopRequest(channel="bank_auto"))


@pytest.mark.parametrize("ctx", [dict(on_call=True), dict(device_id="dev-attacker")])
def test_reenable_refused_on_call_or_new_device(env, ctx):
    A.stop_activate(CID, A.StopRequest())
    with pytest.raises(HTTPException) as e:
        A.stop_reenable(CID, A.DeviceContext(**ctx))
    assert e.value.status_code == 403


def test_reenable_is_delayed_then_payments_work(env):
    A.stop_activate(CID, A.StopRequest())
    env.stop.reenable_delay_seconds = 60
    st = A.stop_reenable(CID, A.DeviceContext())
    assert st["state"] == "REENABLE_PENDING" and st["stopped"]
    assert pay()["decision"] == "STOPPED"  # still stopped during the delay
    A.stop_activate(CID, A.StopRequest())  # changed my mind -> back to ON
    assert A.stop_status(CID)["state"] == "ON"
    env.stop.reenable_delay_seconds = 0
    A.stop_reenable(CID, A.DeviceContext())
    assert A.stop_status(CID)["state"] == "OFF"
    assert pay()["decision"] == "ALLOW"
    events = [e["event"] for e in A.stop_status(CID)["events"]]
    assert events[:2] == ["REENABLED", "REENABLE_REQUESTED"]


def test_reenable_without_stop_is_rejected(env):
    with pytest.raises(HTTPException) as e:
        A.stop_reenable(CID, A.DeviceContext())
    assert e.value.status_code == 409


def test_trusted_person_can_veto_reenable(env):
    tp = add_tp()
    A.stop_activate(CID, A.StopRequest())
    env.stop.reenable_delay_seconds = 60
    A.stop_reenable(CID, A.DeviceContext())
    veto = next(i for i in A.trusted_inbox(tp["id"])["items"] if i["kind"] == "STOP_VETO")
    with pytest.raises(TPError) as e:
        A.tp_keep_stopped(veto["id"], A.VetoRequest(token="forged"))
    assert e.value.code == 403
    st = A.tp_keep_stopped(veto["id"], A.VetoRequest(token=veto["token"]))
    assert st["state"] == "ON"
    with pytest.raises(TPError):  # single use
        A.tp_keep_stopped(veto["id"], A.VetoRequest(token=veto["token"]))


def test_trusted_person_can_stop_customer(env):
    tp = add_tp()
    st = A.tp_stop_customer(tp["id"])
    assert st["stopped"] and st["channel"] == "trusted_person" and "Ravi" in st["actor"]


def test_inactive_trusted_person_cannot_stop(env):
    tp = A.register_trusted_person(CID, A.TrustedPersonRequest(name="Ravi Iyer", relation="Son", phone="9123456780",
                                                               threshold_amount=1e7))
    with pytest.raises(HTTPException) as e:  # invitation not accepted yet
        A.tp_stop_customer(tp["id"])
    assert e.value.status_code == 403


def test_account_takeover_block_auto_stops(env):
    mule = next(b for b in A.store.beneficiaries.values() if b.kind == "mule")
    r = pay(15, benef=mule.id, device_id="dev-attacker")
    assert r["decision"] == "BLOCK" and r["warning"]["pattern"] == "account_takeover"
    assert r["stop_switch"]["stopped"] and r["stop_switch"]["channel"] == "bank_auto"
    assert pay()["decision"] == "STOPPED"  # attacker's next try is rejected outright


def test_digital_arrest_block_does_not_auto_stop(env):
    mule = next(b for b in A.store.beneficiaries.values() if b.kind == "mule")
    r = pay(60, benef=mule.id, on_call=True)
    assert r["decision"] == "BLOCK" and "stop_switch" not in r


def test_state_survives_restart(env, tmp_path):
    A.stop_activate(CID, A.StopRequest())
    again = A.CaseDB(tmp_path / "t.db")
    assert again.stop.status(CID)["stopped"]


def test_simulator_skips_stopped_customers(env):
    sim = A.Simulator(A.store, is_stopped=lambda cid: A.db.stop.status(cid)["stopped"])
    for c in A.store.customers.values():
        if c.kind == "retail" and c.id != CID:
            A.stop_activate(c.id, A.StopRequest())
    assert all(sim.generate("normal")[0]["customer_id"] == CID for _ in range(10))
