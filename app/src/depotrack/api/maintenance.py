"""Maintenance of the electric vans (phase 8, ADR-072..075): the charging yard with the health of
every van, its history and the measures the maintenance worker approves and finishes.

The maintenance worker sees the vans of the home depot (ADR-068); the admin any depot.
"""

import time
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from depotrack.core.rbac import DbSession, require_role
from depotrack.ml.delay import model_card
from depotrack.ml.van import FEATURES, HORIZON_DAYS, LIMITS, van_model
from depotrack.models import Depot, User, Vehicle
from depotrack.models.enums import UserRole, VanActionKind, VanActionStatus
from depotrack.models.vans import VanHealthPrediction, VanMaintenanceAction
from depotrack.schemas.internal import CamelModel
from depotrack.services import telematics
from depotrack.services.depot_scope import check_depot, resolve_depot
from depotrack.services.van_decision import LABEL
from depotrack.services.van_health import (
    REPAIRS,
    FleetVan,
    fleet,
    parcels_of_next_round,
    telemetry_request,
)

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])

Maintenance = Annotated[User, Depends(require_role(UserRole.MAINTENANCE))]
HISTORY = timedelta(hours=24)
LIVE_TTL = 2.0  # seconds: the page polls, telematics is asked at most this often per depot


class PredictionOut(CamelModel):
    at: datetime
    failure_prob: float
    failure: bool
    rul_days: float
    health: float
    component: str
    stress: dict[str, float]
    recommendation: str


class ActionOut(CamelModel):
    id: int
    plate: str
    kind: str
    label: str
    component: str
    status: str
    failure_prob: float
    rul_days: float
    priority: str
    expected_cost_eur: float
    options: list[dict[str, Any]]
    reason: str
    deadline: datetime | None
    created_at: datetime
    updated_at: datetime
    decided_at: datetime | None
    done_at: datetime | None
    note: str | None


class VanOut(CamelModel):
    plate: str
    charger: int
    status: str  # charging, charged, loading, driving, parked, unknown
    plugged: bool
    soc: float | None
    charge_kw: float
    full_at: datetime | None
    route_km: float
    driven_km: float
    # the next round that has not started yet (planned departure, length)
    next_depart_at: datetime | None
    next_route_km: float
    in_service: bool  # an approved stop: the van is in the workshop
    restricted: bool  # an approved restriction is in force
    prediction: PredictionOut | None
    action: ActionOut | None


class FleetOut(CamelModel):
    depot: str
    depot_name: str
    at: datetime | None
    live: bool
    model_available: bool
    threshold: float | None
    horizon_days: int
    vans: list[VanOut]


class ReadingOut(CamelModel):
    key: str
    label: str
    unit: str
    value: float
    component: str | None
    normal: float | None  # edge of the healthy band
    critical: float | None
    stress: float | None  # 0 in the band, 1 at the critical value


class HistoryPoint(CamelModel):
    at: datetime
    status: str
    soc: float
    failure_prob: float
    rul_days: float
    health: float


class VanDetailOut(VanOut):
    depot: str
    parcels_next_round: int | None
    readings: list[ReadingOut]
    history: list[HistoryPoint]
    actions: list[ActionOut]


class DecisionIn(CamelModel):
    note: str | None = Field(default=None, max_length=500)


def _action_out(a: VanMaintenanceAction, plate: str) -> ActionOut:
    return ActionOut(
        id=a.id,
        plate=plate,
        kind=a.kind,
        label=LABEL[VanActionKind(a.kind)],
        component=a.component,
        status=a.status,
        failure_prob=a.failure_prob,
        rul_days=a.rul_days,
        priority=a.priority,
        expected_cost_eur=a.expected_cost_eur,
        options=a.options,
        reason=a.reason,
        deadline=a.deadline,
        created_at=a.created_at,
        updated_at=a.updated_at,
        decided_at=a.decided_at,
        done_at=a.done_at,
        note=a.note,
    )


def _prediction_out(p: VanHealthPrediction) -> PredictionOut:
    return PredictionOut(
        at=p.at,
        failure_prob=p.failure_prob,
        failure=p.failure,
        rul_days=p.rul_days,
        health=p.health,
        component=p.component,
        stress=p.stress,
        recommendation=p.recommendation,
    )


_live: dict[int, tuple[float, dict[str, dict[str, Any]]]] = {}


def _live_of(db: Session, depot_id: int, vans: list[FleetVan]) -> dict[str, dict[str, Any]] | None:
    """Current charging state of the depot's vans from telematics (cached LIVE_TTL s)."""
    cached = _live.get(depot_id)
    if cached and time.monotonic() - cached[0] < LIVE_TTL:
        return cached[1]
    slots = telematics.van_telemetry(telemetry_request(db, vans)) if vans else []
    if slots is None:
        return None
    by_plate = {str(v["plate"]): v for v in (slots[0]["vans"] if slots else [])}
    _live[depot_id] = (time.monotonic(), by_plate)
    return by_plate


