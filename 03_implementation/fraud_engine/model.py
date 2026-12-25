"""Train the ML part of the fraud engine.

Run:  python model.py
Saves model/fraud_model.joblib and prints evaluation metrics.
"""
import os
from pathlib import Path

os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(os.cpu_count() or 1))  # silences a joblib warning on Windows

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import confusion_matrix, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split

from data_generator import generate
from features import FEATURES

MODEL_PATH = Path(__file__).parent / "model" / "fraud_model.joblib"


def train(n: int = 60000, seed: int = 42, verbose: bool = True) -> dict:
    X, y, scen = generate(n, seed)
    idx = np.arange(len(y))
    X_tr, X_te, y_tr, y_te, _, idx_te = train_test_split(X, y, idx, test_size=0.2, random_state=seed, stratify=y)

    clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31,
                                         l2_regularization=1.0, random_state=seed)
    clf.fit(X_tr, y_tr)

    prob = clf.predict_proba(X_te)[:, 1]
    pred = (prob >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_te, pred).ravel()
    metrics = {
        "train_rows": int(len(y_tr)),
        "test_rows": int(len(y_te)),
        "fraud_rate": round(float(y.mean()), 4),
        "roc_auc": round(float(roc_auc_score(y_te, prob)), 4),
        "precision": round(float(precision_score(y_te, pred)), 4),
        "recall": round(float(recall_score(y_te, pred)), 4),
        "false_positive_rate": round(float(fp / (fp + tn)), 4),
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
    # Per-scenario detection rate on the test set
    scen_te = np.array(scen)[idx_te]
    metrics["flag_rate_by_scenario"] = {
        s: round(float(pred[scen_te == s].mean()), 4) for s in sorted(set(scen_te))
    }

    bundle = {"model": clf, "features": FEATURES, "metrics": metrics}
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump(bundle, MODEL_PATH)
    if verbose:
        import json
        print(json.dumps(metrics, indent=2))
        print(f"Saved model to {MODEL_PATH}")
    return bundle


if __name__ == "__main__":
    train()
