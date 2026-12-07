"""Clean and analyse the EV dataset, draw the 2 charts (phase 8, ADR-072).

Input:  ml/data/EV_Predictive_Maintenance_Dataset_15min.csv
        (Kaggle "EVIoT-PredictiveMaint", datasetengineer, CC BY-NC-SA 4.0; download it by hand,
        the file is not in git)
Output: ml/data/ev_clean.csv                 cleaned rows for ml/train_ev.py
        ml/artifacts/ev_data_report.json      what the cleaning and the analysis found
        docs/ml/ev-1-korelacie.png            chart 1: sensors vs. the dataset's targets
        docs/ml/ev-2-senzory.png              chart 2: distributions, healthy band, critical value
        (both charts are copied to frontend/public/ml/ for the maintenance page)

Runs on the host (pandas, matplotlib: ml/requirements-host.txt), not in the app image:

    python ml/ev_prepare.py
"""

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
RAW = ROOT / "data" / "EV_Predictive_Maintenance_Dataset_15min.csv"
CLEAN = ROOT / "data" / "ev_clean.csv"
REPORT = ROOT / "artifacts" / "ev_data_report.json"
DOCS = REPO / "docs" / "ml"
PUBLIC = REPO / "frontend" / "public" / "ml"

TARGETS = ["Failure_Probability", "RUL", "TTF", "Component_Health_Score", "Maintenance_Type"]
# physically valid ranges (a value outside is a sensor error, the row is dropped)
VALID: dict[str, tuple[float, float]] = {
    "SoC": (0, 1),
    "SoH": (0, 1),
    "Battery_Voltage": (150, 450),
    "Battery_Current": (-400, 400),
    "Battery_Temperature": (-30, 80),
    "Charge_Cycles": (0, 5000),
    "Motor_Temperature": (-30, 150),
    "Motor_Vibration": (0, 10),
    "Motor_Torque": (0, 1000),
    "Motor_RPM": (0, 15000),
    "Power_Consumption": (0, 300),
    "Brake_Pad_Wear": (0, 1),
    "Brake_Pressure": (0, 200),
    "Reg_Brake_Efficiency": (0, 1),
    "Tire_Pressure": (10, 50),
    "Tire_Temperature": (-30, 120),
    "Suspension_Load": (0, 2000),
    "Ambient_Temperature": (-40, 50),
    "Ambient_Humidity": (0, 100),
    "Load_Weight": (0, 3500),
    "Driving_Speed": (0, 200),
    "Distance_Traveled": (0, 200),
    "Idle_Time": (0, 15),
    "Route_Roughness": (0, 1),
    "RUL": (0, 10_000),
    "TTF": (0, 10_000),
    "Component_Health_Score": (0, 1),
}

# chart ink and palette (dataviz reference instance: diverging blue <-> red, gray midpoint)
INK = "#191919"
INK_2 = "#666666"
GRID = "#e5e5e5"
BLUE = "#257de0"
ORANGE = "#eb7b2c"  # categorical slot 2
RED = "#d8433b"
MID = "#efefef"
BAND = "#cfe3f8"
SK = {
    "SoH": "Zdravie batérie (SoH)",
    "Battery_Temperature": "Teplota batérie (°C)",
    "Motor_Vibration": "Vibrácie motora (g)",
    "Brake_Pad_Wear": "Opotrebenie bŕzd",
    "Tire_Pressure": "Tlak pneumatík (psi)",
    "Charge_Cycles": "Nabíjacie cykly",
}


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, object]]:
    steps: dict[str, object] = {"rawRows": len(df), "rawColumns": df.shape[1]}
    df = df.copy()
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
    steps["badTimestamps"] = int(df["Timestamp"].isna().sum())
    df = df.dropna(subset=["Timestamp"])
    steps["missingValues"] = int(df.isna().sum().sum())
    df = df.dropna()
    steps["duplicateRows"] = int(df.duplicated().sum())
    steps["duplicateTimestamps"] = int(df["Timestamp"].duplicated().sum())
    df = df.drop_duplicates().drop_duplicates(subset=["Timestamp"])
    invalid = {c: int(((df[c] < lo) | (df[c] > hi)).sum()) for c, (lo, hi) in VALID.items()}
    steps["outOfPhysicalRange"] = {c: n for c, n in invalid.items() if n}
    mask = np.ones(len(df), dtype=bool)
    for c, (lo, hi) in VALID.items():
        mask &= df[c].between(lo, hi).to_numpy()
    df = df[mask]
    # the series ends with one lone row on 1 Jan 2025: an incomplete year, dropped
    lone = df["Timestamp"].dt.year.value_counts()
    tail_years = [int(y) for y, n in lone.items() if n < 96]
    steps["droppedIncompleteYears"] = tail_years
    df = df[~df["Timestamp"].dt.year.isin(tail_years)]
    # IQR (1.5x) per sensor would drop almost every row: each sensor has ~15 % of values in a wide
    # tail, independently of the others. The tails are the abnormal states we want to learn, so
    # they stay; only physically impossible values are errors.
    sensors = [c for c in VALID if c not in TARGETS]
    q1, q3 = df[sensors].quantile(0.25), df[sensors].quantile(0.75)
    iqr = q3 - q1
    out = (df[sensors] < q1 - 1.5 * iqr) | (df[sensors] > q3 + 1.5 * iqr)
    steps["iqrOutlierShareBySensor"] = {c: round(float(out[c].mean()), 3) for c in sensors}
    steps["rowsWithAnyIqrOutlier"] = round(float(out.any(axis=1).mean()), 3)
    steps["cleanRows"] = len(df)
    return df.sort_values("Timestamp").reset_index(drop=True), steps


