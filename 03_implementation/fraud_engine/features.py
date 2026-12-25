"""Feature engineering shared by training (synthetic data) and live scoring.

Both paths build a plain `ctx` dict with the raw context of a transaction and call
`build_features(ctx)`, so the model sees identical features in training and production.
"""
import math

FEATURES = [
    "amount_ratio",
    "amount_zscore",
    "log_amount",
    "is_new_beneficiary",
    "new_device",
    "on_active_call",
    "odd_hour",
    "benef_account_age_days",
    "benef_unique_senders_24h",
    "benef_passthrough_ratio",
    "benef_flagged",
    "sender_txns_1h",
    "sender_new_benef_24h",
    "customer_account_age_days",
]

# Keys a ctx dict must contain.
CTX_KEYS = [
    "amount", "hour", "cust_avg", "cust_std", "usual_start", "usual_end",
    "customer_account_age_days", "is_new_beneficiary", "new_device", "on_call",
    "benef_age_days", "benef_unique_senders_24h", "benef_passthrough", "benef_flagged",
    "sender_txns_1h", "sender_new_benef_24h",
]


def is_odd_hour(hour: int, start: int, end: int) -> bool:
    """True if `hour` is outside the customer's usual window [start, end] (handles wrap past midnight)."""
    if start <= end:
        return not (start <= hour <= end)
    return not (hour >= start or hour <= end)


def build_features(ctx: dict) -> dict:
    missing = [k for k in CTX_KEYS if k not in ctx]
    if missing:
        raise KeyError(f"context missing keys: {missing}")

    amount = float(ctx["amount"])
    avg = max(float(ctx["cust_avg"]), 1.0)
    std = max(float(ctx["cust_std"]), avg * 0.1)

    return {
        "amount_ratio": round(amount / avg, 3),
        "amount_zscore": round(max(-5.0, min(50.0, (amount - avg) / std)), 3),
        "log_amount": round(math.log10(max(amount, 1.0)), 3),
        "is_new_beneficiary": int(bool(ctx["is_new_beneficiary"])),
        "new_device": int(bool(ctx["new_device"])),
        "on_active_call": int(bool(ctx["on_call"])),
        "odd_hour": int(is_odd_hour(int(ctx["hour"]), int(ctx["usual_start"]), int(ctx["usual_end"]))),
        "benef_account_age_days": int(ctx["benef_age_days"]),
        "benef_unique_senders_24h": int(ctx["benef_unique_senders_24h"]),
        "benef_passthrough_ratio": round(float(ctx["benef_passthrough"]), 3),
        "benef_flagged": int(bool(ctx["benef_flagged"])),
        "sender_txns_1h": int(ctx["sender_txns_1h"]),
        "sender_new_benef_24h": int(ctx["sender_new_benef_24h"]),
        "customer_account_age_days": int(ctx["customer_account_age_days"]),
    }
