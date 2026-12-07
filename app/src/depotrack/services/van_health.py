"""Health of the electric vans: scoring, history, measures and alerts (phase 8, ADR-072..075).

Every 15 simulated minutes the ML job asks telematics for the sensors of every van (with the
repairs the maintenance worker finished, so a fixed van reports healthy again), runs the models,
stores one `VanHealthPrediction` per van and slot and keeps the proposed measure of each van up to
date. Slots missed while the app was down or the clock jumped are filled in (up to one day), so
the history on the maintenance page has no holes.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from depotrack.ml.van import VanModel, VanPrediction
from depotrack.models import CourierRoute, RouteStop, Vehicle
from depotrack.models.enums import (
    AlertKind,
    AlertSeverity,
    VanActionKind,
    VanActionStatus,
    VanComponent,
    VehicleKind,
)
from depotrack.models.vans import VanHealthPrediction, VanMaintenanceAction
from depotrack.services.alerts import AlertChange, resolve_alert, upsert_alert
from depotrack.services.van_decision import COMPONENT_LABEL, LABEL, Decision, decide

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Bratislava")
SLOT = timedelta(minutes=15)
MAX_BACKFILL = 96  # one day of slots
FIRST_HISTORY = timedelta(hours=6)  # an empty history starts this far back
KEEP = timedelta(days=7)
REF = "vehicle"
Fetch = Callable[[list[dict[str, Any]], list[datetime] | None], list[dict[str, Any]] | None]
OPEN = (VanActionStatus.PROPOSED, VanActionStatus.APPROVED)
# done measures that are repairs (the simulator ends the fault of the component)
REPAIRS = (VanActionKind.STOP, VanActionKind.NIGHT_SERVICE)
SEVERITY = {
    VanActionKind.STOP: 3,
    VanActionKind.NIGHT_SERVICE: 2,
    VanActionKind.RESTRICT: 1,
    VanActionKind.MONITOR: 0,
}


def floor_slot(t: datetime) -> datetime:
    return t - timedelta(minutes=t.minute % 15, seconds=t.second, microseconds=t.microsecond)


@dataclass(frozen=True)
class FleetVan:
    vehicle: Vehicle
    charger: int  # place in the depot's charging row, by plate


def fleet(db: Session, depot_id: int | None = None) -> list[FleetVan]:
    """Vans of a depot (or all) with their charger: numbered by plate within each depot."""
    q = (
        select(Vehicle)
        .where(Vehicle.kind == VehicleKind.VAN)
        .order_by(Vehicle.depot_id, Vehicle.plate)
    )
    out: list[FleetVan] = []
    count: dict[int | None, int] = {}
    for v in db.execute(q).scalars():
        count[v.depot_id] = count.get(v.depot_id, 0) + 1
        if depot_id is None or v.depot_id == depot_id:
            out.append(FleetVan(v, count[v.depot_id]))
    return out


def repairs(db: Session, vehicle_ids: list[int]) -> dict[int, list[dict[str, str]]]:
    rows = db.execute(
        select(VanMaintenanceAction).where(
            VanMaintenanceAction.vehicle_id.in_(vehicle_ids),
            VanMaintenanceAction.status == VanActionStatus.DONE,
            VanMaintenanceAction.kind.in_([k.value for k in REPAIRS]),
            VanMaintenanceAction.done_at.is_not(None),
        )
    ).scalars()
    out: dict[int, list[dict[str, str]]] = {}
    for a in rows:
        if a.done_at is not None:
            out.setdefault(a.vehicle_id, []).append(
                {"component": a.component, "at": a.done_at.isoformat()}
            )
    return out


def telemetry_request(db: Session, vans: list[FleetVan]) -> list[dict[str, Any]]:
    done = repairs(db, [v.vehicle.id for v in vans])
    return [
        {"plate": v.vehicle.plate, "charger": v.charger, "repairs": done.get(v.vehicle.id, [])}
        for v in vans
    ]


def parcels_of_next_round(db: Session, vehicle_id: int, now: datetime) -> int | None:
    """Parcels on the van's next (or running) courier round: the priority of the van."""
    today = now.astimezone(TZ).date()
    route = db.execute(
        select(CourierRoute)
        .where(
            CourierRoute.vehicle_id == vehicle_id,
            CourierRoute.date >= today,
            CourierRoute.returned_at.is_(None),
        )
        .order_by(CourierRoute.date)
        .limit(1)
    ).scalar_one_or_none()
    if route is None:
        return None
    return int(db.execute(select(func.count()).where(RouteStop.route_id == route.id)).scalar_one())