def analyse(df: pd.DataFrame) -> dict[str, object]:
    sensors = [c for c in VALID if c not in TARGETS]
    num = df[sensors + TARGETS]
    corr = num.corr()
    max_abs = {t: round(float(corr.loc[sensors, t].abs().max()), 4) for t in TARGETS}
    lag1 = {c: round(float(df[c].autocorr(1)), 4) for c in ["SoC", "SoH", "Charge_Cycles", "RUL"]}
    quant = {
        c: {
            "p01": round(float(df[c].quantile(0.01)), 3),
            "p25": round(float(df[c].quantile(0.25)), 3),
            "p75": round(float(df[c].quantile(0.75)), 3),
            "p99": round(float(df[c].quantile(0.99)), 3),
        }
        for c in sensors
    }
    by_failure = df.groupby("Failure_Probability")[
        ["SoH", "Battery_Temperature", "Brake_Pad_Wear", "RUL"]
    ].mean()
    return {
        "maxAbsCorrelationSensorToTarget": max_abs,
        "lag1Autocorrelation": lag1,
        "failureRate": round(float(df["Failure_Probability"].mean()), 4),
        "maintenanceTypeCounts": {
            str(k): int(v) for k, v in df["Maintenance_Type"].value_counts().sort_index().items()
        },
        "meansByFailureLabel": json.loads(by_failure.round(3).to_json(orient="index")),
        "sensorQuantiles": quant,
        "finding": (
            "The dataset's targets do not depend on the sensors (max |r| < 0.01, lag-1 "
            "autocorrelation ~0: every row is drawn independently). Models trained on them stay at "
            "chance level (ml/train_ev.py, originalLabels). The labels are derived from the sensors "
            "instead (depotrack/ml/van.py, ADR-073)."
        ),
    }


def _style(ax: plt.Axes) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=8)


def chart_correlations(df: pd.DataFrame, out: Path) -> None:
    sensors = [
        "SoH",
        "Battery_Temperature",
        "Charge_Cycles",
        "Battery_Voltage",
        "Motor_Vibration",
        "Motor_Temperature",
        "Brake_Pad_Wear",
        "Reg_Brake_Efficiency",
        "Tire_Pressure",
        "Suspension_Load",
        "Load_Weight",
        "Route_Roughness",
        "Ambient_Temperature",
    ]
    corr = df[sensors + TARGETS].corr().loc[sensors, TARGETS]
    cmap = LinearSegmentedColormap.from_list("div", [BLUE, MID, RED])
    fig, ax = plt.subplots(figsize=(8.2, 6.4), dpi=150)
    # scale ±0.05: real dependencies would saturate it, here every cell stays near gray
    im = ax.imshow(corr.values, cmap=cmap, vmin=-0.05, vmax=0.05, aspect="auto")
    ax.set_xticks(
        range(len(TARGETS)), ["Porucha\n(0/1)", "RUL", "TTF", "Zdravie\nkomponentu", "Typ\núdržby"]
    )
    ax.set_yticks(range(len(sensors)), [s.replace("_", " ") for s in sensors])
    for i in range(len(sensors)):
        for j in range(len(TARGETS)):
            ax.text(
                j,
                i,
                f"{corr.values[i, j]:+.3f}".replace(".", ","),
                ha="center",
                va="center",
                fontsize=7.5,
                color=INK,
            )
    ax.tick_params(colors=INK_2, labelsize=8, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks(np.arange(-0.5, len(TARGETS)), minor=True)
    ax.set_yticks(np.arange(-0.5, len(sensors)), minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="minor", length=0)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("Pearsonova korelácia r (stupnica ±0,05)", color=INK_2, fontsize=8)
    cb.ax.tick_params(colors=INK_2, labelsize=7)
    cb.ax.yaxis.set_major_formatter(
        matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:+.2f}".replace(".", ","))
    )
    cb.outline.set_visible(False)
    fig.suptitle(
        "Senzory vs. cieľové premenné datasetu: žiadna závislosť",
        x=0.02,
        ha="left",
        fontsize=12,
        color=INK,
        fontweight="bold",
    )
    ax.set_title(
        f"{len(df):,} riadkov po čistení".replace(",", " ")
        + " · všetky |r| < 0,01 · preto štítky odvodzujeme zo senzorov",
        loc="left",
        fontsize=8.5,
        color=INK_2,
        pad=10,
    )
    fig.tight_layout()
    fig.savefig(out, facecolor="white")
    plt.close(fig)


