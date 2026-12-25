import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import HTTPException

import app as A
from mule_network import MULE_THRESHOLD, VIEWER_BANK, Network

T0 = 1_800_000_000.0  # fixed clock for hand-built graphs


@pytest.fixture(scope="module")
def net():
    return Network(seed=5)


def tiny():
    """victim -> m1 -> (m2, m3); m2 -> ATM; m3 holds."""
    n = Network(generate=False)
    n._exit_nodes()
    v = n.add_account("SBI", "personal", "Victim")
    m1, m2, m3 = (n.add_account(b, "mule", age_days=10, truth_mule=True) for b in ("HDFC", "Axis", "PNB"))
    atm = n.exits["ATM"][0]
    seed = n.add_edge(T0, v.id, m1.id, 100_000, "IMPS")
    n.add_edge(T0 - 50, m1.id, m2.id, 5_000)            # before the stolen money arrived: not tainted
    n.add_edge(T0 + 60, m1.id, m2.id, 60_000)
    n.add_edge(T0 + 120, m1.id, m3.id, 30_000)
    n.add_edge(T0 + 300, m2.id, atm.id, 58_000, "ATM")
    n.add_edge(T0 + 10_000, m3.id, atm.id, 29_000, "ATM")  # in the future at trace time
    n.cases["X"] = {"id": "X", "campaign": None, "kind": "test", "victim": v.id, "victim_bank": "SBI", "ts": T0,
                    "report_ts": T0, "amount": 100_000, "seed_edges": [seed.id], "live": False}
    return n, v, m1, m2, m3


def test_trace_follows_money_in_time_order_and_conserves_it():
    n, v, m1, m2, m3 = tiny()
    tr = n.trace_case("X", now=T0 + 1000)
    by = {x["id"]: x for x in tr["nodes"]}
    assert by[m1.id]["tainted_out"] == 90_000 and by[m1.id]["held"] == 10_000   # 5k edge before arrival ignored
    assert by[m2.id]["held"] == 2_000 and by[m3.id]["held"] == 30_000           # m3's cash-out hasn't happened yet
    s = tr["summary"]
    assert s["exited"] == 58_000 and s["held"] == 42_000
    assert s["held"] + s["exited"] + s["frozen"] == pytest.approx(s["stolen"])
    assert {h["bank"] for h in s["held_by_bank"]} == {"HDFC", "Axis", "PNB"}


def test_freeze_stops_onward_movement():
    n, v, m1, m2, m3 = tiny()
    n.freeze([m1.id], at=T0 + 90)   # after the 60k left, before the 30k
    s = n.trace_case("X", now=T0 + 20_000)["summary"]
    assert s["frozen"] == 40_000     # 100k - 60k already gone
    assert s["exited"] == 58_000


def test_later_cashout_counts_once_it_happens():
    n, *_ = tiny()
    assert n.trace_case("X", now=T0 + 20_000)["summary"]["exited"] == 58_000 + 29_000


def test_other_banks_accounts_are_pseudonymised():
    n, v, m1, *_ = tiny()
    d = n.display(m1.id)
    assert m1.name not in d["label"] and d["label"].startswith("HDFC ••")
    own = n.add_account(VIEWER_BANK, "personal", "Asha Rao")
    assert n.display(own.id)["label"] == "Asha Rao"


def test_consortium_view_beats_single_bank(net):
    ev = net.eval_metrics
    assert ev["consortium"]["recall"] >= 0.8 and ev["consortium"]["precision"] >= 0.9
    assert ev["consortium"]["recall"] > ev["single_bank"]["recall"] + 0.3


def test_legit_accounts_rarely_flagged(net):
    sc = net.scores(net.now0)
    legit = [v["score"] for k, v in sc.items() if net.accounts[k].kind in ("personal", "merchant")]
    assert sum(s >= MULE_THRESHOLD for s in legit) / len(legit) < 0.02
    merchants = [v["score"] for k, v in sc.items() if net.accounts[k].kind == "merchant"]
    assert max(merchants) < MULE_THRESHOLD  # many senders alone is not mule behaviour


