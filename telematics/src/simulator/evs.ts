/**
 * Electric courier vans: battery, charging and condition sensors (phase 8, ADR-072).
 *
 * Every value is a pure function of (van, simulated time, seed, the van's round, repairs from the
 * app), computed when asked. The engine keeps no new state, so a day restart or a replay cannot
 * leave stale values behind, and the app can ask for past 15-minute slots to fill its history.
 *
 * - Energy: the van (110 kWh usable, a large e-van: the Košice districts are 130–210 km on the
 *   street graph) leaves full in the morning, uses ~0.22 kWh/km and ~0.1 kWh per stop (door,
 *   heating, stop-and-go) and plugs into the charger at its place in the yard when it
 *   comes back (11 kW AC, half power above 80 %).
 * - Condition: every van has its own baseline (rngFor(seed, "ev", plate)) in the healthy band of
 *   the Kaggle dataset EVIoT-PredictiveMaint, a slow wear with the days, and fault episodes of one
 *   component (battery, motor, brakes, tires) that ramp up its sensors. Three demo faults start
 *   again on every operating day (15:00) like the guaranteed scanner degradation (ADR-024), other
 *   episodes are rare, random and last until repaired (looked at for 3 days back). A repair reported by the app ends the episodes of that component that began before.
 * - Noise: each 15-minute slot has its own stream, so the same slot always gives the same reading.
 */

import { HOUR, MINUTE, addDays, localParts, operatingDay, zonedToUtc } from "../clock/time.js";
import type { CourierSchedule } from "./couriers.js";
import { rngFor } from "./rng.js";

export const COMPONENTS = ["battery", "motor", "brakes", "tires"] as const;
export type Component = (typeof COMPONENTS)[number];

export interface VanRepair {
  component: Component;
  at: number;
}

export interface VanInput {
  plate: string;
  /** charger number at the van's place in the yard (the app assigns it) */
  charger: number | null;
  repairs: VanRepair[];
}

/** Sensor names follow the dataset columns (camelCase); the app maps them to the model features. */
export interface VanReadings {
  soh: number;
  batteryVoltage: number;
  batteryCurrent: number;
  batteryTemp: number;
  chargeCycles: number;
  motorTemp: number;
  motorVibration: number;
  powerConsumption: number;
  brakePadWear: number;
  brakePressure: number;
  regenEfficiency: number;
  tirePressure: number;
  tireTemp: number;
  suspensionLoad: number;
  ambientTemp: number;
  loadWeight: number;
  routeRoughness: number;
  distanceKm: number;
}

export type VanEnergyStatus = "charging" | "charged" | "loading" | "driving" | "parked";

export interface VanTelemetry {
  plate: string;
  at: number;
  charger: number | null;
  status: VanEnergyStatus;
  plugged: boolean;
  /** state of charge 0–1 */
  soc: number;
  chargeKw: number;
  /** estimated time the battery is full (charging only) */
  fullAt: number | null;
  /** km of today's round (0 without a round) and how many of them are driven */
  routeKm: number;
  drivenKm: number;
  /** the van's next round that has not started yet (planned departure and length), if known */
  nextDepartAt: number | null;
  nextRouteKm: number;
  readings: VanReadings;
}

export const CAPACITY_KWH = 110;
export const CONSUMPTION_KWH_KM = 0.22;
export const STOP_KWH = 0.1;
export const CHARGER_KW = 11;
/** above this state of charge the charger halves its power (battery protection) */
const TAPER_SOC = 0.8;
export const SLOT_MS = 15 * MINUTE;
const DAY_MS = 24 * HOUR;
/** day 0 of the slow wear (cycles, brake pads) */
const WEAR_EPOCH = Date.UTC(2026, 0, 1);
/** episodes older than this many operating days are no longer looked at */
const EPISODE_LOOKBACK_DAYS = 3;
/** chance that a van starts a random fault episode on an operating day */
const EPISODE_CHANCE = 0.03;

interface DemoFault {
  component: Component;
  /** local time of the onset on every operating day */
  onset: string;
  rampHours: number;
}

/**
 * Demo faults of Budimír (like SIM_DEGRADED_DEVICE for the scanners, ADR-024): an overheating
 * battery module after the evening return (critical), worn brakes from the start of the operating
 * day (plan a service) and a slow puncture in the night (restrict, check the tire).
 */
export const DEMO_FAULTS: Readonly<Record<string, DemoFault>> = {
  "KE-305KR": { component: "battery", onset: "16:00", rampHours: 5 },
  "KE-302KR": { component: "brakes", onset: "15:00", rampHours: 2 },
  "KE-307KR": { component: "tires", onset: "19:00", rampHours: 10 },
};

const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));
const round = (v: number, digits: number): number => Number(v.toFixed(digits));

interface Baseline {
  soh: number;
  cycles: number;
  vibration: number;
  motorTemp: number;
  padWear: number;
  regen: number;
  tirePressure: number;
  suspension: number;
}

