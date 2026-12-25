"""Explainable rule layer. Each rule adds risk points and a human-readable reason.

The ML model decides *how risky*; the rules explain *why* (for the customer, the analyst and RBI audit).
"""


def evaluate_rules(f: dict) -> tuple[int, list[dict]]:
    reasons: list[dict] = []

    def add(points: int, severity: str, text: str):
        reasons.append({"points": points, "severity": severity, "text": text})

    ratio = f["amount_ratio"]
    if ratio >= 20:
        add(30, "high", f"Amount is {ratio:.0f}x this customer's average transaction")
    elif ratio >= 5:
        add(15, "medium", f"Amount is {ratio:.1f}x this customer's average transaction")

    if f["is_new_beneficiary"]:
        add(10, "medium", "First-ever payment to this beneficiary")
        if ratio >= 5:
            add(15, "medium", "Large amount sent to a brand-new beneficiary")

    age = f["benef_account_age_days"]
    if age < 7:
        add(20, "high", f"Beneficiary account opened only {age} day(s) ago")
    elif age < 30:
        add(15, "medium", f"Beneficiary account is only {age} days old")

    senders = f["benef_unique_senders_24h"]
    if senders >= 10 and age < 90:
        add(30, "high", f"Young beneficiary account received money from {senders} different people in 24h (mule pattern)")
    elif senders >= 5 and f["benef_passthrough_ratio"] >= 0.8:
        add(20, "high", f"Beneficiary received from {senders} senders and moves money out immediately")

    if f["benef_passthrough_ratio"] >= 0.8:
        add(15, "high", f"{f['benef_passthrough_ratio']:.0%} of money received by beneficiary is withdrawn/forwarded within hours")

    if f["benef_flagged"]:
        add(50, "critical", "Beneficiary is on the suspect / mule registry (I4C / MuleHunter)")

    if f["odd_hour"]:
        add(10, "low", "Transaction at an unusual time for this customer")

    if f["new_device"]:
        add(15, "medium", "Initiated from a device never seen for this customer (possible fake-APK / SIM-swap takeover)")

    if f["on_active_call"] and ratio >= 3:
        add(25, "high", "Customer is on an active phone/video call while sending a large amount (digital-arrest / vishing pattern)")

    if f["sender_txns_1h"] >= 10:
        add(15, "medium", f"{f['sender_txns_1h']} transactions from this customer in the last hour")

    if f["sender_new_benef_24h"] >= 10:
        add(25, "high", f"Payments to {f['sender_new_benef_24h']} new beneficiaries in 24h (portal-compromise / fan-out pattern)")

    if f["customer_account_age_days"] < 30:
        add(5, "low", "Customer account is less than 30 days old")

    score = min(100, sum(r["points"] for r in reasons))
    reasons.sort(key=lambda r: -r["points"])
    return score, reasons