def test_rings_are_mostly_mules(net):
    rings = net.rings(net.now0)
    assert rings and all(r["size"] >= 3 for r in rings)
    members = [m["id"] for r in rings for m in r["members"]]
    assert sum(net.accounts[m].truth_mule for m in members) / len(members) > 0.9
    assert any(len(r["banks"]) >= 3 for r in rings)  # rings span banks


def test_heist_spreads_across_many_banks(net):
    case = next(c for c in net.cases.values() if c["kind"] == "portal_heist")
    s = net.trace_case(case["id"], now=net.now0)["summary"]
    assert s["banks_involved"] >= 8 and s["accounts_involved"] >= 40


def test_live_scam_money_moves_over_time():
    n = Network(seed=9)
    now = time.time()
    case = n.simulate_live_scam(now=now)
    early = n.trace_case(case["id"], now=now)["summary"]
    late = n.trace_case(case["id"], now=now + 600)["summary"]
    assert early["held"] > 0 and late["exited"] > early["exited"]


# ---------- API / integration ----------
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "db", A.CaseDB(tmp_path / "t.db"))
    monkeypatch.setattr(A, "store", A.Store())
    monkeypatch.setattr(A, "network", Network(seed=3))
    monkeypatch.setattr(A, "COOLING_OFF_SECONDS", 0)


def test_released_scam_payment_becomes_traceable_and_freeze_flags_payee(env):
    c = A.store.customers["C003"]
    mule = A.demo_fresh_mule()["id"]
    r = A.process(A.TxnRequest(customer_id=c.id, beneficiary_id=mule, amount=round(c.avg_amount * 1.5), hour=19))
    assert r["decision"] == "HOLD"
    with pytest.raises(HTTPException):  # on hold: no money has moved, brand-new payee isn't in the graph yet
        A.network_for_txn(r["id"])
    A.customer_response(r["id"], A.CustomerResponse(action="proceed", answers={q: False for q in A.QUESTIONS}))
    case_id = A.network_for_txn(r["id"])["case_id"]
    assert case_id == f"T{r['id']}"
    tr = A.network_trace(case_id)
    l1 = next(n for n in tr["nodes"] if n["depth"] == 1)
    assert l1["held"] > 0  # money hasn't left the mule yet: freezable
    out = A.network_freeze(A.FreezeRequest(account_ids=[l1["id"]]))
    assert out["flagged_payees"] == [mule] and A.store.beneficiaries[mule].flagged
    assert A.network_trace(case_id)["summary"]["frozen"] > 0


def test_blocked_payment_has_nothing_to_trace(env):
    c = A.store.customers["C004"]
    mule = next(b for b in A.store.beneficiaries.values() if b.kind == "mule")
    r = A.process(A.TxnRequest(customer_id=c.id, beneficiary_id=mule.id, amount=round(c.avg_amount * 60), hour=13, on_call=True))
    assert r["decision"] == "BLOCK"
    with pytest.raises(HTTPException) as e:
        A.network_for_txn(r["id"])
    assert e.value.status_code == 404 and "nothing to trace" in e.value.detail


def test_normal_payment_enters_graph_without_case(env):
    c = A.store.customers["C006"]
    r = A.process(A.TxnRequest(customer_id=c.id, beneficiary_id=sorted(c.known_beneficiaries)[0], amount=500, hour=12))
    assert r["status"] == "COMPLETED"
    assert f"T{r['id']}" not in A.network.cases and c.id in A.network.store_map


def test_network_endpoints(env):
    assert A.network_summary()["evaluation"]["consortium"]["recall"] > 0
    cases = A.network_cases()
    assert cases and A.network_trace(cases[0]["id"])["summary"]["stolen"] > 0
    top = A.network_top(5)
    assert len(top) == 5 and top[0]["score"] >= top[-1]["score"]
    assert A.network_account(top[0]["id"])["reasons"]
    assert A.network_rings()
    live = A.network_simulate_live()
    assert live["live"] is True
