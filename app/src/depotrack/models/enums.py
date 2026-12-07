"""Domain enumerations (stored as native PostgreSQL enums)."""

from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    DISPATCHER = "dispatcher"
    OPERATOR = "operator"
    SECURITY = "security"
    COURIER = "courier"
    MAINTENANCE = "maintenance"  # maintenance of the electric vans (phase 8, ADR-074)


class DepotKind(StrEnum):
    DEPOT = "depot"  # fully simulated cross-dock (Budimír)
    HUB = "hub"  # destination hub of linehaul trucks (Bratislava)


class DirectionType(StrEnum):
    LINEHAUL = "linehaul"
    TRANSIT = "transit"
    LOCAL = "local"


class WaveKind(StrEnum):
    EVENING = "evening"
    NIGHT = "night"


class DoorKind(StrEnum):
    LOADING_DOCK = "loading_dock"
    STAGING_BAY = "staging_bay"
    YARD_GATE = "yard_gate"


class DoorDrive(StrEnum):
    """How the door opens (plan-doplnky 5c): electric (button) or manual (rope)."""

    ELECTRIC = "electric"
    MANUAL = "manual"


class DockEquipment(StrEnum):
    """What bridges the door and the truck: a dock leveler (ramp) or a telescopic conveyor."""

    DOCK_LEVELER = "dock_leveler"
    TELESCOPIC_CONVEYOR = "telescopic_conveyor"
    NONE = "none"


class VehicleKind(StrEnum):
    TRUCK = "truck"
    VAN = "van"


class TripKind(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class TripStatus(StrEnum):
    PLANNED = "planned"
    EN_ROUTE = "en_route"
    AT_DOOR = "at_door"
    LOADING = "loading"
    DEPARTED = "departed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ParcelStatus(StrEnum):
    COLLECTED = "collected"
    ON_BELT = "on_belt"
    SORTED = "sorted"
    LOADED = "loaded"
    STAGED = "staged"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    FAILED_DELIVERY = "failed_delivery"
    RETURNED = "returned"


class EventSource(StrEnum):
    IOT = "iot"
    MANUAL = "manual"
    SYSTEM = "system"


class ScanResult(StrEnum):
    OK = "ok"
    WRONG_DIRECTION = "wrong_direction"
    UNIDENTIFIED = "unidentified"
    DUPLICATE = "duplicate"


class StopOutcome(StrEnum):
    DELIVERED = "delivered"
    FAILED = "failed"


class AlertKind(StrEnum):
    WRONG_DIRECTION = "wrong_direction"
    CASCADE_DELAY = "cascade_delay"
    SCANNER_DEGRADATION = "scanner_degradation"
    DEVICE_OFFLINE = "device_offline"
    OTHER = "other"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class VanComponent(StrEnum):
    """Component of an electric van the predictive maintenance watches (phase 8, ADR-073)."""

    BATTERY = "battery"
    MOTOR = "motor"
    BRAKES = "brakes"
    TIRES = "tires"


class VanActionKind(StrEnum):
    """Measure proposed from the prediction (phase 8, ADR-075)."""

    STOP = "stop"  # take out of service now, corrective repair
    NIGHT_SERVICE = "night_service"  # planned service in the night window while it charges
    RESTRICT = "restrict"  # keep running with limits (charge to 80 %, lighter load)
    MONITOR = "monitor"  # no action, watch the trend


class VanActionStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    DONE = "done"
    REJECTED = "rejected"
    OBSOLETE = "obsolete"  # the prediction changed before anybody decided