/** Healthy baseline of a van, inside the normal band (p25–p75) of the dataset. */
function baseline(seed: number, plate: string): Baseline {
  const rng = rngFor(seed, "ev", plate);
  return {
    soh: rng.float(0.925, 0.97),
    cycles: rng.float(120, 170),
    vibration: rng.float(0.29, 0.4),
    motorTemp: rng.float(45, 52),
    padWear: rng.float(0.14, 0.22),
    regen: rng.float(0.84, 0.9),
    tirePressure: rng.float(32, 33.5),
    suspension: rng.float(130, 170),
  };
}

interface Episode {
  component: Component;
  onset: number;
  rampMs: number;
}

/** Fault episodes that may be active at `t` (demo faults and random ones of the last days). */
function episodes(seed: number, plate: string, t: number): Episode[] {
  const out: Episode[] = [];
  const today = operatingDay(t);
  const demo = DEMO_FAULTS[plate];
  for (let k = EPISODE_LOOKBACK_DAYS; k >= 0; k--) {
    const day = addDays(today, -k);
    // always the same number of draws (Lessons learned: a conditional draw shifts the sequence)
    const rng = rngFor(seed, day, "ev-fault", plate);
    const hit = rng.next() < EPISODE_CHANCE;
    const component = COMPONENTS[rng.int(0, COMPONENTS.length - 1)] ?? "battery";
    const onset = zonedToUtc(day, "15:00") + rng.int(0, 23 * 60) * MINUTE;
    const rampMs = rng.float(6, 48) * HOUR;
    if (hit) out.push({ component, onset, rampMs });
    if (demo && k === 0) {
      // the operating day starts at 15:00: an earlier onset hour belongs to the next calendar day
      const onDay = demo.onset < "15:00" ? addDays(day, 1) : day;
      out.push({ component: demo.component, onset: zonedToUtc(onDay, demo.onset), rampMs: demo.rampHours * HOUR });
    }
  }
  return out;
}

/** Severity 0–1 of each component at `t`; a repair ends the episodes that began before it. */
export function faultSeverity(seed: number, plate: string, t: number, repairs: readonly VanRepair[]): Record<Component, number> {
  const out: Record<Component, number> = { battery: 0, motor: 0, brakes: 0, tires: 0 };
  for (const e of episodes(seed, plate, t)) {
    if (t < e.onset) continue;
    const repaired = repairs.some((r) => r.component === e.component && r.at >= e.onset && r.at <= t);
    if (repaired) continue;
    out[e.component] = Math.max(out[e.component], clamp((t - e.onset) / e.rampMs, 0, 1));
  }
  return out;
}

/** Outdoor temperature in Košice: monthly mean and a daily swing (dataset range −10…25 °C). */
export function ambientAt(t: number): number {
  const MEAN = [-2, 0, 4, 10, 15, 19, 21, 21, 16, 10, 5, 0];
  const p = localParts(t);
  const hour = p.hour + p.minute / 60;
  const swing = 5 * Math.sin(((hour - 9) / 24) * 2 * Math.PI);
  return clamp((MEAN[p.month - 1] ?? 10) + swing, -10, 25);
}

function routeKm(s: CourierSchedule): number {
  return s.legs.reduce((sum, l) => sum + l.lengthKm, 0);
}

/** energy of the round so far as a share of the battery */
function usedShare(s: CourierSchedule, km: number, t: number): number {
  const stops = s.visits.filter((v) => v.leave <= t).length;
  return (km * CONSUMPTION_KWH_KM + stops * STOP_KWH) / CAPACITY_KWH;
}

function drivenKm(s: CourierSchedule, t: number): number {
  let km = 0;
  for (let i = 0; i < s.legs.length; i++) {
    const start = s.legStart[i] ?? 0;
    const end = s.legEnd[i] ?? 0;
    const len = s.legs[i]?.lengthKm ?? 0;
    if (t >= end) km += len;
    else if (t > start && end > start) km += (len * (t - start)) / (end - start);
  }
  return km;
}

/** State of charge after charging `ms` from `soc` (full power to 80 %, then half). */
export function chargeFrom(soc: number, ms: number): { soc: number; kw: number; fullIn: number | null } {
  const h = ms / HOUR;
  const fastRate = CHARGER_KW / CAPACITY_KWH;
  const slowRate = fastRate / 2;
  const toTaper = soc < TAPER_SOC ? (TAPER_SOC - soc) / fastRate : 0;
  const totalH = toTaper + (1 - Math.max(soc, TAPER_SOC)) / slowRate;
  if (h >= totalH) return { soc: 1, kw: 0, fullIn: null };
  const now = h <= toTaper ? soc + h * fastRate : Math.max(soc, TAPER_SOC) + (h - toTaper) * slowRate;
  return { soc: Math.min(1, now), kw: now < TAPER_SOC ? CHARGER_KW : CHARGER_KW / 2, fullIn: (totalH - h) * HOUR };
}

interface Energy {
  status: VanEnergyStatus;
  soc: number;
  kw: number;
  fullAt: number | null;
  routeKm: number;
  drivenKm: number;
}

