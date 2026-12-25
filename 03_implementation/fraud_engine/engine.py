"""The fraud risk engine: combines ML probability + explainable rules into a 0-100 score and a decision."""
import os
from pathlib import Path

os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(os.cpu_count() or 1))  # silences a joblib warning on Windows

import joblib
import numpy as np

from features import FEATURES, build_features
from rules import evaluate_rules

ML_WEIGHT = 0.6
RULE_WEIGHT = 0.4
REGISTRY_FLOOR = 85
STEP_UP_FLOOR = 30

DECISIONS = [
    (80, "BLOCK", "Block the transaction, freeze credit to the beneficiary, open a fraud case and report to NCRP (1930)."),
    (60, "HOLD", "Temporarily hold the transaction (cooling-off), show an in-app scam warning, notify the customer's Trusted Person and send to analyst review."),
    (30, "STEP_UP", "Request additional verification: in-app biometric / device-bound confirmation (not an SMS OTP that can be phished)."),
    (0, "ALLOW", "Process normally."),
]


def decide(score: int) -> tuple[str, str]:
    for threshold, decision, action in DECISIONS:
        if score >= threshold:
            return decision, action
    return DECISIONS[-1][1], DECISIONS[-1][2]


class FraudEngine:
    def __init__(self, bundle: dict):
        if bundle["features"] != FEATURES:
            raise ValueError("Model was trained with a different feature list; retrain with `python model.py`.")
        self.model = bundle["model"]
        self.metrics = bundle.get("metrics", {})

    @classmethod
    def load_or_train(cls, path: Path | None = None) -> "FraudEngine":
        from model import MODEL_PATH, train
        path = path or MODEL_PATH
        if Path(path).exists():
            try:
                return cls(joblib.load(path))
            except ValueError:
                pass
        return cls(train(verbose=False))

    def score(self, ctx: dict) -> dict:
        feats = build_features(ctx)
        x = np.array([[feats[f] for f in FEATURES]], dtype=float)
        ml_prob = float(self.model.predict_proba(x)[0, 1])
        rule_score, reasons = evaluate_rules(feats)

        score = round(ML_WEIGHT * ml_prob * 100 + RULE_WEIGHT * rule_score)
        if feats["benef_flagged"]:
            score = max(score, REGISTRY_FLOOR)
        # Policy: a high-value first payment to a new payee always gets step-up verification,
        # even when it looks legitimate (risk-based authentication, RBI 2025 directions).
        if feats["is_new_beneficiary"] and feats["amount_ratio"] >= 5:
            score = max(score, STEP_UP_FLOOR)
        score = int(max(0, min(100, score)))

        decision, action = decide(score)
        return {
            "score": score,
            "ml_probability": round(ml_prob, 4),
            "rule_score": rule_score,
            "decision": decision,
            "recommended_action": action,
            "reasons": reasons,
            "features": feats,
        }