def _gap(x: np.ndarray) -> float:
    """Middle of the widest empty gap between the values: the border of the anomaly mode."""
    v = np.sort(x)
    i = int(np.argmax(np.diff(v)))
    return float((v[i] + v[i + 1]) / 2)


def chart_sensors(df: pd.DataFrame, out: Path) -> dict[str, float]:
    from matplotlib.patches import Patch
    from matplotlib.ticker import FuncFormatter

    from depotrack.ml.van import LIMITS  # the same limits the labels and the app use

    key_of = {
        "SoH": "soh",
        "Battery_Temperature": "batteryTemp",
        "Charge_Cycles": "chargeCycles",
        "Motor_Vibration": "motorVibration",
        "Brake_Pad_Wear": "brakePadWear",
        "Tire_Pressure": "tirePressure",
    }
    limits = {lim.key: lim for group in LIMITS.values() for lim in group}
    shares: dict[str, float] = {}
    fig, axes = plt.subplots(2, 3, figsize=(10.5, 6.0), dpi=150)
    thousands = FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", " "))
    for ax, (col, key) in zip(axes.flat, key_of.items(), strict=True):
        lim = limits[key]
        x = df[col].to_numpy()
        border = _gap(x)
        high_bad = lim.critical > lim.normal
        anomal = x > border if high_bad else x < border
        shares[col] = round(float(anomal.mean()), 4)
        bins = np.linspace(float(x.min()), float(x.max()), 61)
        ax.hist(x[~anomal], bins=bins, color=BLUE, edgecolor="white", linewidth=0.4)
        ax.hist(x[anomal], bins=bins, color=ORANGE, edgecolor="white", linewidth=0.4)
        ax.axvline(lim.normal, color=INK_2, linewidth=0.9)
        ax.axvline(lim.critical, color=INK, linestyle=(0, (3, 2)), linewidth=1)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(thousands)
        ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
        ax.set_ylim(top=ax.get_ylim()[1] * 4)  # room for the share above the bars
        ax.set_title(SK[col], loc="left", fontsize=9.5, color=INK, fontweight="bold")
        ax.text(
            0.5,
            0.97,
            f"anomálny režim {anomal.mean() * 100:.1f} %".replace(".", ","),
            transform=ax.transAxes,
            ha="center",
            va="top",
            fontsize=8,
            color=INK_2,
        )
        _style(ax)
        ax.yaxis.grid(True, color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
    for ax in axes[:, 0]:
        ax.set_ylabel("počet riadkov (log)", fontsize=8, color=INK_2)
    fig.suptitle(
        "Rozdelenie senzorov: bežná prevádzka a oddelený anomálny režim",
        x=0.01,
        ha="left",
        fontsize=12,
        color=INK,
        fontweight="bold",
    )
    fig.text(
        0.01,
        0.875,
        "Plná sivá čiara = hranica zdravého pásma (p75 / p25), čiarkovaná = kritická hodnota (p99 / p01).\n"
        "IQR by vyhodilo 98 % riadkov, anomálie preto ostávajú: sú to stavy, ktoré sa model učí.",
        fontsize=8.5,
        color=INK_2,
    )
    fig.legend(
        handles=[
            Patch(color=BLUE, label="bežná prevádzka"),
            Patch(color=ORANGE, label="anomálny režim"),
        ],
        loc="upper right",
        bbox_to_anchor=(0.995, 0.995),
        ncol=2,
        frameon=False,
        fontsize=8.5,
        labelcolor=INK,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    return shares


def main() -> None:
    if not RAW.exists():
        sys.exit(
            f"missing {RAW}: download EV_Predictive_Maintenance_Dataset_15min.csv from Kaggle "
            "(datasetengineer/eviot-predictivemaint-dataset) into ml/data/"
        )
    sys.path.insert(0, str(REPO / "app" / "src"))
    raw = pd.read_csv(RAW)
    df, steps = clean(raw)
    report: dict[str, Any] = {
        "source": "Kaggle datasetengineer/eviot-predictivemaint-dataset (CC BY-NC-SA 4.0)",
        "cleaning": steps,
        "analysis": analyse(df),
    }
    df.to_csv(CLEAN, index=False)
    DOCS.mkdir(parents=True, exist_ok=True)
    PUBLIC.mkdir(parents=True, exist_ok=True)
    chart_correlations(df, DOCS / "ev-1-korelacie.png")
    report["analysis"]["anomalyModeShare"] = chart_sensors(df, DOCS / "ev-2-senzory.png")
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name in ("ev-1-korelacie.png", "ev-2-senzory.png"):
        shutil.copyfile(DOCS / name, PUBLIC / name)
    print(
        json.dumps(
            {
                "cleaning": {k: v for k, v in steps.items() if k != "iqrOutlierShareBySensor"},
                "maxAbsCorrelation": report["analysis"]["maxAbsCorrelationSensorToTarget"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
