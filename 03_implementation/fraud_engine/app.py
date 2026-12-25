"""KavachPay — real-time transaction fraud risk API, analyst dashboard and customer app.

Run:  python -m uvicorn app:app --port 8000
  Analyst dashboard:  http://127.0.0.1:8000/
  Customer app:       http://127.0.0.1:8000/app

Payment lifecycle (status column):
  ALLOW   -> COMPLETED
  STEP_UP -> AWAITING_STEP_UP -> COMPLETED | CANCELLED_BY_CUSTOMER
  HOLD    -> ON_HOLD -> CANCELLED_BY_CUSTOMER | BLOCKED_SCAM_CONFIRMED | RELEASED_AFTER_WARNING
  BLOCK   -> OPEN (fraud case)
  analyst -> CONFIRMED_FRAUD | FALSE_POSITIVE
With an active Trusted Person (TP):
  HOLD                         -> TP asked at once; release needs customer checks AND TP approval
  ALLOW/STEP_UP >= TP limit    -> AWAITING_TRUSTED_PERSON -> COMPLETED
  TP declines                  -> BLOCKED_BY_TRUSTED_PERSON
  TP doesn't answer in time    -> EXPIRED_NO_APPROVAL (nothing sent)
  BLOCK                        -> TP gets an urgent alert
"""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from engine import FraudEngine
from scam_warnings import QUESTIONS, build_warning
from simulator import SCENARIO_INFO, Simulator
from store import Store
from mule_network import MULE_THRESHOLD, Network
from stop_switch import CHANNELS, StopSwitchService
from trusted_person import RELATIONS, TPError, TrustedPersonService

BASE = Path(__file__).parent
DB_PATH = Path(os.environ.get("KAVACH_DB_PATH", BASE / "data" / "fraud_cases.db"))
# Real deployment: hours/days. Short defaults so the demo is watchable.
COOLING_OFF_SECONDS = int(os.environ.get("KAVACH_COOLING_OFF_SECONDS", "30"))
TP_ACTIVATION_SECONDS = int(os.environ.get("KAVACH_TP_ACTIVATION_SECONDS", "20"))
TP_REMOVAL_DELAY_SECONDS = int(os.environ.get("KAVACH_TP_REMOVAL_DELAY_SECONDS", "60"))
TP_APPROVAL_TTL_SECONDS = int(os.environ.get("KAVACH_TP_APPROVAL_TTL_SECONDS", "300"))
STOP_REENABLE_DELAY_SECONDS = int(os.environ.get("KAVACH_STOP_REENABLE_DELAY_SECONDS", "60"))
AUTO_STOP_ON_TAKEOVER = os.environ.get("KAVACH_AUTO_STOP_ON_TAKEOVER", "1") == "1"
WAITING_STATUSES = ("AWAITING_STEP_UP", "ON_HOLD", "AWAITING_TRUSTED_PERSON")

INITIAL_STATUS = {"ALLOW": "COMPLETED", "STEP_UP": "AWAITING_STEP_UP", "HOLD": "ON_HOLD", "BLOCK": "OPEN"}
JSON_COLS = ("reasons", "features", "warning", "customer_answers")