function energyAt(s: CourierSchedule | null, t: number): Energy {
  if (!s || t < s.loadStart) return { status: "charged", soc: 1, kw: 0, fullAt: null, routeKm: 0, drivenKm: 0 };
  const km = routeKm(s);
  if (t < s.depart) return { status: "loading", soc: 1, kw: 0, fullAt: null, routeKm: km, drivenKm: 0 };
  if (t < s.returnAt) {
    const driven = drivenKm(s, t);
    return { status: "driving", soc: clamp(1 - usedShare(s, driven, t), 0, 1), kw: 0, fullAt: null, routeKm: km, drivenKm: driven };
  }
  const back = clamp(1 - usedShare(s, km, s.returnAt), 0, 1);
  const c = chargeFrom(back, t - s.returnAt);
  return {
    status: c.soc >= 1 ? "charged" : "charging",
    soc: c.soc,
    kw: c.kw,
    fullAt: c.fullIn === null ? null : t + c.fullIn,
    routeKm: km,
    drivenKm: km,
  };
}

/** One reading of a van at `t`; `schedule` is its round that matters at `t` (engine.courierOf). */
export function vanTelemetryAt(seed: number, van: VanInput, schedule: CourierSchedule | null, t: number, next: CourierSchedule | null = null): VanTelemetry {
  const b = baseline(seed, van.plate);
  const sev = faultSeverity(seed, van.plate, t, van.repairs);
  const e = energyAt(schedule, t);
  const days = Math.max(0, (t - WEAR_EPOCH) / DAY_MS);
  const slot = Math.floor(t / SLOT_MS);
  const noise = rngFor(seed, "ev-noise", van.plate, slot);
  const n = (sd: number): number => noise.normal(0, sd);
  // the profile of the van's round of the day (load, roughness, power) stays until the next round
  const day = schedule ? schedule.route.date : operatingDay(t);
  const round_ = rngFor(seed, day, "ev-round", van.plate);
  const stops = schedule?.route.stops.length ?? 0;
  const loadWeight = clamp(540 + stops * 6.5 + round_.float(-40, 40), 500, 2000);
  const roughness = round_.float(0.16, 0.27);
  const power = round_.float(21, 28);
  const driving = e.status === "driving";
  const charging = e.status === "charging";
  const ambient = ambientAt(t);

  const voltage = 336 + 52 * e.soc;
  const current = driving ? -(power * 1000) / voltage : charging ? (e.kw * 1000) / voltage : 0;
  const readings: VanReadings = {
    soh: clamp(b.soh - 0.00003 * days - 0.48 * sev.battery + n(0.002), 0.4, 1),
    batteryVoltage: voltage + n(1.5),
    batteryCurrent: current + n(0.8),
    batteryTemp: clamp(26 + Math.max(0, ambient - 15) * 0.3 + (charging ? 3.5 : driving ? 2.5 : 0) + 28 * sev.battery + n(0.4), 25, 60),
    chargeCycles: b.cycles + 0.2 * days,
    motorTemp: clamp(b.motorTemp + (driving ? 6 : 0) + 42 * sev.motor + n(0.6), 40, 100),
    motorVibration: clamp(b.vibration + 1.45 * sev.motor + n(0.015), 0.2, 2),
    powerConsumption: clamp(power + 4 * sev.motor + n(0.4), 20, 80),
    brakePadWear: clamp(b.padWear + 0.0002 * days + 0.66 * sev.brakes, 0.1, 1),
    brakePressure: clamp(38 + roughness * 20 + n(1.2), 30, 90),
    regenEfficiency: clamp(b.regen - 0.4 * sev.brakes + n(0.004), 0.4, 0.95),
    tirePressure: clamp(b.tirePressure - 11 * sev.tires + n(0.08), 20, 35),
    tireTemp: clamp(27 + Math.max(0, ambient - 10) * 0.25 + (driving ? 3 : 0) + 18 * sev.tires + n(0.3), 25, 55),
    suspensionLoad: clamp(b.suspension + (loadWeight - 700) * 0.05 + 280 * sev.tires + n(2), 100, 500),
    ambientTemp: ambient,
    loadWeight,
    routeRoughness: roughness,
    distanceKm: driving ? clamp(5.5 + n(1.2), 0, 100) : 0,
  };
  const rounded = Object.fromEntries(Object.entries(readings).map(([k, v]: [string, number]) => [k, round(v, 4)])) as unknown as VanReadings;
  return {
    plate: van.plate,
    at: t,
    charger: van.charger,
    status: e.status,
    plugged: e.status === "charging" || e.status === "charged",
    soc: round(e.soc, 4),
    chargeKw: e.kw,
    fullAt: e.fullAt === null ? null : Math.round(e.fullAt),
    routeKm: round(e.routeKm, 2),
    drivenKm: round(e.drivenKm, 2),
    nextDepartAt: next && next.loadStart > t ? next.depart : null,
    nextRouteKm: next && next.loadStart > t ? round(routeKm(next), 2) : 0,
    readings: rounded,
  };
}