def open_action(db: Session, vehicle_id: int) -> VanMaintenanceAction | None:
    return db.execute(
        select(VanMaintenanceAction)
        .where(VanMaintenanceAction.vehicle_id == vehicle_id, VanMaintenanceAction.status.in_(OPEN))
        .order_by(VanMaintenanceAction.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _options(d: Decision) -> list[dict[str, Any]]:
    return [
        {
            "kind": o.kind.value,
            "label": LABEL[o.kind],
            "feasible": o.feasible,
            "costEur": o.cost_eur,
            "riskLeft": o.risk_left,
            "expectedEur": o.expected_eur,
            "note": o.note,
        }
        for o in d.options
    ]


def _apply(
    action: VanMaintenanceAction, d: Decision, prob: float, rul: float, now: datetime
) -> None:
    action.kind = d.kind.value
    action.component = d.component.value
    action.failure_prob = round(prob, 4)
    action.rul_days = round(rul, 1)
    action.priority = d.priority
    action.expected_cost_eur = d.expected_eur
    action.options = _options(d)
    action.reason = d.reason
    action.deadline = d.deadline
    action.updated_at = now


def update_action(
    db: Session, van: Vehicle, d: Decision, prob: float, rul: float, now: datetime
) -> list[AlertChange]:
    """Keep the van's open measure in line with the latest decision; alert on a stop."""
    action = open_action(db, van.id)
    if d.kind == VanActionKind.MONITOR:
        if action is not None and action.status == VanActionStatus.PROPOSED:
            action.status = VanActionStatus.OBSOLETE
            action.updated_at = now
    elif action is None:
        action = VanMaintenanceAction(status=VanActionStatus.PROPOSED, created_at=now)
        _apply(action, d, prob, rul, now)
        action.vehicle_id = van.id
        db.add(action)
    elif action.status == VanActionStatus.PROPOSED:
        _apply(action, d, prob, rul, now)
    elif SEVERITY[d.kind] > SEVERITY[VanActionKind(action.kind)]:
        # approved, but the van got worse: a new, more serious proposal replaces it
        action.status = VanActionStatus.OBSOLETE
        action.updated_at = now
        fresh = VanMaintenanceAction(
            status=VanActionStatus.PROPOSED, created_at=now, vehicle_id=van.id
        )
        _apply(fresh, d, prob, rul, now)
        db.add(fresh)
    if d.kind == VanActionKind.STOP:
        comp = COMPONENT_LABEL[d.component]
        return [
            upsert_alert(
                db,
                kind=AlertKind.OTHER,
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"Dodávka {van.plate}: riziko poruchy ({comp}) {prob * 100:.0f} %, "
                    "odporúčané okamžité odstavenie"
                ),
                ref_type=REF,
                ref_id=van.plate,
                at=now,
            )
        ]
    resolve_alert(db, kind=AlertKind.OTHER, ref_type=REF, ref_id=van.plate, at=now)
    return []


def slots_to_score(db: Session, now: datetime) -> list[datetime]:
    """15-minute slots not scored yet, oldest first (at most one day)."""
    last = db.execute(select(func.max(VanHealthPrediction.at))).scalar_one_or_none()
    end = floor_slot(now)
    start = floor_slot(now - FIRST_HISTORY) if last is None else last + SLOT
    start = max(start, end - SLOT * (MAX_BACKFILL - 1))
    out = []
    t = start
    while t <= end:
        out.append(t)
        t += SLOT
    return out


def score_vans(
    db: Session,
    model: VanModel,
    now: datetime,
    fetch: Fetch,
) -> list[AlertChange]:
    """Score the missing slots of all vans; `fetch(vans, times)` is telematics.van_telemetry."""
    # the clock went back (clean reset, situation): the "future" history did not happen
    db.execute(delete(VanHealthPrediction).where(VanHealthPrediction.at > floor_slot(now)))
    times = slots_to_score(db, now)
    vans = fleet(db)
    if not times or not vans:
        return []
    slots = fetch(telemetry_request(db, vans), times)
    if slots is None:
        return []
    by_plate = {v.vehicle.plate: v.vehicle for v in vans}
    changes: list[AlertChange] = []
    latest = times[-1]
    parcels = {v.vehicle.id: parcels_of_next_round(db, v.vehicle.id, now) for v in vans}
    for slot in slots:
        at = datetime.fromisoformat(str(slot["at"]))
        for t in slot["vans"]:
            van = by_plate.get(str(t["plate"]))
            if van is None:
                continue
            pred = model.predict({k: float(v) for k, v in t["readings"].items()})
            d = decide(
                failure_prob=pred.failure_prob,
                rul_days=pred.rul_days,
                component=VanComponent(pred.component),
                now=at,
                parcels=parcels[van.id],
                failure=pred.failure,
            )
            _insert(db, van.id, at, t, pred, d)
            if at == latest:
                changes += update_action(db, van, d, pred.failure_prob, pred.rul_days, at)
    db.execute(delete(VanHealthPrediction).where(VanHealthPrediction.at < now - KEEP))
    log.info("van health: %d slots x %d vans scored", len(slots), len(vans))
    return changes


def _insert(
    db: Session, vehicle_id: int, at: datetime, t: dict[str, Any], pred: VanPrediction, d: Decision
) -> None:
    exists = db.execute(
        select(VanHealthPrediction.id).where(
            VanHealthPrediction.vehicle_id == vehicle_id, VanHealthPrediction.at == at
        )
    ).scalar_one_or_none()
    if exists is not None:
        return
    db.add(
        VanHealthPrediction(
            vehicle_id=vehicle_id,
            at=at,
            status=str(t["status"]),
            soc=float(t["soc"]),
            readings={k: float(v) for k, v in t["readings"].items()},
            failure_prob=round(pred.failure_prob, 4),
            failure=pred.failure,
            rul_days=round(pred.rul_days, 1),
            health=round(pred.health, 4),
            component=pred.component,
            stress={k: round(v, 4) for k, v in pred.stress.items()},
            recommendation=d.kind.value,
        )
    )
