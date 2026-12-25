"""Stop Switch: one action that immediately stops every customer-initiated debit (RBI 2026 draft).

Asymmetric friction by design:
  * Turning it ON  -> instant, from any channel (app, SMS, IVR, branch, trusted person, risk engine),
                      no OTP, allowed during calls and from any device. The worst an attacker can do
                      by pressing it is *protect* the account.
  * Turning it OFF -> only from the registered phone, never during a call, takes effect after a delay,
                      the trusted person is notified and can veto ("keep stopped").
Inward credits are never affected. Pre-registered mandates (EMI / SIP / insurance auto-debits) are
the "specified exceptions" and still run.
"""
import sqlite3
import threading
import time

CHANNELS = ["app", "sms", "ivr", "branch", "trusted_person", "bank_auto"]


class StopSwitchService:
    def __init__(self, conn: sqlite3.Connection, lock: threading.Lock, reenable_delay_seconds: int = 60):
        self.conn, self.lock = conn, lock
        self.reenable_delay_seconds = reenable_delay_seconds
        with self.lock:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS stop_switch (
                customer_id TEXT PRIMARY KEY, state TEXT, activated_ts REAL, channel TEXT, actor TEXT,
                reenable_effective REAL);
            CREATE TABLE IF NOT EXISTS stop_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, ts REAL, event TEXT, channel TEXT, actor TEXT);
            """)
            self.conn.commit()

    def _row(self, cid):
        with self.lock:
            r = self.conn.execute("SELECT * FROM stop_switch WHERE customer_id=?", [cid]).fetchone()
        return dict(r) if r else None

    def _log(self, cid, event, channel="", actor=""):
        with self.lock:
            self.conn.execute("INSERT INTO stop_events (customer_id, ts, event, channel, actor) VALUES (?,?,?,?,?)",
                              [cid, time.time(), event, channel, actor])
            self.conn.commit()

    def _set(self, cid, **f):
        with self.lock:
            self.conn.execute("INSERT OR IGNORE INTO stop_switch (customer_id, state) VALUES (?, 'OFF')", [cid])
            self.conn.execute(f"UPDATE stop_switch SET {', '.join(f'{k}=?' for k in f)} WHERE customer_id=?",
                              [*f.values(), cid])
            self.conn.commit()

    def status(self, cid: str, now: float | None = None) -> dict:
        now = now or time.time()
        r = self._row(cid)
        if r and r["state"] == "REENABLE_PENDING" and now >= r["reenable_effective"]:
            self._set(cid, state="OFF", reenable_effective=None)
            self._log(cid, "REENABLED")
            r = self._row(cid)
        state = r["state"] if r else "OFF"
        out = {"customer_id": cid, "state": state, "stopped": state in ("ON", "REENABLE_PENDING")}
        if out["stopped"]:
            out.update(since=r["activated_ts"], channel=r["channel"], actor=r["actor"])
        if state == "REENABLE_PENDING":
            out["reenable_in"] = max(0, round(r["reenable_effective"] - now))
        return out

    def activate(self, cid: str, channel: str, actor: str = "") -> dict:
        if channel not in CHANNELS:
            raise ValueError(f"channel must be one of {CHANNELS}")
        cur = self.status(cid)
        if cur["state"] == "ON":
            return cur
        if cur["state"] == "REENABLE_PENDING":  # pressing stop again cancels the pending re-enable
            self._set(cid, state="ON", reenable_effective=None)
            self._log(cid, "REENABLE_CANCELLED", channel, actor)
        else:
            self._set(cid, state="ON", activated_ts=time.time(), channel=channel, actor=actor, reenable_effective=None)
            self._log(cid, "ACTIVATED", channel, actor)
        return self.status(cid)

    def request_reenable(self, cid: str) -> dict:
        cur = self.status(cid)
        if cur["state"] != "ON":
            raise ValueError(f"payments are not stopped (state {cur['state']})")
        self._set(cid, state="REENABLE_PENDING", reenable_effective=time.time() + self.reenable_delay_seconds)
        self._log(cid, "REENABLE_REQUESTED", "app")
        return self.status(cid)

    def keep_stopped(self, cid: str, actor: str) -> dict:
        if self.status(cid)["state"] != "REENABLE_PENDING":
            raise ValueError("no re-enable request pending")
        self._set(cid, state="ON", reenable_effective=None)
        self._log(cid, "REENABLE_VETOED", "trusted_person", actor)
        return self.status(cid)

    def events(self, cid: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM stop_events WHERE customer_id=? ORDER BY id DESC LIMIT 20", [cid]).fetchall()
        return [dict(r) for r in rows]

    def stopped_count(self) -> int:
        with self.lock:
            ids = [r[0] for r in self.conn.execute("SELECT customer_id FROM stop_switch WHERE state != 'OFF'")]
        return sum(self.status(c)["stopped"] for c in ids)