def _latest(db: Session, vehicle_ids: list[int]) -> dict[int, VanHealthPrediction]:
    if not vehicle_ids:
        return {}
    rows = db.execute(
        select(VanHealthPrediction)
        .where(VanHealthPrediction.vehicle_id.in_(vehicle_ids))
        .distinct(VanHealthPrediction.vehicle_id)
        .order_by(VanHealthPrediction.vehicle_id, VanHealthPrediction.at.desc())
    ).scalars()
    return {p.vehicle_id: p for p in rows}


def _open_actions(db: Session, vehicle_ids: list[int]) -> dict[int, VanMaintenanceAction]:
    rows = db.execute(
        select(VanMaintenanceAction)
        .where(
            VanMaintenanceAction.vehicle_id.in_(vehicle_ids),
            VanMaintenanceAction.status.in_([VanActionStatus.PROPOSED, VanActionStatus.APPROVED]),
        )
        .order_by(VanMaintenanceAction.id)
    ).scalars()
    return {a.vehicle_id: a for a in rows}  # the newest wins


def _van_out(
    fv: FleetVan,
    live: dict[str, Any] | None,
    pred: VanHealthPrediction | None,
    action: VanMaintenanceAction | None,
) -> dict[str, Any]:
    approved = action is not None and action.status == VanActionStatus.APPROVED
    return {
        "plate": fv.vehicle.plate,
        "charger": fv.charger,
        "status": str(live["status"]) if live else (pred.status if pred else "unknown"),
        "plugged": bool(live["plugged"]) if live else False,
        "soc": float(live["soc"]) if live else (pred.soc if pred else None),
        "charge_kw": float(live["chargeKw"]) if live else 0.0,
        "full_at": datetime.fromisoformat(live["fullAt"]) if live and live.get("fullAt") else None,
        "route_km": float(live["routeKm"]) if live else 0.0,
        "driven_km": float(live["drivenKm"]) if live else 0.0,
        "next_depart_at": (
            datetime.fromisoformat(live["nextDepartAt"])
            if live and live.get("nextDepartAt")
            else None
        ),
        "next_route_km": float(live.get("nextRouteKm") or 0.0) if live else 0.0,
        "in_service": approved and action is not None and action.kind == VanActionKind.STOP,
        "restricted": approved and action is not None and action.kind == VanActionKind.RESTRICT,
        "prediction": _prediction_out(pred) if pred else None,
        "action": _action_out(action, fv.vehicle.plate) if action else None,
    }


@router.get("/vans", response_model=FleetOut, response_model_by_alias=True)
def van_fleet(
    user: Maintenance, db: DbSession, depot: Annotated[str | None, Query(max_length=8)] = None
) -> FleetOut:
    """The charging yard of a depot: every van with its charger, live charge and latest health."""
    d = resolve_depot(db, user, depot)
    vans = fleet(db, d.id)
    ids = [v.vehicle.id for v in vans]
    live = _live_of(db, d.id, vans)
    latest = _latest(db, ids)
    actions = _open_actions(db, ids)
    model = van_model()
    return FleetOut(
        depot=d.code,
        depot_name=d.name,
        at=telematics.sim_now_or_none() if live is not None else None,
        live=live is not None,
        model_available=model is not None,
        threshold=model.threshold if model else None,
        horizon_days=HORIZON_DAYS,
        vans=[
            VanOut(
                **_van_out(
                    v,
                    (live or {}).get(v.vehicle.plate),
                    latest.get(v.vehicle.id),
                    actions.get(v.vehicle.id),
                )
            )
            for v in vans
        ],
    )


def _van_of(db: Session, user: User, plate: str) -> tuple[FleetVan, Depot]:
    vehicle = db.execute(select(Vehicle).where(Vehicle.plate == plate)).scalar_one_or_none()
    if vehicle is None or vehicle.depot_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "van not found")
    check_depot(db, user, vehicle.depot_id)
    fv = next((v for v in fleet(db, vehicle.depot_id) if v.vehicle.id == vehicle.id), None)
    if fv is None:  # a truck
        raise HTTPException(status.HTTP_404_NOT_FOUND, "van not found")
    return fv, db.get_one(Depot, vehicle.depot_id)


def _readings(values: dict[str, float]) -> list[ReadingOut]:
    limits = {lim.key: (comp, lim) for comp, group in LIMITS.items() for lim in group}
    out = []
    for f in FEATURES:
        if f.key not in values:
            continue
        comp, lim = limits.get(f.key, (None, None))
        v = float(values[f.key])
        stress = None
        if lim is not None:
            stress = round(min(1.0, max(0.0, (v - lim.normal) / (lim.critical - lim.normal))), 3)
        out.append(
            ReadingOut(
                key=f.key,
                label=f.label,
                unit=f.unit,
                value=v,
                component=comp,
                normal=lim.normal if lim else None,
                critical=lim.critical if lim else None,
                stress=stress,
            )
        )
    return out


