"""Trusted Person: a relative/friend the customer registers in advance, who must approve risky payments.

Based on the RBI 2026 draft ("Trusted Person" as an additional authentication factor).

Anti-abuse design (scammers will try to make the victim add *them*, or remove the real one):
  * register / remove is refused during a phone call, from a new device, or while a payment is on hold
  * the trusted person must accept the invitation from their own phone
  * protection starts only after an activation delay; removal takes effect only after a delay,
    and the trusted person is notified of the removal request
  * approvals are decided with a one-time token delivered only to the trusted person's app,
    never returned to the customer's app
  * unanswered approval requests expire -> payment is NOT sent (safe default)

Times are seconds; the demo uses short values, a bank would use 24-48 h for activation/removal.
"""
import json
import secrets
import sqlite3
import threading
import time

ACTIONABLE_KINDS = ("APPROVAL", "STOP_VETO")  # kinds the TP acts on with a one-time token
RELATIONS = ["Son", "Daughter", "Spouse", "Father", "Mother", "Brother", "Sister", "Friend", "Other"]


class TPError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class TrustedPersonService:
    def __init__(self, conn: sqlite3.Connection, lock: threading.Lock, activation_seconds=20,
                 removal_delay_seconds=60, approval_ttl_seconds=300):
        self.conn, self.lock = conn, lock
        self.activation_seconds = activation_seconds
        self.removal_delay_seconds = removal_delay_seconds
        self.approval_ttl_seconds = approval_ttl_seconds
        with self.lock:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS trusted_persons (
                id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, customer_name TEXT, name TEXT,
                relation TEXT, phone TEXT, threshold_amount REAL, status TEXT, created_ts REAL,
                accepted_ts REAL, active_from REAL, removal_requested_ts REAL, removal_effective REAL);
            CREATE TABLE IF NOT EXISTS approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, txn_id INTEGER, tp_id INTEGER, token TEXT,
                status TEXT, created_ts REAL, expires_ts REAL, decided_ts REAL, note TEXT, summary TEXT);
            """)
            self.conn.commit()

    # ---------------- helpers ----------------
    def _q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.conn.execute(sql, args)
            rows = cur.fetchall()
        rows = [dict(r) for r in rows]
        return (rows[0] if rows else None) if one else rows

    def _x(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    def _public_tp(self, tp: dict | None, now: float) -> dict | None:
        if not tp:
            return None
        s = tp["status"]
        if s == "INVITED":
            eff, wait = "INVITED", 0
        elif s == "ACCEPTED":
            wait = max(0, tp["active_from"] - now)
            eff = "ACTIVE" if wait == 0 else "ACTIVATING"
        elif s == "REMOVAL_REQUESTED":
            wait = max(0, tp["removal_effective"] - now)
            eff = "REMOVAL_PENDING" if wait else "REMOVED"
        else:
            eff, wait = s, 0
        masked = "XXXXXX" + tp["phone"][-4:]
        return {"id": tp["id"], "customer_id": tp["customer_id"], "customer_name": tp["customer_name"],
                "name": tp["name"], "relation": tp["relation"], "phone_masked": masked,
                "threshold_amount": tp["threshold_amount"], "status": eff, "seconds_until_change": round(wait),
                "protecting": eff in ("ACTIVE", "REMOVAL_PENDING")}

    def _finalize_removals(self, now: float):
        self._x("UPDATE trusted_persons SET status='REMOVED' WHERE status='REMOVAL_REQUESTED' AND removal_effective <= ?", [now])

    # ---------------- trusted person lifecycle ----------------
    def current_for(self, customer_id: str, now: float | None = None) -> dict | None:
        now = now or time.time()
        self._finalize_removals(now)
        tp = self._q("SELECT * FROM trusted_persons WHERE customer_id=? AND status IN "
                     "('INVITED','ACCEPTED','REMOVAL_REQUESTED') ORDER BY id DESC LIMIT 1", [customer_id], one=True)
        return self._public_tp(tp, now)

    def active_for(self, customer_id: str, now: float | None = None) -> dict | None:
        tp = self.current_for(customer_id, now)
        return tp if tp and tp["protecting"] else None

    def get(self, tp_id: int, now: float | None = None) -> dict | None:
        now = now or time.time()
        self._finalize_removals(now)
        return self._public_tp(self._q("SELECT * FROM trusted_persons WHERE id=?", [tp_id], one=True), now)

    def list_all(self) -> list[dict]:
        now = time.time()
        self._finalize_removals(now)
        return [self._public_tp(r, now) for r in self._q("SELECT * FROM trusted_persons ORDER BY id DESC")]

    def register(self, customer_id, customer_name, name, relation, phone, threshold_amount) -> dict:
        if self.current_for(customer_id):
            raise TPError(409, "A trusted person is already registered. Remove them first.")
        tid = self._x("INSERT INTO trusted_persons (customer_id, customer_name, name, relation, phone, threshold_amount,"
                      " status, created_ts) VALUES (?,?,?,?,?,?, 'INVITED', ?)",
                      [customer_id, customer_name, name, relation, phone, threshold_amount, time.time()])
        return self.get(tid)

    def respond_invite(self, tp_id: int, accept: bool) -> dict:
        tp = self.get(tp_id)
        if not tp or tp["status"] != "INVITED":
            raise TPError(409, "No pending invitation.")
        now = time.time()
        if accept:
            self._x("UPDATE trusted_persons SET status='ACCEPTED', accepted_ts=?, active_from=? WHERE id=?",
                    [now, now + self.activation_seconds, tp_id])
        else:
            self._x("UPDATE trusted_persons SET status='INVITE_DECLINED' WHERE id=?", [tp_id])
        return self.get(tp_id)

    def request_removal(self, customer_id: str) -> dict:
        tp = self.current_for(customer_id)
        if not tp:
            raise TPError(404, "No trusted person registered.")
        now = time.time()
        if tp["status"] == "REMOVAL_PENDING":
            raise TPError(409, "Removal already requested.")
        if not tp["protecting"]:  # invited / activating: nothing to protect yet, remove immediately
            self._x("UPDATE trusted_persons SET status='REMOVED' WHERE id=?", [tp["id"]])
            return self.get(tp["id"])
        self._x("UPDATE trusted_persons SET status='REMOVAL_REQUESTED', removal_requested_ts=?, removal_effective=? "
                "WHERE id=?", [now, now + self.removal_delay_seconds, tp["id"]])
        self._notify(tp["id"], None, "NOTICE", {
            "en": f"{tp['customer_name']} asked to remove you as their Trusted Person. This takes effect later. "
                  f"If they are being pressured by someone on the phone, call them now.",
            "hi": f"{tp['customer_name']} ने आपको ट्रस्टेड पर्सन से हटाने का अनुरोध किया है। यह कुछ समय बाद लागू होगा। "
                  f"अगर फ़ोन पर कोई उन पर दबाव डाल रहा है, तो उन्हें अभी कॉल करें।"})
        return self.get(tp["id"])

    # ---------------- approvals / alerts ----------------
    def _notify(self, tp_id, txn_id, kind, summary, ttl=None) -> dict:
        now = time.time()
        actionable = kind in ACTIONABLE_KINDS
        token = secrets.token_urlsafe(24) if actionable else None
        aid = self._x("INSERT INTO approvals (kind, txn_id, tp_id, token, status, created_ts, expires_ts, summary) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      [kind, txn_id, tp_id, token, "PENDING" if actionable else "INFO", now,
                       now + ttl if ttl is not None else None, json.dumps(summary)])
        return self._public_approval(self._q("SELECT * FROM approvals WHERE id=?", [aid], one=True))

    def request_approval(self, tp: dict, txn_id: int, summary: dict) -> dict:
        return self._notify(tp["id"], txn_id, "APPROVAL", summary, ttl=self.approval_ttl_seconds)

    def alert(self, tp: dict, txn_id: int, summary: dict) -> dict:
        return self._notify(tp["id"], txn_id, "ALERT", summary)

    def _public_approval(self, a: dict | None, with_token=False) -> dict | None:
        if not a:
            return None
        out = {k: v for k, v in a.items() if k != "token" or with_token}
        out["summary"] = json.loads(a["summary"]) if a["summary"] else None
        if a["expires_ts"] and a["status"] == "PENDING":
            out["expires_in"] = max(0, round(a["expires_ts"] - time.time()))
        tp = self._q("SELECT name, relation FROM trusted_persons WHERE id=?", [a["tp_id"]], one=True)
        out["tp_name"], out["tp_relation"] = (tp["name"], tp["relation"]) if tp else (None, None)
        return out

    def approval_for_txn(self, txn_id: int) -> dict | None:
        a = self._q("SELECT * FROM approvals WHERE txn_id=? AND kind='APPROVAL' ORDER BY id DESC LIMIT 1", [txn_id], one=True)
        return self._public_approval(a)

    def approvals_for_txns(self, txn_ids: list[int]) -> dict[int, dict]:
        if not txn_ids:
            return {}
        rows = self._q(f"SELECT * FROM approvals WHERE kind IN ('APPROVAL','ALERT') AND txn_id IN "
                       f"({','.join('?' * len(txn_ids))}) ORDER BY id", txn_ids)
        return {r["txn_id"]: self._public_approval(r) for r in rows}

    def inbox(self, tp_id: int) -> dict:
        """What the trusted person's own app shows. Pending approvals carry their one-time token."""
        tp = self.get(tp_id)
        if not tp:
            raise TPError(404, "Unknown trusted person.")
        rows = self._q("SELECT * FROM approvals WHERE tp_id=? ORDER BY id DESC LIMIT 30", [tp_id])
        return {"trusted_person": tp,
                "items": [self._public_approval(r, with_token=r["status"] == "PENDING") for r in rows]}

    def decide(self, approval_id: int, token: str, approve: bool, note: str = "") -> dict:
        a = self._q("SELECT * FROM approvals WHERE id=? AND kind='APPROVAL'", [approval_id], one=True)
        if not a:
            raise TPError(404, "Unknown approval request.")
        if not token or not a["token"] or not secrets.compare_digest(token, a["token"]):
            raise TPError(403, "Invalid approval token.")
        if a["status"] != "PENDING":
            raise TPError(409, f"Request is already {a['status']}.")
        if a["expires_ts"] and time.time() > a["expires_ts"]:
            raise TPError(409, "Request has expired.")
        self._x("UPDATE approvals SET status=?, decided_ts=?, note=?, token=NULL WHERE id=?",
                ["APPROVED" if approve else "DECLINED", time.time(), note, approval_id])
        return self._public_approval(self._q("SELECT * FROM approvals WHERE id=?", [approval_id], one=True))

    def cancel_for_txn(self, txn_id: int):
        self._x("UPDATE approvals SET status='CANCELLED', token=NULL WHERE txn_id=? AND status='PENDING'", [txn_id])

    def expire_stale(self, now: float | None = None) -> list[int]:
        """Expire unanswered approval requests; returns the affected transaction ids."""
        now = now or time.time()
        rows = self._q("SELECT id, txn_id FROM approvals WHERE status='PENDING' AND expires_ts <= ?", [now])
        if rows:
            self._x(f"UPDATE approvals SET status='EXPIRED', token=NULL WHERE id IN ({','.join('?' * len(rows))})",
                    [r["id"] for r in rows])
        return [r["txn_id"] for r in rows if r["txn_id"]]

    def notice(self, tp: dict, summary: dict) -> dict:
        return self._notify(tp["id"], None, "NOTICE", summary)

    # ---------------- stop-switch veto ----------------
    def request_stop_veto(self, tp: dict, summary: dict, ttl: int) -> dict:
        """Customer asked to turn payments back on: TP may press 'keep stopped' until it takes effect."""
        return self._notify(tp["id"], None, "STOP_VETO", summary, ttl=ttl)

    def use_stop_veto(self, approval_id: int, token: str) -> dict:
        a = self._q("SELECT * FROM approvals WHERE id=? AND kind='STOP_VETO'", [approval_id], one=True)
        if not a:
            raise TPError(404, "Unknown request.")
        if not token or not a["token"] or not secrets.compare_digest(token, a["token"]):
            raise TPError(403, "Invalid token.")
        if a["status"] != "PENDING" or (a["expires_ts"] and time.time() > a["expires_ts"]):
            raise TPError(409, "This request is no longer open.")
        self._x("UPDATE approvals SET status='USED', decided_ts=?, token=NULL WHERE id=?", [time.time(), approval_id])
        return self._public_approval(self._q("SELECT * FROM approvals WHERE id=?", [approval_id], one=True))

    def close_stop_vetoes(self, tp_id: int):
        self._x("UPDATE approvals SET status='CANCELLED', token=NULL WHERE tp_id=? AND kind='STOP_VETO' AND status='PENDING'", [tp_id])
