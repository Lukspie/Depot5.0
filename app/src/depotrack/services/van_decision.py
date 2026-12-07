"""Which measure to take for an electric van from its prediction (phase 8, ADR-075).

Four measures, compared by the expected cost over the prediction horizon (30 days):

- stop (out of service, repair now): repair + substitute van for the days of the repair; no risk
  left,
- night service (20:00–06:00, while it charges): repair; the risk until the window starts. Only if
  the repair fits the window and the van lasts until then,
- restrict (charge to 80 %, lighter load, shorter district): the daily cost of the limits for a
  week; a part of the risk is left, by component,
- monitor: nothing; all the risk is left.

Factors:
- **risk**: probability of a failure within 30 days (classifier) and the remaining useful life,
- **cost**: repair of the component, breakdown on the road (tow, unplanned repair, parcels not
  delivered), substitute van,
- **time**: does the repair fit the night window, does the van last until it,
- **priority**: parcels on the van's next round (a breakdown of a full van costs more).

Safety first: a failure probability of 85 % or more, under 3 days of life, or a battery predicted
to fail (it may overheat on the charger) means stop, whatever the costs say. The numbers are
assumptions for the prototype, written here and in ADR-075.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from depotrack.ml.van import HORIZON_DAYS
from depotrack.models.enums import VanActionKind, VanComponent

TZ = ZoneInfo("Europe/Bratislava")

# --- assumptions (EUR, hours)
REPAIR_EUR = {
    VanComponent.BATTERY: 900.0,  # module swap and balancing
    VanComponent.MOTOR: 650.0,  # bearings, mounts
    VanComponent.BRAKES: 280.0,  # pads, discs
    VanComponent.TIRES: 120.0,  # repair or new tire
}
REPAIR_HOURS = {
    VanComponent.BATTERY: 30.0,
    VanComponent.MOTOR: 20.0,
    VanComponent.BRAKES: 3.0,
    VanComponent.TIRES: 1.0,
}
TOW_EUR = 250.0
UNPLANNED_FACTOR = 1.6  # a repair after a breakdown costs more (follow-up damage, overtime)
SUBSTITUTE_VAN_EUR_DAY = 150.0
PARCEL_PENALTY_EUR = 4.0  # second delivery attempt, customer compensation
UNDELIVERED_SHARE = 0.5  # a breakdown happens on average in the middle of the round
RESTRICT_EUR_DAY = 30.0
RESTRICT_DAYS = 7
# share of the risk left with the restriction, by component
RESTRICT_LEFT = {
    VanComponent.BATTERY: 0.5,  # 80 % and slow charging: less heat in the cells
    VanComponent.TIRES: 0.4,  # pressure checked at every charge, lighter load
    VanComponent.BRAKES: 0.65,  # lower speed, lighter load
    VanComponent.MOTOR: 0.7,
}
RESTRICT_TEXT = {
    VanComponent.BATTERY: "nabíjať len do 80 % a pomalým nabíjaním, kratší rajón",
    VanComponent.TIRES: "kontrola a dohustenie pri každom nabíjaní, ľahší náklad",
    VanComponent.BRAKES: "nižšia rýchlosť a ľahší náklad",
    VanComponent.MOTOR: "ľahší náklad, bez diaľničných úsekov",
}
NIGHT_FROM = time(20, 0)
NIGHT_HOURS = 10.0
STOP_PROB = 0.85
STOP_RUL_DAYS = 3.0
DEFAULT_PARCELS = 40

LABEL = {
    VanActionKind.STOP: "Okamžité odstavenie a oprava",
    VanActionKind.NIGHT_SERVICE: "Servis v nočnom okne",
    VanActionKind.RESTRICT: "Prevádzka s obmedzením",
    VanActionKind.MONITOR: "Sledovať",
}
COMPONENT_LABEL = {
    VanComponent.BATTERY: "batéria",
    VanComponent.MOTOR: "motor",
    VanComponent.BRAKES: "brzdy",
    VanComponent.TIRES: "pneumatiky",
}


@dataclass(frozen=True)
class Option:
    kind: VanActionKind
    feasible: bool
    cost_eur: float  # what the measure itself costs
    risk_left: float  # probability of a breakdown that remains
    expected_eur: float  # cost + risk_left * breakdown
    note: str


@dataclass(frozen=True)
class Decision:
    kind: VanActionKind
    component: VanComponent
    priority: str  # high / medium / low (parcels on the round)
    expected_eur: float
    breakdown_eur: float
    deadline: datetime | None
    reason: str
    options: list[Option] = field(default_factory=list)


def priority_of(parcels: int) -> str:
    return "high" if parcels >= 60 else "medium" if parcels >= 30 else "low"


def next_window(now: datetime) -> datetime:
    """Start of the night service window (now, if we are inside it)."""
    local = now.astimezone(TZ)
    start = datetime.combine(local.date(), NIGHT_FROM, TZ)
    if local < start - timedelta(hours=24 - NIGHT_HOURS):  # before 06:00: still last night's window
        return now
    return now if local >= start else start


def breakdown_cost(component: VanComponent, parcels: int) -> float:
    return (
        TOW_EUR
        + UNPLANNED_FACTOR * REPAIR_EUR[component]
        + PARCEL_PENALTY_EUR * parcels * UNDELIVERED_SHARE
        + SUBSTITUTE_VAN_EUR_DAY
    )


def _eur(v: float) -> str:
    return f"{v:,.0f} €".replace(",", " ")


def decide(
    *,
    failure_prob: float,
    rul_days: float,
    component: VanComponent,
    now: datetime,
    parcels: int | None,
    failure: bool = False,
) -> Decision:
    """The measure with the lowest expected cost, safety rules first."""
    parcels = DEFAULT_PARCELS if parcels is None else parcels
    p = min(max(failure_prob, 0.0), 1.0)
    breakdown = breakdown_cost(component, parcels)
    repair = REPAIR_EUR[component]
    hours = REPAIR_HOURS[component]
    # probability of failing within h hours, from the 30-day probability (constant hazard)
    daily = 1.0 - (1.0 - min(p, 0.999)) ** (1.0 / HORIZON_DAYS)

    def risk_within(h: float) -> float:
        return float(1.0 - (1.0 - daily) ** (max(h, 0.0) / 24.0))

    window = next_window(now)
    wait_h = (window - now).total_seconds() / 3600
    fits_window = hours <= NIGHT_HOURS
    lasts = rul_days * 24 > wait_h + 12  # a margin of half a day on the life estimate
    stop_days = math.ceil(hours / 24)

    def opt(kind: VanActionKind, feasible: bool, cost: float, left: float, note: str) -> Option:
        return Option(
            kind, feasible, round(cost, 2), round(left, 4), round(cost + left * breakdown, 2), note
        )

    options = [
        opt(
            VanActionKind.STOP,
            True,
            repair + stop_days * SUBSTITUTE_VAN_EUR_DAY,
            0.0,
            f"oprava {_eur(repair)} + náhradná dodávka {stop_days} d",
        ),
        opt(
            VanActionKind.NIGHT_SERVICE,
            fits_window and lasts,
            repair,
            risk_within(wait_h),
            (
                f"oprava trvá {hours:.0f} h, do okna {wait_h:.0f} h"
                if fits_window and lasts
                else f"oprava trvá {hours:.0f} h, okno má {NIGHT_HOURS:.0f} h"
                if not fits_window
                else f"životnosť {rul_days:.0f} d nevydrží do okna"
            ),
        ),
        opt(
            VanActionKind.RESTRICT,
            True,
            RESTRICT_EUR_DAY * RESTRICT_DAYS,
            p * RESTRICT_LEFT[component],
            RESTRICT_TEXT[component],
        ),
        opt(VanActionKind.MONITOR, True, 0.0, p, "bez zásahu, celé riziko ostáva"),
    ]
    feasible = [o for o in options if o.feasible]
    # a battery predicted to fail may overheat on the charger (fire): never keep it in service
    battery_fire = failure and component == VanComponent.BATTERY
    forced = p >= STOP_PROB or rul_days < STOP_RUL_DAYS or battery_fire
    best = options[0] if forced else min(feasible, key=lambda o: (o.expected_eur, o.cost_eur))
    comp = COMPONENT_LABEL[component]
    risk = (
        f"riziko poruchy do {HORIZON_DAYS} dní {p * 100:.0f} %, "
        f"zostávajúca životnosť ~{rul_days:.0f} d"
    )
    if battery_fire and p < STOP_PROB and rul_days >= STOP_RUL_DAYS:
        why = (
            f"Bezpečnostné pravidlo: {risk}. Batéria s predikovanou poruchou sa môže prehriať "
            f"pri nabíjaní (riziko požiaru v depe) a jej oprava sa do noci nezmestí, preto "
            f"odstaviť a nenabíjať."
        )
    elif forced:
        why = (
            f"Bezpečnostné pravidlo: {risk}. Porucha na trase ({comp}) by stála ~{_eur(breakdown)} "
            f"a ohrozila by vodiča, preto odstaviť bez ohľadu na náklady."
        )
    else:
        others = ", ".join(
            f"{LABEL[o.kind].lower()} {_eur(o.expected_eur)}" for o in feasible if o is not best
        )
        why = (
            f"{risk.capitalize()}, komponent {comp}. Očakávané náklady {_eur(best.expected_eur)} "
            f"sú najnižšie (ďalšie: {others}). Porucha na trase by stála ~{_eur(breakdown)} "
            f"pri {parcels} balíkoch."
        )
    deadline = {
        VanActionKind.STOP: now,
        VanActionKind.NIGHT_SERVICE: window,
        VanActionKind.RESTRICT: now + timedelta(hours=12),
        VanActionKind.MONITOR: None,
    }[best.kind]
    return Decision(
        kind=best.kind,
        component=component,
        priority=priority_of(parcels),
        expected_eur=best.expected_eur,
        breakdown_eur=round(breakdown, 2),
        deadline=deadline,
        reason=why,
        options=options,
    )
