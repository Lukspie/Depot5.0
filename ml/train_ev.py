"""Train and compare the van predictive maintenance models (phase 8, ADR-073).

Data:   ml/data/ev_clean.csv  (python ml/ev_prepare.py, from the Kaggle dataset)
Output: ml/artifacts/van_model.joblib + van_model.json (metrics of both algorithms)

    docker compose run --rm --no-deps -u root -v "$PWD/ml:/app/ml" app python ml/train_ev.py

Two tasks, two algorithms each, the same time split:
- classification: failure within 30 days (Accuracy, Precision, Recall, F1, ROC-AUC),
- regression: remaining useful life in days (MAE, RMSE, R²),
- RandomForest vs. HistGradientBoosting, plus a trivial baseline.

The dataset's own targets do not depend on the sensors (ml/ev_prepare.py). Both algorithms are
trained on them first to show it (`originalLabels`), then the labels are derived from the sensors
with the rule in `depotrack.ml.van` (stress of each component -> degradation + noise -> RUL;
failure = RUL <= 30 days). The rule is documented, the noise keeps the task from being trivial.
"""

import csv
import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)

from depotrack.ml.van import (
    ARTIFACT,
    FEATURE_KEYS,
    FEATURES,
    HORIZON_DAYS,
    component_stress,
    degradation,
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "ev_clean.csv"
OUT = ROOT / "artifacts"
SEED = 42
# label rule (ADR-073): RUL = 365 d * exp(-DECAY * degradation²) with noise on both; the failure
# horizon (30 d) is reached at a degradation of ~0.9: one component close to its critical value
MAX_RUL = 365.0
DECAY = 3.085  # ln(365 / 30) / 0.9²
LATENT_NOISE = 0.08
RUL_NOISE = 0.15


def load() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict[str, float]]]:
    """Features, year, original failure label, original RUL and the readings (by telematics key)."""
    rows_x, years, fail, rul, readings = [], [], [], [], []
    with DATA.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            reading = {feat.key: float(r[feat.column]) for feat in FEATURES}
            readings.append(reading)
            rows_x.append([reading[k] for k in FEATURE_KEYS])
            years.append(int(r["Timestamp"][:4]))
            fail.append(int(r["Failure_Probability"]))
            rul.append(float(r["RUL"]))
    return np.array(rows_x), np.array(years), np.array(fail), np.array(rul), readings


def derive_labels(readings: list[dict[str, float]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """RUL (days), failure within the horizon and the noiseless degradation (ADR-073)."""
    rng = np.random.default_rng(SEED)
    deg = np.array([degradation(component_stress(r)) for r in readings])
    latent = np.clip(deg + rng.normal(0, LATENT_NOISE, len(deg)), 0, None)
    rul = np.clip(
        MAX_RUL * np.exp(-DECAY * latent**2) * np.exp(rng.normal(0, RUL_NOISE, len(deg))), 0, MAX_RUL
    )
    return rul, (rul <= HORIZON_DAYS).astype(int), deg


def classifiers() -> dict[str, Any]:
    return {
        "RandomForest": RandomForestClassifier(
            n_estimators=200,
            min_samples_leaf=5,
            class_weight="balanced_subsample",
            n_jobs=-1,
            random_state=SEED,
        ),
        "HistGradientBoosting": HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.05, max_leaf_nodes=31, random_state=SEED
        ),
    }


def regressors() -> dict[str, Any]:
    return {
        "RandomForest": RandomForestRegressor(
            n_estimators=200, min_samples_leaf=5, n_jobs=-1, random_state=SEED
        ),
        "HistGradientBoosting": HistGradientBoostingRegressor(
            max_iter=300, learning_rate=0.05, loss="absolute_error", random_state=SEED
        ),
    }


def best_threshold(y: np.ndarray, p: np.ndarray) -> float:
    """Threshold with the best F1 on the validation year."""
    grid = np.round(np.arange(0.1, 0.91, 0.05), 2)
    scores = [f1_score(y, p >= t) for t in grid]
    return float(grid[int(np.argmax(scores))])


def cls_metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, Any]:
    pred = p >= threshold
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "accuracy": round(float(accuracy_score(y, pred)), 4),
        "precision": round(float(precision_score(y, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y, pred)), 4),
        "f1": round(float(f1_score(y, pred)), 4),
        "rocAuc": round(float(roc_auc_score(y, p)), 4),
        "threshold": threshold,
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def reg_metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y, pred)), 2),
        "rmse": round(float(np.sqrt(mean_squared_error(y, pred))), 2),
        "r2": round(float(r2_score(y, pred)), 4),
        # where it matters: vans that really fail within the horizon
        "maeAtRisk": round(
            float(mean_absolute_error(y[y <= HORIZON_DAYS], pred[y <= HORIZON_DAYS])), 2
        ),
    }


def original_labels(
    x: np.ndarray, years: np.ndarray, fail: np.ndarray, rul: np.ndarray
) -> dict[str, Any]:
    """Both algorithms on the dataset's own targets: chance level (ml/README.md). 40 000 training
    rows are enough to show it (a forest grown on pure noise is slow)."""
    tr = np.zeros(len(years), dtype=bool)
    tr[
        np.random.default_rng(SEED).choice(
            np.flatnonzero(years <= 2023), size=40_000, replace=False
        )
    ] = True
    te = years == 2024
    out: dict[str, Any] = {}
    for name, clf in classifiers().items():
        clf.fit(x[tr], fail[tr])
        p = clf.predict_proba(x[te])[:, 1]
        out[name] = {"rocAuc": round(float(roc_auc_score(fail[te], p)), 4)}
    for name, reg in regressors().items():
        reg.fit(x[tr], rul[tr])
        out[name]["rulMae"] = round(float(mean_absolute_error(rul[te], reg.predict(x[te]))), 2)
    out["rulMaeMedianBaseline"] = round(
        float(mean_absolute_error(rul[te], np.full(te.sum(), np.median(rul[tr])))), 2
    )
    out["failureRate"] = round(float(fail.mean()), 4)
    return out


