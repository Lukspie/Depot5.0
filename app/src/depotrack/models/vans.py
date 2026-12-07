"""Predictive maintenance of the electric vans (phase 8, ADR-072..075).

`VanHealthPrediction`: one row per van and 15-minute slot of simulated time: what telematics
reported (charging, sensors) and what the models predicted. The maintenance page draws its history
from here; the latest row of a van is its current state.

`VanMaintenanceAction`: a measure proposed from the prediction (stop, night service, restriction)
and what the maintenance worker did with it. A finished stop or service is a repair: the app sends
it to the simulator, which ends the fault of that component.

Kinds and states are short strings validated by the Python enums (no PostgreSQL enum: adding a
measure later needs no `ALTER TYPE`).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from depotrack.models.base import Base


class VanHealthPrediction(Base):
    __tablename__ = "van_health_predictions"
    __table_args__ = (UniqueConstraint("vehicle_id", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # simulated time
    status: Mapped[str] = mapped_column(String(16))  # charging, charged, loading, driving, parked
    soc: Mapped[float] = mapped_column(Float)
    readings: Mapped[dict[str, Any]] = mapped_column(JSON)
    failure_prob: Mapped[float] = mapped_column(Float)
    failure: Mapped[bool]
    rul_days: Mapped[float] = mapped_column(Float)
    health: Mapped[float] = mapped_column(Float)
    component: Mapped[str] = mapped_column(String(16))
    stress: Mapped[dict[str, Any]] = mapped_column(JSON)
    recommendation: Mapped[str] = mapped_column(String(16))


class VanMaintenanceAction(Base):
    __tablename__ = "van_maintenance_actions"
    __table_args__ = (Index("ix_van_actions_open", "vehicle_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    component: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    # the prediction that led to it, and the decision factors (ADR-075)
    failure_prob: Mapped[float] = mapped_column(Float)
    rul_days: Mapped[float] = mapped_column(Float)
    priority: Mapped[str] = mapped_column(String(8))
    expected_cost_eur: Mapped[float] = mapped_column(Float)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(Text)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # simulated time
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    repair_minutes: Mapped[int | None] = mapped_column(Integer)