@router.get("/vans/{plate}", response_model=VanDetailOut, response_model_by_alias=True)
def van_detail(
    plate: Annotated[str, Path(max_length=16)], user: Maintenance, db: DbSession
) -> VanDetailOut:
    """One van: sensors against their limits, 24 h of history, its measures."""
    fv, depot = _van_of(db, user, plate)
    live = (_live_of(db, depot.id, fleet(db, depot.id)) or {}).get(plate)
    pred = _latest(db, [fv.vehicle.id]).get(fv.vehicle.id)
    action = _open_actions(db, [fv.vehicle.id]).get(fv.vehicle.id)
    since = (pred.at if pred else datetime.now().astimezone()) - HISTORY
    history = db.execute(
        select(VanHealthPrediction)
        .where(VanHealthPrediction.vehicle_id == fv.vehicle.id, VanHealthPrediction.at > since)
        .order_by(VanHealthPrediction.at)
    ).scalars()
    actions = db.execute(
        select(VanMaintenanceAction)
        .where(VanMaintenanceAction.vehicle_id == fv.vehicle.id)
        .order_by(VanMaintenanceAction.id.desc())
        .limit(10)
    ).scalars()
    values = live["readings"] if live else (pred.readings if pred else {})
    now = pred.at if pred else datetime.now().astimezone()
    return VanDetailOut(
        **_van_out(fv, live, pred, action),
        depot=depot.code,
        parcels_next_round=parcels_of_next_round(db, fv.vehicle.id, now),
        readings=_readings({k: float(v) for k, v in values.items()}),
        history=[
            HistoryPoint(
                at=h.at,
                status=h.status,
                soc=h.soc,
                failure_prob=h.failure_prob,
                rul_days=h.rul_days,
                health=h.health,
            )
            for h in history
        ],
        actions=[_action_out(a, plate) for a in actions],
    )


def _decide(
    db: Session,
    user: User,
    action_id: int,
    frm: VanActionStatus,
    to: VanActionStatus,
    note: str | None,
) -> ActionOut:
    # lock the row: two people deciding at once must not both win (Lessons learned, gate)
    action = db.execute(
        select(VanMaintenanceAction).where(VanMaintenanceAction.id == action_id).with_for_update()
    ).scalar_one_or_none()
    if action is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "action not found")
    vehicle = db.get_one(Vehicle, action.vehicle_id)
    check_depot(db, user, vehicle.depot_id)
    if action.status != frm:
        raise HTTPException(status.HTTP_409_CONFLICT, f"action is {action.status}, not {frm.value}")
    now = telematics.sim_now()
    action.status = to
    action.updated_at = now
    if to == VanActionStatus.DONE:
        action.done_at = now
    else:
        action.decided_at = now
        action.decided_by = user.id
    if note:
        action.note = note
    db.commit()
    return _action_out(action, vehicle.plate)


ActionId = Annotated[int, Path(ge=1)]


@router.post("/actions/{action_id}/approve", response_model=ActionOut, response_model_by_alias=True)
def approve_action(
    action_id: ActionId, user: Maintenance, db: DbSession, body: DecisionIn | None = None
) -> ActionOut:
    """Approve a proposed measure (the van goes to the workshop, gets its limits…)."""
    return _decide(
        db,
        user,
        action_id,
        VanActionStatus.PROPOSED,
        VanActionStatus.APPROVED,
        body.note if body else None,
    )


@router.post("/actions/{action_id}/reject", response_model=ActionOut, response_model_by_alias=True)
def reject_action(
    action_id: ActionId, user: Maintenance, db: DbSession, body: DecisionIn | None = None
) -> ActionOut:
    """Reject a proposed measure; the next prediction may propose it again."""
    return _decide(
        db,
        user,
        action_id,
        VanActionStatus.PROPOSED,
        VanActionStatus.REJECTED,
        body.note if body else None,
    )


@router.post("/actions/{action_id}/done", response_model=ActionOut, response_model_by_alias=True)
def finish_action(
    action_id: ActionId, user: Maintenance, db: DbSession, body: DecisionIn | None = None
) -> ActionOut:
    """An approved measure is finished. A stop or a night service is a repair: from now on the
    simulator reports the component healthy."""
    out = _decide(
        db,
        user,
        action_id,
        VanActionStatus.APPROVED,
        VanActionStatus.DONE,
        body.note if body else None,
    )
    if out.kind in {k.value for k in REPAIRS}:
        _live.clear()  # the next live reading must already include the repair
    return out


@router.get("/model")
def model_info(_: Maintenance) -> dict[str, Any]:
    """Comparison of the two algorithms and the data report (ml/train_ev.py, ml/ev_prepare.py)."""
    return {
        "available": van_model() is not None,
        "metrics": model_card("van_model"),
        "data": model_card("ev_data_report"),
    }