def main() -> None:
    if not DATA.exists():
        raise SystemExit(f"missing {DATA}: run python ml/ev_prepare.py first")
    x, years, fail0, rul0, readings = load()
    rul, fail, _ = derive_labels(readings)
    train, val, test = years <= 2022, years == 2023, years == 2024
    fit = years <= 2023  # final models: train + validation
    print(
        f"rows {len(x)}: train {train.sum()}, validation {val.sum()}, test {test.sum()}; failure rate {fail.mean():.3f}"
    )

    metrics: dict[str, Any] = {
        "task": f"failure within {HORIZON_DAYS} days (classification) and remaining useful life in days (regression)",
        "data": "Kaggle EVIoT-PredictiveMaint (15-min rows 2020-2024), labels derived from the sensors (ADR-073)",
        "features": [f.column for f in FEATURES],
        "split": {
            "train": "2020-2022",
            "validation": "2023",
            "test": "2024",
            "rows": {
                "train": int(train.sum()),
                "validation": int(val.sum()),
                "test": int(test.sum()),
            },
        },
        "failureRate": round(float(fail.mean()), 4),
        "labelRule": {
            "maxRulDays": MAX_RUL,
            "decay": DECAY,
            "latentNoise": LATENT_NOISE,
            "rulNoise": RUL_NOISE,
        },
        "classification": {},
        "regression": {},
    }

    # --- classification: threshold on validation, final fit on train + validation, test
    fitted_cls: dict[str, Any] = {}
    for name, clf in classifiers().items():
        clf.fit(x[train], fail[train])
        thr = best_threshold(fail[val], clf.predict_proba(x[val])[:, 1])
        val_f1 = float(f1_score(fail[val], clf.predict_proba(x[val])[:, 1] >= thr))
        start = time.perf_counter()
        clf.fit(x[fit], fail[fit])
        seconds = time.perf_counter() - start
        p = clf.predict_proba(x[test])[:, 1]
        metrics["classification"][name] = cls_metrics(fail[test], p, thr) | {
            "validationF1": round(val_f1, 4),
            "trainSeconds": round(seconds, 1),
        }
        fitted_cls[name] = clf
    majority = np.zeros(test.sum())
    metrics["classification"]["baselineMajority"] = {
        "accuracy": round(float(accuracy_score(fail[test], majority)), 4),
        "f1": 0.0,
        "note": "always 'no failure'",
    }

    # --- regression
    fitted_reg: dict[str, Any] = {}
    for name, reg in regressors().items():
        reg.fit(x[train], rul[train])
        val_mae = float(mean_absolute_error(rul[val], reg.predict(x[val])))
        start = time.perf_counter()
        reg.fit(x[fit], rul[fit])
        seconds = time.perf_counter() - start
        metrics["regression"][name] = reg_metrics(rul[test], reg.predict(x[test])) | {
            "validationMae": round(val_mae, 2),
            "trainSeconds": round(seconds, 1),
        }
        fitted_reg[name] = reg
    median = np.full(test.sum(), np.median(rul[fit]))
    metrics["regression"]["baselineMedian"] = reg_metrics(rul[test], median)

    # --- choice on validation only (the test year decides nothing)
    best_cls = max(fitted_cls, key=lambda n: metrics["classification"][n]["validationF1"])
    best_reg = min(fitted_reg, key=lambda n: metrics["regression"][n]["validationMae"])
    metrics["chosen"] = {
        "classifier": best_cls,
        "regressor": best_reg,
        "by": "validation F1 / validation MAE",
    }
    threshold = float(metrics["classification"][best_cls]["threshold"])

    sample = np.random.default_rng(SEED).choice(np.flatnonzero(test), size=5000, replace=False)
    imp = permutation_importance(
        fitted_cls[best_cls],
        x[sample],
        fail[sample],
        scoring="roc_auc",
        n_repeats=5,
        random_state=SEED,
        n_jobs=-1,
    )
    order = np.argsort(-imp.importances_mean)
    metrics["featureImportance"] = [
        {
            "feature": FEATURES[i].column,
            "label": FEATURES[i].label,
            "drop": round(float(imp.importances_mean[i]), 4),
        }
        for i in order
    ]
    print("original labels ...")
    metrics["originalLabels"] = original_labels(x, years, fail0, rul0)
    metrics["sklearn"] = sklearn.__version__

    OUT.mkdir(exist_ok=True)
    joblib.dump(
        {
            "classifier": fitted_cls[best_cls],
            "regressor": fitted_reg[best_reg],
            "threshold": threshold,
            "features": list(FEATURE_KEYS),
            "metrics": metrics,
            "sklearn": sklearn.__version__,
        },
        OUT / ARTIFACT,
        compress=3,
    )
    (OUT / "van_model.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {k: metrics[k] for k in ("classification", "regression", "chosen", "originalLabels")},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
