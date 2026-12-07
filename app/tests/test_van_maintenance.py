"""Predictive maintenance of the electric vans (phase 8, ADR-072..075): measures, model, API."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import MakeUser, login
from depotrack.ml.van import (
    COMPONENTS,
    FEATURE_KEYS,
    component_stress,
    degradation,
    load_van_model,
    van_model,
)
from depotrack.models import Alert, Depot, Vehicle
from depotrack.models.enums import (
    AlertKind,
    UserRole,
    VanActionKind,
    VanActionStatus,
    VanComponent,
    VehicleKind,
)
from depotrack.models.vans import VanHealthPrediction, VanMaintenanceAction
from depotrack.services import telematics, van_health
from depotrack.services.van_decision import TZ, decide, next_window
from depotrack.services.van_health import score_vans, slots_to_score, telemetry_request

# 16:00 local on a weekday, before the night window
NOW = datetime(2026, 10, 23, 16, 0, tzinfo=TZ).astimezone(UTC)

HEALTHY: dict[str, float] = {
    "soh": 0.95,
    "batteryVoltage": 380.0,
    "batteryCurrent": 0.0,
    "batteryTemp": 29.0,
    "chargeCycles": 150.0,
    "motorTemp": 48.0,
    "motorVibration": 0.33,
    "powerConsumption": 24.0,
    "brakePadWear": 0.18,
    "brakePressure": 42.0,
    "regenEfficiency": 0.87,
    "tirePressure": 32.8,
    "tireTemp": 29.0,
    "suspensionLoad": 150.0,
    "ambientTemp": 12.0,
    "loadWeight": 780.0,
    "routeRoughness": 0.2,
    "distanceKm": 0.0,
}
# the demo battery fault of KE-305KR at its peak (telematics evs.ts)
SICK_BATTERY = HEALTHY | {"soh": 0.47, "batteryTemp": 57.0}


def _contract() -> dict[str, Any]:
    here = Path(__file__).resolve()
    for base in (here.parents[1], here.parents[2]):
        path = base / "contracts" / "van-telemetry.json"
        if path.exists():
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return data
    raise FileNotFoundError("contracts/van-telemetry.json")


# ---------------------------------------------------------------- contract and model


def test_features_and_components_match_the_telematics_contract() -> None:
    contract = _contract()
    assert set(FEATURE_KEYS) <= set(contract["readings"])
    assert list(COMPONENTS) == contract["components"] == [c.value for c in VanComponent]
    assert set(HEALTHY) == set(contract["readings"])


def test_stress_is_zero_in_the_healthy_band_and_names_the_component() -> None:
    assert all(v == 0 for v in component_stress(HEALTHY).values())
    assert degradation(component_stress(HEALTHY)) == 0
    sick = component_stress(SICK_BATTERY)
    assert max(sick, key=lambda c: sick[c]) == "battery"
    assert sick["motor"] == sick["brakes"] == sick["tires"] == 0
    # low is bad for the tire pressure: a flat tire raises the stress of the tires
    assert component_stress(HEALTHY | {"tirePressure": 22.0})["tires"] > 0.5


def test_the_trained_model_separates_a_healthy_and_a_failing_van() -> None:
    model = van_model()
    assert model is not None, "ml/artifacts/van_model.joblib missing: python ml/train_ev.py"
    ok = model.predict(HEALTHY)
    bad = model.predict(SICK_BATTERY)
    assert ok.failure_prob < 0.1 and not ok.failure and ok.rul_days > 150
    assert bad.failure_prob > 0.6 and bad.failure and bad.rul_days < 30
    assert bad.component == "battery" and bad.health < ok.health
    # both algorithms were compared on the same split, the original labels are at chance level
    m = model.metrics
    assert set(m["classification"]) >= {"RandomForest", "HistGradientBoosting", "baselineMajority"}
    assert set(m["regression"]) >= {"RandomForest", "HistGradientBoosting", "baselineMedian"}
    assert m["classification"][m["chosen"]["classifier"]]["f1"] > 0.6
    assert (
        m["regression"][m["chosen"]["regressor"]]["mae"] < m["regression"]["baselineMedian"]["mae"]
    )
    assert m["originalLabels"]["HistGradientBoosting"]["rocAuc"] < 0.55


def test_a_missing_van_artifact_is_not_an_error(tmp_path: Path) -> None:
    assert load_van_model(tmp_path / "nothing.joblib") is None


# ---------------------------------------------------------------- measures (ADR-075)


def test_low_risk_is_only_watched() -> None:
    d = decide(failure_prob=0.03, rul_days=250, component=VanComponent.TIRES, now=NOW, parcels=40)
    assert d.kind == VanActionKind.MONITOR and d.deadline is None


def test_a_short_repair_goes_to_the_night_window() -> None:
    d = decide(failure_prob=0.6, rul_days=20, component=VanComponent.BRAKES, now=NOW, parcels=40)
    assert d.kind == VanActionKind.NIGHT_SERVICE
    assert d.deadline is not None and d.deadline.astimezone(TZ).hour == 20
    assert "Očakávané náklady" in d.reason


def test_a_long_repair_does_not_fit_the_night_window() -> None:
    d = decide(failure_prob=0.6, rul_days=20, component=VanComponent.BATTERY, now=NOW, parcels=40)
    night = next(o for o in d.options if o.kind == VanActionKind.NIGHT_SERVICE)
    assert not night.feasible and "okno má" in night.note
    # the battery is restricted (80 %, slow charging) until a repair is planned
    assert d.kind == VanActionKind.RESTRICT


def test_safety_rule_stops_the_van_whatever_the_cost() -> None:
    for prob, rul in ((0.9, 40.0), (0.5, 2.0)):
        d = decide(
            failure_prob=prob, rul_days=rul, component=VanComponent.TIRES, now=NOW, parcels=5
        )
        assert d.kind == VanActionKind.STOP and "Bezpečnostné pravidlo" in d.reason


def test_a_battery_predicted_to_fail_is_stopped_for_fire_safety() -> None:
    d = decide(
        failure_prob=0.6,
        rul_days=20,
        component=VanComponent.BATTERY,
        now=NOW,
        parcels=40,
        failure=True,
    )
    assert d.kind == VanActionKind.STOP and "požiaru" in d.reason
    # the same risk on the brakes keeps the cost comparison
    brakes = decide(
        failure_prob=0.6,
        rul_days=20,
        component=VanComponent.BRAKES,
        now=NOW,
        parcels=40,
        failure=True,
    )
    assert brakes.kind == VanActionKind.NIGHT_SERVICE


def test_a_full_van_has_a_higher_priority_and_a_costlier_breakdown() -> None:
    few = decide(failure_prob=0.3, rul_days=60, component=VanComponent.BRAKES, now=NOW, parcels=10)
    full = decide(failure_prob=0.3, rul_days=60, component=VanComponent.BRAKES, now=NOW, parcels=90)
    assert (few.priority, full.priority) == ("low", "high")
    assert full.breakdown_eur > few.breakdown_eur
    # more parcels at stake: from watching to acting
    assert few.kind == VanActionKind.MONITOR and full.kind != VanActionKind.MONITOR


def test_the_van_must_last_until_the_night_window() -> None:
    d = decide(
        failure_prob=0.6, rul_days=0.3 + 4 / 24, component=VanComponent.BRAKES, now=NOW, parcels=40
    )
    night = next(o for o in d.options if o.kind == VanActionKind.NIGHT_SERVICE)
    assert not night.feasible


@pytest.mark.parametrize(
    ("hhmm", "starts"),
    [("16:00", "20:00"), ("21:30", "21:30"), ("03:00", "03:00"), ("06:30", "20:00")],
)
def test_next_night_window(hhmm: str, starts: str) -> None:
    h, m = (int(x) for x in hhmm.split(":"))
    now = datetime(2026, 10, 23, h, m, tzinfo=TZ)
    assert next_window(now).astimezone(TZ).strftime("%H:%M") == starts


# ---------------------------------------------------------------- job


def _vans(db: Session, plates: tuple[str, ...] = ("KE-301KR", "KE-305KR")) -> list[Vehicle]:
    bud = db.execute(select(Depot).where(Depot.code == "BUD")).scalar_one()
    vans = [
        Vehicle(
            depot_id=bud.id, plate=p, kind=VehicleKind.VAN, capacity_kg=1100, capacity_parcels=160
        )
        for p in plates
    ]
    db.add_all(vans)
    db.commit()
    return vans


class FakeTelematics:
    """/internal/vans/telemetry: KE-305KR has the hot battery until it is repaired."""

    def __init__(self) -> None:
        self.requests: list[tuple[list[dict[str, Any]], list[datetime] | None]] = []

    def __call__(
        self, vans: list[dict[str, Any]], times: list[datetime] | None = None
    ) -> list[dict[str, Any]]:
        self.requests.append((vans, times))
        slots = []
        for at in times or [NOW]:
            out = []
            for v in vans:
                repaired = any(datetime.fromisoformat(r["at"]) <= at for r in v["repairs"])
                sick = v["plate"] == "KE-305KR" and not repaired
                out.append(
                    {
                        "plate": v["plate"],
                        "charger": v["charger"],
                        "status": "charging",
                        "plugged": True,
                        "soc": 0.6,
                        "chargeKw": 11,
                        "fullAt": (at + timedelta(hours=3)).isoformat(),
                        "routeKm": 60.0,
                        "drivenKm": 60.0,
                        "nextDepartAt": (at + timedelta(hours=15)).isoformat(),
                        "nextRouteKm": 140.0,
                        "readings": SICK_BATTERY if sick else HEALTHY,
                    }
                )
            slots.append({"at": at.isoformat(), "vans": out})
        return slots


def test_job_stores_history_proposes_a_stop_and_alerts(db: Session) -> None:
    model = van_model()
    assert model is not None
    healthy, sick = _vans(db)
    fake = FakeTelematics()
    changes = score_vans(db, model, NOW, fake)
    db.commit()
    # an empty history starts 6 h back: 25 slots of 15 min per van
    _, times = fake.requests[0]
    assert times is not None and len(times) == 25 and times[-1] == NOW
    assert db.query(VanHealthPrediction).filter_by(vehicle_id=sick.id).count() == 25
    actions = list(db.execute(select(VanMaintenanceAction)).scalars())
    assert [(a.vehicle_id, a.kind, a.status) for a in actions] == [
        (sick.id, VanActionKind.STOP, VanActionStatus.PROPOSED)
    ]
    assert actions[0].component == "battery" and len(actions[0].options) == 4
    assert [c.alert.ref_id for c in changes] == ["KE-305KR"]
    assert changes[0].alert.kind == AlertKind.OTHER and "odstavenie" in changes[0].alert.message
    # the next run in the same slot has nothing to do
    assert slots_to_score(db, NOW + timedelta(minutes=5)) == []
    assert healthy.id not in {a.vehicle_id for a in actions}


def test_finished_repair_reaches_telematics_and_closes_the_alert(db: Session) -> None:
    model = van_model()
    assert model is not None
    _, sick = _vans(db)
    fake = FakeTelematics()
    score_vans(db, model, NOW, fake)
    action = db.execute(select(VanMaintenanceAction)).scalar_one()
    action.status = VanActionStatus.DONE
    action.done_at = NOW + timedelta(minutes=20)
    db.commit()
    request = telemetry_request(db, van_health.fleet(db))
    assert {
        "plate": "KE-305KR",
        "charger": 2,
        "repairs": [{"component": "battery", "at": action.done_at.isoformat()}],
    } in request
    score_vans(db, model, NOW + timedelta(minutes=30), fake)
    db.commit()
    latest = (
        db.execute(
            select(VanHealthPrediction)
            .where(VanHealthPrediction.vehicle_id == sick.id)
            .order_by(VanHealthPrediction.at.desc())
        )
        .scalars()
        .first()
    )
    assert (
        latest is not None
        and latest.recommendation == VanActionKind.MONITOR
        and latest.failure_prob < 0.2
    )
    alert = db.execute(select(Alert).where(Alert.ref_id == "KE-305KR")).scalar_one()
    assert alert.acknowledged_at is not None


def test_a_clock_jump_back_drops_the_future_history(db: Session) -> None:
    model = van_model()
    assert model is not None
    _vans(db, ("KE-301KR",))
    fake = FakeTelematics()
    score_vans(db, model, NOW, fake)
    score_vans(db, model, NOW - timedelta(hours=2), fake)
    db.commit()
    last = (
        db.execute(select(VanHealthPrediction.at).order_by(VanHealthPrediction.at.desc()))
        .scalars()
        .first()
    )
    assert last == NOW - timedelta(hours=2)


# ---------------------------------------------------------------- API


@pytest.fixture
def scored(db: Session, monkeypatch: pytest.MonkeyPatch) -> FakeTelematics:
    model = van_model()
    assert model is not None
    _vans(db)
    fake = FakeTelematics()
    score_vans(db, model, NOW, fake)
    db.commit()
    monkeypatch.setattr(telematics, "van_telemetry", fake)
    monkeypatch.setattr(telematics, "sim_now_or_none", lambda: NOW)
    monkeypatch.setattr(telematics, "sim_now", lambda: NOW + timedelta(minutes=10))
    from depotrack.api import maintenance

    maintenance._live.clear()
    return fake


@pytest.mark.usefixtures("scored")
def test_only_maintenance_and_admin_see_the_vans(client: TestClient, make_user: MakeUser) -> None:
    for name, role, code in (
        ("disp", UserRole.DISPATCHER, 403),
        ("kur", UserRole.COURIER, 403),
        ("udr", UserRole.MAINTENANCE, 200),
        ("adm", UserRole.ADMIN, 200),
    ):
        make_user(name, role)
        login(client, name)
        assert client.get("/api/maintenance/vans").status_code == code, name
    assert TestClient(client.app).get("/api/maintenance/vans").status_code == 401


@pytest.mark.usefixtures("scored")
def test_maintenance_sees_only_its_home_depot(
    client: TestClient, make_user: MakeUser, db: Session
) -> None:
    bah = db.execute(select(Depot).where(Depot.code == "BAH")).scalar_one()
    db.add(
        Vehicle(
            depot_id=bah.id,
            plate="BA-301KR",
            kind=VehicleKind.VAN,
            capacity_kg=1100,
            capacity_parcels=160,
        )
    )
    db.commit()
    make_user("udr", UserRole.MAINTENANCE)
    login(client, "udr")
    assert client.get("/api/maintenance/vans?depot=BAH").status_code == 403
    assert client.get("/api/maintenance/vans/BA-301KR").status_code == 403
    assert [v["plate"] for v in client.get("/api/maintenance/vans").json()["vans"]] == [
        "KE-301KR",
        "KE-305KR",
    ]


@pytest.mark.usefixtures("scored")
def test_fleet_and_detail(client: TestClient, make_user: MakeUser) -> None:
    make_user("udr", UserRole.MAINTENANCE)
    login(client, "udr")
    body = client.get("/api/maintenance/vans").json()
    assert body["depot"] == "BUD" and body["live"] is True and body["modelAvailable"] is True
    sick = next(v for v in body["vans"] if v["plate"] == "KE-305KR")
    assert sick["charger"] == 2 and sick["status"] == "charging" and sick["soc"] == 0.6
    assert sick["nextRouteKm"] == 140.0 and sick["nextDepartAt"].startswith("2026-10-24T05:00")
    assert sick["prediction"]["component"] == "battery" and sick["prediction"]["failure"] is True
    assert (
        sick["action"]["kind"] == "stop"
        and sick["action"]["label"] == "Okamžité odstavenie a oprava"
    )
    detail = client.get("/api/maintenance/vans/KE-305KR").json()
    assert len(detail["history"]) == 25 and detail["depot"] == "BUD"
    temp = next(r for r in detail["readings"] if r["key"] == "batteryTemp")
    assert temp["component"] == "battery" and temp["stress"] > 0.8 and temp["unit"] == "°C"
    assert client.get("/api/maintenance/vans/XX-000XX").status_code == 404
    model = client.get("/api/maintenance/model").json()
    assert model["available"] is True and "originalLabels" in model["metrics"]


@pytest.mark.usefixtures("scored")
def test_approve_then_finish_a_measure(
    client: TestClient, make_user: MakeUser, db: Session
) -> None:
    make_user("udr", UserRole.MAINTENANCE)
    login(client, "udr")
    action = db.execute(select(VanMaintenanceAction)).scalar_one()
    url = f"/api/maintenance/actions/{action.id}"
    assert client.post(f"{url}/done").status_code == 409  # not approved yet
    res = client.post(f"{url}/approve", json={"note": "náhradná KE-308KR"})
    assert res.status_code == 200 and res.json()["status"] == "approved"
    assert client.post(f"{url}/approve").status_code == 409
    van = next(
        v for v in client.get("/api/maintenance/vans").json()["vans"] if v["plate"] == "KE-305KR"
    )
    assert van["inService"] is True
    done = client.post(f"{url}/done").json()
    assert (
        done["status"] == "done"
        and done["doneAt"] is not None
        and done["note"] == "náhradná KE-308KR"
    )
    assert client.post("/api/maintenance/actions/999/approve").status_code == 404
    make_user("disp", UserRole.DISPATCHER)
    login(client, "disp")
    assert client.post(f"{url}/reject").status_code == 403


@pytest.mark.usefixtures("scored")
def test_reject_a_proposal(client: TestClient, make_user: MakeUser, db: Session) -> None:
    make_user("udr", UserRole.MAINTENANCE)
    login(client, "udr")
    action = db.execute(select(VanMaintenanceAction)).scalar_one()
    res = client.post(f"/api/maintenance/actions/{action.id}/reject", json={"note": "x" * 501})
    assert res.status_code == 422
    res = client.post(f"/api/maintenance/actions/{action.id}/reject")
    assert res.status_code == 200 and res.json()["status"] == "rejected"


def test_van_alert_belongs_to_the_van_depot(
    client: TestClient, make_user: MakeUser, db: Session
) -> None:
    model = van_model()
    assert model is not None
    _vans(db)
    score_vans(db, model, NOW, FakeTelematics())
    db.commit()
    from depotrack.services.depot_scope import alert_depots

    alert = db.execute(select(Alert)).scalar_one()
    bud = db.execute(select(Depot.id).where(Depot.code == "BUD")).scalar_one()
    assert alert_depots(db, [alert]) == {alert.id: bud}