class CaseDB:
    COLUMNS = {
        "ts": "REAL", "customer_id": "TEXT", "customer_name": "TEXT", "beneficiary_id": "TEXT",
        "beneficiary_name": "TEXT", "beneficiary_bank": "TEXT", "amount": "REAL", "device_id": "TEXT",
        "scenario": "TEXT", "score": "INTEGER", "ml_probability": "REAL", "rule_score": "INTEGER",
        "decision": "TEXT", "recommended_action": "TEXT", "reasons": "TEXT", "features": "TEXT",
        "status": "TEXT", "analyst_note": "TEXT", "warning": "TEXT", "hold_until": "REAL",
        "customer_action": "TEXT", "customer_answers": "TEXT",
    }

    def __init__(self, path: Path):
        path.parent.mkdir(exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.conn.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT)")
        existing = {r[1] for r in self.conn.execute("PRAGMA table_info(transactions)")}
        for col, typ in self.COLUMNS.items():  # simple migration for older databases
            if col not in existing:
                self.conn.execute(f"ALTER TABLE transactions ADD COLUMN {col} {typ}")
        self.conn.commit()
        self.tp = TrustedPersonService(self.conn, self.lock, TP_ACTIVATION_SECONDS,
                                       TP_REMOVAL_DELAY_SECONDS, TP_APPROVAL_TTL_SECONDS)
        self.stop = StopSwitchService(self.conn, self.lock, STOP_REENABLE_DELAY_SECONDS)

    def cancel_waiting_for(self, customer_id: str, status: str, note: str) -> list[int]:
        """Cancel every payment of this customer that is still waiting for a check."""
        with self.lock:
            ids = [r[0] for r in self.conn.execute(
                f"SELECT id FROM transactions WHERE customer_id=? AND status IN ({','.join('?' * len(WAITING_STATUSES))})",
                [customer_id, *WAITING_STATUSES])]
        for tid in ids:
            self.update(tid, status=status, analyst_note=note)
        return ids

    def waiting_for_customer(self, customer_id: str) -> int:
        with self.lock:
            return self.conn.execute(
                f"SELECT COUNT(*) FROM transactions WHERE customer_id=? AND status IN ({','.join('?' * len(WAITING_STATUSES))})",
                [customer_id, *WAITING_STATUSES]).fetchone()[0]

    def insert(self, row: dict) -> int:
        row = {k: json.dumps(v) if k in JSON_COLS else v for k, v in row.items()}
        with self.lock:
            cur = self.conn.execute(f"INSERT INTO transactions ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                                    list(row.values()))
            self.conn.commit()
            return cur.lastrowid

    def update(self, tid: int, **fields):
        fields = {k: json.dumps(v) if k in JSON_COLS else v for k, v in fields.items()}
        assert set(fields) <= set(self.COLUMNS)
        with self.lock:
            self.conn.execute(f"UPDATE transactions SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                              list(fields.values()) + [tid])
            self.conn.commit()

    def _decode(self, r: sqlite3.Row) -> dict:
        d = dict(r)
        for k in JSON_COLS:
            d[k] = json.loads(d[k]) if d.get(k) else None
        d["time"] = datetime.fromtimestamp(d["ts"]).strftime("%H:%M:%S")
        if d.get("hold_until") and d["status"] == "ON_HOLD":
            d["hold_seconds_remaining"] = max(0, round(d["hold_until"] - time.time()))
        return d

    def list(self, limit: int, decision: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM transactions", []
        if decision:
            q, args = q + " WHERE decision = ?", [decision]
        with self.lock:
            rows = self.conn.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit]).fetchall()
        return [self._decode(r) for r in rows]

    def get(self, tid: int) -> dict | None:
        with self.lock:
            r = self.conn.execute("SELECT * FROM transactions WHERE id = ?", [tid]).fetchone()
        return self._decode(r) if r else None

    def stats(self) -> dict:
        with self.lock:
            rows = self.conn.execute("SELECT decision, COUNT(*) n, COALESCE(SUM(amount),0) amt FROM transactions GROUP BY decision").fetchall()
            open_cases = self.conn.execute("SELECT COUNT(*) FROM transactions WHERE status IN ('OPEN','ON_HOLD')").fetchone()[0]
            scams_stopped_by_warning = self.conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE status IN ('CANCELLED_BY_CUSTOMER','BLOCKED_SCAM_CONFIRMED') AND decision='HOLD'").fetchone()[0]
            stopped_by_tp = self.conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE status='BLOCKED_BY_TRUSTED_PERSON'").fetchone()[0]
        by = {r["decision"]: {"count": r["n"], "amount": r["amt"]} for r in rows}
        return {
            "total": sum(v["count"] for v in by.values()),
            "by_decision": by,
            "amount_stopped": sum(by.get(d, {}).get("amount", 0) for d in ("HOLD", "BLOCK")),
            "open_cases": open_cases,
            "stopped_by_warning": scams_stopped_by_warning,
            "stopped_by_trusted_person": stopped_by_tp,
            "accounts_stopped": self.stop.stopped_count(),
        }

    def reset(self):
        with self.lock:
            self.conn.execute("DELETE FROM transactions")
            self.conn.execute("DELETE FROM approvals")
            self.conn.commit()


app = FastAPI(title="KavachPay Fraud Risk Engine")
engine = FraudEngine.load_or_train()
store = Store()
db = CaseDB(DB_PATH)
network = Network()          # shared cross-bank fund-flow graph (synthetic)
NET_LOCK = threading.RLock()
sim = Simulator(store, is_stopped=lambda cid: db.stop.status(cid)["stopped"])


@app.exception_handler(TPError)
def tp_error(_: Request, e: TPError):
    return JSONResponse(status_code=e.code, content={"detail": e.message})


class TxnRequest(BaseModel):
    customer_id: str
    beneficiary_id: str
    amount: float = Field(gt=0)
    hour: int | None = Field(default=None, ge=0, le=23)
    device_id: str | None = None
    on_call: bool = False
    scenario: str = "manual"
    is_mandate: bool = False  # pre-registered auto-debit (EMI/SIP/insurance): Stop Switch exception


class ResolveRequest(BaseModel):
    status: str = Field(pattern="^(CONFIRMED_FRAUD|FALSE_POSITIVE|OPEN)$")
    note: str = ""


class StepUpRequest(BaseModel):
    passed: bool


class CustomerResponse(BaseModel):
    action: str = Field(pattern="^(cancel|proceed)$")
    answers: dict[str, bool] = {}


class DeviceContext(BaseModel):
    """Signals from the customer's app at the moment of a sensitive settings change."""
    device_id: str | None = None
    on_call: bool = False


class TrustedPersonRequest(DeviceContext):
    name: str = Field(min_length=2, max_length=60)
    relation: str
    phone: str = Field(pattern=r"^[6-9]\d{9}$")  # Indian mobile number
    threshold_amount: float = Field(ge=1000, le=1e7)


class InviteResponse(BaseModel):
    accept: bool


class ApprovalDecision(BaseModel):
    token: str
    approve: bool
    note: str = ""


# ---------------- trusted person helpers ----------------
def tp_summary(c, b, amount: float, result: dict, warning: dict | None) -> dict:
    f = result["features"]
    return {
        "customer_name": c.name, "amount": amount, "beneficiary_name": b.name, "beneficiary_bank": b.bank,
        "beneficiary_age_days": f["benef_account_age_days"], "is_new_beneficiary": bool(f["is_new_beneficiary"]),
        "score": result["score"], "decision": result["decision"],
        "reasons": [r["text"] for r in result["reasons"][:3]],
        "pattern": warning["pattern"] if warning else None,
        "warning_title": {"en": warning["en"]["title"], "hi": warning["hi"]["title"]} if warning else None,
    }


def _tp_public(a: dict | None) -> dict | None:
    """Approval info safe to show the customer / analyst (no token)."""
    if not a:
        return None
    return {k: a.get(k) for k in ("id", "kind", "status", "tp_name", "tp_relation", "expires_in", "note")}


def sweep():
    """Expire unanswered trusted-person requests -> the payment is not sent."""
    for txn_id in db.tp.expire_stale():
        t = db.get(txn_id)
        if t and t["status"] in ("ON_HOLD", "AWAITING_TRUSTED_PERSON"):
            db.update(txn_id, status="EXPIRED_NO_APPROVAL",
                      analyst_note="Trusted person did not respond in time; payment not sent.")


def _guard_settings_change(customer_id: str, ctx: DeviceContext, what: str = "Changing trusted-person settings",
                           check_waiting: bool = True):
    """Scammers coach victims to weaken protections (add the scammer, remove the real TP, re-enable
    payments) while on the call; attackers try it from their own device."""
    if ctx.on_call:
        raise HTTPException(403, f"For your safety, {what[0].lower() + what[1:]} isn't allowed during a phone or video call.")
    if (ctx.device_id or f"dev-{customer_id}") not in store.customers[customer_id].known_devices:
        raise HTTPException(403, f"{what} is only allowed from your registered phone.")
    if check_waiting and db.waiting_for_customer(customer_id):
        raise HTTPException(409, "You have a payment waiting for a safety check. Finish or cancel it first.")


CHANNEL_LABEL = {"app": "the customer in the app", "sms": "an SMS to the bank", "ivr": "a call to the bank",
                 "branch": "the branch", "trusted_person": "their trusted person", "bank_auto": "KavachPay (suspected account takeover)"}


def activate_stop(customer_id: str, channel: str, actor: str = "") -> dict:
    """Turn the Stop Switch on, cancel everything still waiting, tell the trusted person."""
    st = db.stop.activate(customer_id, channel, actor)
    cancelled = db.cancel_waiting_for(customer_id, "CANCELLED_BY_STOP_SWITCH",
                                      f"Stop Switch activated via {channel}")
    for tid in cancelled:
        db.tp.cancel_for_txn(tid)
    tp = db.tp.active_for(customer_id)
    if tp:
        db.tp.close_stop_vetoes(tp["id"])
        if channel != "trusted_person":
            name = store.customers[customer_id].name
            db.tp.notice(tp, {
                "en": f"All payments from {name}'s account were stopped by {CHANNEL_LABEL[channel]}. "
                      f"Money can still come in. Please check on them.",
                "hi": f"{name} के खाते से सभी भुगतान रोक दिए गए हैं। खाते में पैसा आता रहेगा। कृपया उनका हाल जानें।"})
    return {**st, "cancelled_payments": cancelled}


def _money_moved(txn_id, customer_id, customer_name, benef_id, benef_name, benef_bank, amount):
    """A payment really left the customer's account: add it to the shared fund-flow graph."""
    kind = store.beneficiaries[benef_id].kind
    with NET_LOCK:
        network.record_payment(customer_id, customer_name, benef_id, benef_name, benef_bank, kind, amount, txn_id)


def _release(t: dict, status: str, **extra):
    store.mark_known(t["customer_id"], t["beneficiary_id"])
    _money_moved(t["id"], t["customer_id"], t["customer_name"], t["beneficiary_id"], t["beneficiary_name"],
                 t["beneficiary_bank"], t["amount"])
    db.update(t["id"], status=status, **extra)


def process(req: TxnRequest) -> dict:
    if req.customer_id not in store.customers:
        raise HTTPException(404, f"unknown customer {req.customer_id}")
    if req.beneficiary_id not in store.beneficiaries:
        raise HTTPException(404, f"unknown beneficiary {req.beneficiary_id}")
    sweep()
    now = time.time()
    hour = req.hour if req.hour is not None else datetime.now().hour
    device = req.device_id or f"dev-{req.customer_id}"
    c, b = store.customers[req.customer_id], store.beneficiaries[req.beneficiary_id]

    stop = db.stop.status(req.customer_id, now)
    if stop["stopped"] and not req.is_mandate:
        # Rejected before scoring: no risk evaluation, no velocity side effects.
        reason = f"Stop Switch is ON (activated by {CHANNEL_LABEL.get(stop['channel'], stop['channel'])})"
        tid = db.insert({
            "ts": now, "customer_id": c.id, "customer_name": c.name, "beneficiary_id": b.id,
            "beneficiary_name": b.name, "beneficiary_bank": b.bank, "amount": req.amount, "device_id": device,
            "scenario": req.scenario, "score": 0, "ml_probability": 0, "rule_score": 0, "decision": "STOPPED",
            "recommended_action": "Rejected: all customer-initiated debits are stopped.",
            "reasons": [{"points": 0, "severity": "info", "text": reason}], "features": {},
            "status": "REJECTED_STOP_SWITCH", "analyst_note": "", "warning": None, "hold_until": None})
        return {"id": tid, "status": "REJECTED_STOP_SWITCH", "decision": "STOPPED", "score": 0, "warning": None,
                "trusted_approval": None, "stop_switch": stop, "reasons": [{"text": reason}]}

    ctx = store.context_for(req.customer_id, req.beneficiary_id, req.amount, hour, device, req.on_call, now)
    result = engine.score(ctx)
    decision = result["decision"]

    tp = db.tp.active_for(req.customer_id, now)
    over_limit = tp is not None and req.amount >= tp["threshold_amount"]
    status = INITIAL_STATUS[decision]
    if decision == "ALLOW" and over_limit:
        status = "AWAITING_TRUSTED_PERSON"

    store.record(req.customer_id, req.beneficiary_id, req.amount, completed=status == "COMPLETED", now=now)
    if decision == "BLOCK":
        store.flag_beneficiary(req.beneficiary_id)  # feed back into our own suspect list

    warning = build_warning(result["features"], decision)
    hold_until = now + COOLING_OFF_SECONDS if decision == "HOLD" else None
    tid = db.insert({
        "ts": now, "customer_id": c.id, "customer_name": c.name, "beneficiary_id": b.id,
        "beneficiary_name": b.name, "beneficiary_bank": b.bank, "amount": req.amount, "device_id": device,
        "scenario": req.scenario, "score": result["score"], "ml_probability": result["ml_probability"],
        "rule_score": result["rule_score"], "decision": decision,
        "recommended_action": result["recommended_action"], "reasons": result["reasons"],
        "features": result["features"], "status": status, "analyst_note": "",
        "warning": warning, "hold_until": hold_until,
    })

    approval = None
    if tp:
        summary = tp_summary(c, b, req.amount, result, warning)
        if decision == "HOLD" or (decision == "ALLOW" and over_limit):
            approval = db.tp.request_approval(tp, tid, summary)   # TP asked in parallel with cooling-off
        elif decision == "BLOCK":
            approval = db.tp.alert(tp, tid, summary)              # family learns immediately
        # STEP_UP over the limit: TP is asked after the customer's own step-up succeeds

    if status == "COMPLETED":
        _money_moved(tid, c.id, c.name, b.id, b.name, b.bank, req.amount)
    out = {"id": tid, "status": status, "warning": warning, "trusted_approval": _tp_public(approval), **result}
    # Someone on a new device just tried a high-risk payment: assume takeover, stop everything else too.
    if AUTO_STOP_ON_TAKEOVER and decision == "BLOCK" and warning and warning["pattern"] == "account_takeover":
        out["stop_switch"] = activate_stop(req.customer_id, "bank_auto", "risk engine")
    if hold_until:
        out["hold_seconds_remaining"] = COOLING_OFF_SECONDS
    return out


def _require(tid: int, status: str) -> dict:
    sweep()
    t = db.get(tid)
    if not t:
        raise HTTPException(404, "not found")
    if t["status"] != status:
        raise HTTPException(409, f"transaction is {t['status']}, expected {status}")
    return t


# ---------------- pages ----------------
@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/trace")
def trace_page():
    return FileResponse(BASE / "static" / "trace.html")


@app.get("/app")
def customer_app():
    return FileResponse(BASE / "static" / "customer.html")


# ---------------- scoring ----------------
@app.post("/api/score")
def score(req: TxnRequest):
    return process(req)


@app.get("/api/scenarios")
def scenarios():
    return SCENARIO_INFO


@app.post("/api/simulate/{scenario}")
def simulate(scenario: str):
    if scenario not in SCENARIO_INFO:
        raise HTTPException(404, f"unknown scenario. Options: {list(SCENARIO_INFO)}")
    return [process(TxnRequest(**r)) for r in sim.generate(scenario)]


# ---------------- customer responses ----------------
@app.post("/api/transactions/{tid}/step_up")
def step_up(tid: int, req: StepUpRequest):
    t = _require(tid, "AWAITING_STEP_UP")
    if not req.passed:
        db.update(tid, status="CANCELLED_BY_CUSTOMER", customer_action="step_up_cancelled")
        return {"status": "CANCELLED_BY_CUSTOMER"}
    tp = db.tp.active_for(t["customer_id"])
    if tp and t["amount"] >= tp["threshold_amount"]:
        c, b = store.customers[t["customer_id"]], store.beneficiaries[t["beneficiary_id"]]
        result = {k: t[k] for k in ("features", "score", "decision", "reasons")}
        approval = db.tp.request_approval(tp, tid, tp_summary(c, b, t["amount"], result, t["warning"]))
        db.update(tid, status="AWAITING_TRUSTED_PERSON", customer_action="step_up_passed")
        return {"status": "AWAITING_TRUSTED_PERSON", "trusted_approval": _tp_public(approval)}
    _release(t, "COMPLETED", customer_action="step_up_passed")
    return {"status": "COMPLETED"}


@app.post("/api/transactions/{tid}/customer_response")
def customer_response(tid: int, req: CustomerResponse):
    """Customer's reaction to the scam warning on a HOLD. All rules are enforced here, not in the app."""
    t = _require(tid, "ON_HOLD")
    unknown = set(req.answers) - set(QUESTIONS)
    if unknown:
        raise HTTPException(422, f"unknown questions: {sorted(unknown)}")

    red_flags = sorted(k for k, v in req.answers.items() if v)
    if red_flags:  # any "yes" = customer is being scammed, regardless of the button pressed or TP approval
        store.flag_beneficiary(t["beneficiary_id"])
        db.tp.cancel_for_txn(tid)
        db.update(tid, status="BLOCKED_SCAM_CONFIRMED", customer_action=req.action, customer_answers=req.answers,
                  analyst_note=f"Customer confirmed red flags: {', '.join(red_flags)}")
        return {"status": "BLOCKED_SCAM_CONFIRMED", "red_flags": red_flags}

    if req.action == "cancel":
        db.tp.cancel_for_txn(tid)
        db.update(tid, status="CANCELLED_BY_CUSTOMER", customer_action="cancel", customer_answers=req.answers)
        return {"status": "CANCELLED_BY_CUSTOMER"}

    missing = sorted(set(QUESTIONS) - set(req.answers))
    if missing:
        raise HTTPException(422, f"answer every question before continuing: {missing}")
    remaining = round(t["hold_until"] - time.time())
    if remaining > 0:
        raise HTTPException(409, f"cooling-off period: {remaining}s remaining")

    approval = db.tp.approval_for_txn(tid)
    if approval and approval["status"] == "PENDING":
        db.update(tid, status="AWAITING_TRUSTED_PERSON", customer_action="proceed", customer_answers=req.answers)
        return {"status": "AWAITING_TRUSTED_PERSON", "trusted_approval": _tp_public(approval)}
    if approval and approval["status"] != "APPROVED":
        raise HTTPException(409, f"trusted person request is {approval['status']}")

    _release(t, "RELEASED_AFTER_WARNING", customer_action="proceed", customer_answers=req.answers)
    return {"status": "RELEASED_AFTER_WARNING"}


@app.post("/api/transactions/{tid}/cancel")
def cancel_waiting(tid: int):
    """Customer stops a payment that is still waiting (step-up / hold / trusted person)."""
    sweep()
    t = db.get(tid)
    if not t:
        raise HTTPException(404, "not found")
    if t["status"] not in WAITING_STATUSES:
        raise HTTPException(409, f"transaction is {t['status']}")
    db.tp.cancel_for_txn(tid)
    db.update(tid, status="CANCELLED_BY_CUSTOMER", customer_action="cancel")
    return {"status": "CANCELLED_BY_CUSTOMER"}


# ---------------- trusted person: customer side ----------------
@app.get("/api/relations")
def relations():
    return RELATIONS


@app.get("/api/customers/{cid}/trusted_person")
def get_trusted_person(cid: str):
    if cid not in store.customers:
        raise HTTPException(404, "unknown customer")
    return db.tp.current_for(cid)


@app.post("/api/customers/{cid}/trusted_person")
def register_trusted_person(cid: str, req: TrustedPersonRequest):
    if cid not in store.customers:
        raise HTTPException(404, "unknown customer")
    if req.relation not in RELATIONS:
        raise HTTPException(422, f"relation must be one of {RELATIONS}")
    _guard_settings_change(cid, req)
    return db.tp.register(cid, store.customers[cid].name, req.name.strip(), req.relation, req.phone, req.threshold_amount)


@app.post("/api/customers/{cid}/trusted_person/remove")
def remove_trusted_person(cid: str, ctx: DeviceContext):
    if cid not in store.customers:
        raise HTTPException(404, "unknown customer")
    _guard_settings_change(cid, ctx)
    return db.tp.request_removal(cid)


# ---------------- stop switch ----------------
class StopRequest(BaseModel):
    channel: str = "app"
    actor: str = ""


class VetoRequest(BaseModel):
    token: str


def _customer(cid: str):
    if cid not in store.customers:
        raise HTTPException(404, "unknown customer")
    return store.customers[cid]


@app.get("/api/customers/{cid}/stop")
def stop_status(cid: str):
    _customer(cid)
    return {**db.stop.status(cid), "events": db.stop.events(cid)}


@app.post("/api/customers/{cid}/stop")
def stop_activate(cid: str, req: StopRequest):
    """Instant, no friction, any channel/device/call state: stopping can only ever protect the account."""
    _customer(cid)
    if req.channel not in CHANNELS or req.channel in ("trusted_person", "bank_auto"):
        raise HTTPException(422, "channel must be one of app, sms, ivr, branch")
    return activate_stop(cid, req.channel, req.actor)


@app.post("/api/customers/{cid}/stop/reenable")
def stop_reenable(cid: str, ctx: DeviceContext):
    c = _customer(cid)
    _guard_settings_change(cid, ctx, what="Turning payments back on", check_waiting=False)
    try:
        st = db.stop.request_reenable(cid)
    except ValueError as e:
        raise HTTPException(409, str(e))
    tp = db.tp.active_for(cid)
    if tp:
        secs = STOP_REENABLE_DELAY_SECONDS
        db.tp.request_stop_veto(tp, {
            "customer_id": cid,
            "en": f"{c.name} asked to turn payments back on. This happens automatically unless you keep them stopped. "
                  f"If someone may be pressuring them, keep payments stopped and call them.",
            "hi": f"{c.name} ने भुगतान फिर से चालू करने का अनुरोध किया है। अगर आप रोक नहीं लगाते, तो यह अपने-आप हो जाएगा। "
                  f"अगर कोई उन पर दबाव डाल रहा हो सकता है, तो भुगतान रुके रहने दें और उन्हें कॉल करें।"}, ttl=secs)
    return st


@app.post("/api/trusted/{tp_id}/stop_customer")
def tp_stop_customer(tp_id: int):
    """Trusted person stops the customer's payments (e.g. they learn about a 'digital arrest' in progress)."""
    tp = db.tp.get(tp_id)
    if not tp or not tp["protecting"]:
        raise HTTPException(403, "Only an active trusted person can do this.")
    return activate_stop(tp["customer_id"], "trusted_person", f"{tp['name']} ({tp['relation']})")


@app.post("/api/approvals/{aid}/keep_stopped")
def tp_keep_stopped(aid: int, req: VetoRequest):
    a = db.tp.use_stop_veto(aid, req.token)
    cid = a["summary"]["customer_id"]
    try:
        return db.stop.keep_stopped(cid, f"{a['tp_name']} ({a['tp_relation']})")
    except ValueError as e:
        raise HTTPException(409, str(e))


# ---------------- trusted person: their own app ----------------
@app.get("/api/trusted_persons")
def list_trusted_persons():
    return db.tp.list_all()


@app.get("/api/trusted/{tp_id}/inbox")
def trusted_inbox(tp_id: int):
    sweep()
    inbox = db.tp.inbox(tp_id)
    for item in inbox["items"]:  # attach live payment status so the TP sees the outcome
        t = db.get(item["txn_id"]) if item["txn_id"] else None
        item["payment_status"] = t["status"] if t else None
    return inbox


@app.post("/api/trusted/{tp_id}/invite")
def trusted_invite(tp_id: int, req: InviteResponse):
    return db.tp.respond_invite(tp_id, req.accept)


@app.post("/api/approvals/{aid}/decide")
def decide_approval(aid: int, req: ApprovalDecision):
    sweep()
    a = db.tp.decide(aid, req.token, req.approve, req.note)
    t = db.get(a["txn_id"])
    who = f"{a['tp_name']} ({a['tp_relation']})"
    if not req.approve:
        if t["status"] in WAITING_STATUSES:
            db.update(t["id"], status="BLOCKED_BY_TRUSTED_PERSON",
                      analyst_note=f"Declined by trusted person {who}. {req.note}".strip())
        return {"approval": "DECLINED", "payment_status": "BLOCKED_BY_TRUSTED_PERSON"}
    if t["status"] == "AWAITING_TRUSTED_PERSON":
        _release(t, "RELEASED_AFTER_WARNING" if t["decision"] == "HOLD" else "COMPLETED",
                 analyst_note=f"Approved by trusted person {who}. {req.note}".strip())
    # if still ON_HOLD, the customer must still finish the questions + cooling-off
    return {"approval": "APPROVED", "payment_status": db.get(t["id"])["status"]}


# ---------------- cross-bank mule tracing ----------------
class FreezeRequest(BaseModel):
    account_ids: list[str] = Field(min_length=1, max_length=500)


@app.get("/api/network/summary")
def network_summary():
    with NET_LOCK:
        return network.summary()


@app.get("/api/network/cases")
def network_cases():
    with NET_LOCK:
        return network.list_cases()


@app.get("/api/network/cases/{case_id}/trace")
def network_trace(case_id: str):
    with NET_LOCK:
        if case_id not in network.cases:
            raise HTTPException(404, "unknown case")
        return network.trace_case(case_id)


@app.post("/api/network/simulate_live")
def network_simulate_live():
    with NET_LOCK:
        return network.simulate_live_scam()


@app.get("/api/network/accounts/top")
def network_top(limit: int = 30):
    with NET_LOCK:
        sc = network.scores()
        top = sorted(sc.items(), key=lambda kv: -kv[1]["score"])[:min(limit, 200)]
        return [{**network.display(k), "score": v["score"], "reasons": v["reasons"][:2]} for k, v in top]


@app.get("/api/network/accounts/{aid}")
def network_account(aid: str):
    with NET_LOCK:
        if aid not in network.accounts:
            raise HTTPException(404, "unknown account")
        return network.account_detail(aid)


@app.get("/api/network/rings")
def network_rings():
    with NET_LOCK:
        return network.rings()


@app.post("/api/network/freeze")
def network_freeze(req: FreezeRequest):
    """Freeze requests to each bank's nodal officer (simulated). Frozen mules that are KavachPay payees
    are also put on our suspect list, so the risk engine blocks further payments to them."""
    with NET_LOCK:
        frozen = network.freeze(req.account_ids)
        store_ids = network.store_ids_for(frozen)
    for sid in store_ids:
        if sid in store.beneficiaries:
            store.flag_beneficiary(sid)
    return {"frozen": frozen, "flagged_payees": [s for s in store_ids if s in store.beneficiaries]}


@app.get("/api/network/txn/{tid}")
def network_for_txn(tid: int):
    """Link from the analyst dashboard: where did this payment's money go?"""
    t = db.get(tid)
    if not t:
        raise HTTPException(404, "not found")
    with NET_LOCK:
        if f"T{tid}" in network.cases:
            return {"case_id": f"T{tid}"}
        aid = network.store_map.get(t["beneficiary_id"])
    if aid:
        return {"case_id": None, "account_id": aid,
                "message": f"No money left the customer's account for this payment ({t['status'].replace('_', ' ').lower()}), "
                           f"but the payee is in the shared network — showing its activity."}
    raise HTTPException(404, f"No money left the customer's account for this payment "
                             f"({t['status'].replace('_', ' ').lower()}), so there is nothing to trace.")


# ---------------- analyst ----------------
@app.get("/api/transactions")
def transactions(limit: int = 50, decision: str | None = None):
    sweep()
    rows = db.list(min(limit, 500), decision)
    approvals = db.tp.approvals_for_txns([r["id"] for r in rows])
    for r in rows:
        r["trusted_approval"] = _tp_public(approvals.get(r["id"]))
    return rows


@app.get("/api/transactions/{tid}")
def transaction(tid: int):
    sweep()
    t = db.get(tid)
    if not t:
        raise HTTPException(404, "not found")
    t["trusted_approval"] = _tp_public(db.tp.approval_for_txn(tid))
    return t


@app.post("/api/transactions/{tid}/resolve")
def resolve(tid: int, req: ResolveRequest):
    if not db.get(tid):
        raise HTTPException(404, "not found")
    db.update(tid, status=req.status, analyst_note=req.note)
    return {"ok": True}


@app.get("/api/stats")
def stats():
    sweep()
    return db.stats()


@app.get("/api/model")
def model_info():
    return {**engine.metrics, "cooling_off_seconds": COOLING_OFF_SECONDS,
            "tp_activation_seconds": TP_ACTIVATION_SECONDS, "tp_removal_delay_seconds": TP_REMOVAL_DELAY_SECONDS,
            "tp_approval_ttl_seconds": TP_APPROVAL_TTL_SECONDS,
            "stop_reenable_delay_seconds": STOP_REENABLE_DELAY_SECONDS}


@app.get("/api/customers")
def customers():
    return [{"id": c.id, "name": c.name, "kind": c.kind, "avg_amount": round(c.avg_amount),
             "known_beneficiaries": sorted(c.known_beneficiaries)} for c in store.customers.values()]


@app.get("/api/beneficiaries")
def beneficiaries():
    return [{"id": b.id, "name": b.name, "bank": b.bank, "kind": b.kind, "flagged": b.flagged,
             "account_age_days": b.account_age_days} for b in store.beneficiaries.values()]


@app.post("/api/demo/fresh_mule")
def demo_fresh_mule():
    """Demo helper: a newly opened mule account with no history yet (early-stage investment/task scam)."""
    b = store.add_beneficiary("mule", account_age_days=12, passthrough_ratio=0.9)
    return {"id": b.id, "name": b.name, "bank": b.bank}


@app.post("/api/reset")
def reset():
    db.reset()
    return {"ok": True}
