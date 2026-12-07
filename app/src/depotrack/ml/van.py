"""Predictive maintenance of the electric courier vans (phase 8, ADR-072..074).

Shared by the training script (`ml/train_ev.py`) and the app job, so the features are encoded
the same way in both:

- `FEATURES`: the model inputs, as dataset columns (Kaggle EVIoT-PredictiveMaint) and as the keys
  telematics sends (`/internal/vans/telemetry`),
- `LIMITS` and `component_stress`: how far a sensor is out of the healthy band of the dataset
  (p25/p75) towards its critical value (p01/p99). The training labels are derived from this stress
  (the dataset's own labels are random, ml/README.md), and the app uses it to say which component
  the risk comes from,
- `VanModel`: the classifier (failure within `HORIZON_DAYS`) and the regressor (remaining useful
  life in days) chosen by `ml/train_ev.py`.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn

log = logging.getLogger(__name__)

ARTIFACT = "van_model.joblib"
HORIZON_DAYS = 30
COMPONENTS = ("battery", "motor", "brakes", "tires")


@dataclass(frozen=True)
class Feature:
    column: str  # dataset column
    key: str  # telematics reading
    label: str  # UI (Slovak)
    unit: str


FEATURES: tuple[Feature, ...] = (
    Feature("SoH", "soh", "Zdravie batérie (SoH)", ""),
    Feature("Battery_Voltage", "batteryVoltage", "Napätie batérie", "V"),
    Feature("Battery_Temperature", "batteryTemp", "Teplota batérie", "°C"),
    Feature("Charge_Cycles", "chargeCycles", "Nabíjacie cykly", ""),
    Feature("Motor_Temperature", "motorTemp", "Teplota motora", "°C"),
    Feature("Motor_Vibration", "motorVibration", "Vibrácie motora", "g"),
    Feature("Power_Consumption", "powerConsumption", "Odber", "kW"),
    Feature("Brake_Pad_Wear", "brakePadWear", "Opotrebenie bŕzd", ""),
    Feature("Brake_Pressure", "brakePressure", "Tlak bŕzd", "bar"),
    Feature("Reg_Brake_Efficiency", "regenEfficiency", "Účinnosť rekuperácie", ""),
    Feature("Tire_Pressure", "tirePressure", "Tlak pneumatík", "psi"),
    Feature("Tire_Temperature", "tireTemp", "Teplota pneumatík", "°C"),
    Feature("Suspension_Load", "suspensionLoad", "Záťaž podvozku", "kg"),
    Feature("Ambient_Temperature", "ambientTemp", "Vonkajšia teplota", "°C"),
    Feature("Load_Weight", "loadWeight", "Náklad", "kg"),
    Feature("Route_Roughness", "routeRoughness", "Drsnosť trasy", ""),
    Feature("Distance_Traveled", "distanceKm", "Prejdené za 15 min", "km"),
)
FEATURE_KEYS = tuple(f.key for f in FEATURES)


@dataclass(frozen=True)
class Limit:
    key: str
    normal: float  # edge of the healthy band (dataset p75, or p25 when low is bad)
    critical: float  # dataset p99 (p01 when low is bad)
    weight: float  # how much this sensor alone at its critical value stresses its component


# per component: sensors, their healthy edge and critical value (dataset quantiles, rounded;
# ml/ev_prepare.py prints them) and weights. `critical < normal` means a low value is bad.
LIMITS: dict[str, tuple[Limit, ...]] = {
    "battery": (
        Limit("soh", 0.91, 0.42, 0.9),
        Limit("batteryTemp", 34.0, 59.0, 0.8),
        Limit("chargeCycles", 190.0, 690.0, 0.5),
    ),
    "motor": (
        Limit("motorVibration", 0.47, 1.93, 0.9),
        Limit("motorTemp", 58.0, 98.0, 0.7),
    ),
    "brakes": (
        Limit("brakePadWear", 0.28, 0.98, 0.9),
        Limit("regenEfficiency", 0.80, 0.45, 0.6),
    ),
    "tires": (
        Limit("tirePressure", 30.5, 21.0, 0.9),
        Limit("suspensionLoad", 190.0, 490.0, 0.6),
    ),
}


def _over(value: float, lim: Limit) -> float:
    """0 inside the healthy band, 1 at (or past) the critical value."""
    return min(1.0, max(0.0, (value - lim.normal) / (lim.critical - lim.normal)))


def component_stress(readings: dict[str, float]) -> dict[str, float]:
    """Stress 0–1 of each component from its sensors ("noisy OR"): one sensor at its critical
    value is enough to stress the component, several bad sensors add up without passing 1."""
    out: dict[str, float] = {}
    for comp, limits in LIMITS.items():
        ok = 1.0
        for lim in limits:
            ok *= 1.0 - lim.weight * _over(float(readings[lim.key]), lim)
        out[comp] = 1.0 - ok
    return out


def degradation(stress: dict[str, float]) -> float:
    """Overall degradation 0–1 ("noisy OR" of the components): any component alone can wear the
    van out, every component counts the same."""
    healthy = 1.0
    for s in stress.values():
        healthy *= 1.0 - s
    return 1.0 - healthy


def vector(readings: dict[str, float]) -> list[float]:
    return [float(readings[k]) for k in FEATURE_KEYS]


@dataclass(frozen=True)
class VanPrediction:
    failure_prob: float  # failure within HORIZON_DAYS
    failure: bool  # over the threshold chosen in training (best F1 on validation)
    rul_days: float
    stress: dict[str, float]
    component: str  # component with the highest stress
    health: float  # 1 - degradation, for the UI


@dataclass(frozen=True)
class VanModel:
    classifier: Any
    regressor: Any
    threshold: float
    metrics: dict[str, Any]

    def predict(self, readings: dict[str, float]) -> VanPrediction:
        x = np.array([vector(readings)])
        prob = float(self.classifier.predict_proba(x)[0][1])
        rul = max(0.0, float(self.regressor.predict(x)[0]))
        stress = component_stress(readings)
        component = max(stress, key=lambda c: stress[c])
        return VanPrediction(
            failure_prob=prob,
            failure=prob >= self.threshold,
            rul_days=rul,
            stress=stress,
            component=component,
            health=1.0 - degradation(stress),
        )


def load_van_model(path: Path | None = None) -> VanModel | None:
    # imported here: the host scripts (ml/ev_prepare.py) use this module without the app settings
    from depotrack.ml.delay import artifacts_dir

    file = path or artifacts_dir() / ARTIFACT
    if not file.exists():
        log.warning("van model %s not found, van predictive maintenance disabled", file)
        return None
    try:
        data = joblib.load(file)  # our own artifact from the repository (ml/train_ev.py)
    except Exception:
        log.exception("cannot load van model %s", file)
        return None
    if data.get("sklearn") != sklearn.__version__:
        log.warning("van model saved with scikit-learn %s: retrain", data.get("sklearn"))
        return None
    if tuple(data.get("features", ())) != FEATURE_KEYS:
        log.warning("van model has other features than the app: retrain")
        return None
    return VanModel(
        classifier=data["classifier"],
        regressor=data["regressor"],
        threshold=float(data["threshold"]),
        metrics=dict(data["metrics"]),
    )


@lru_cache
def van_model() -> VanModel | None:
    return load_van_model()
