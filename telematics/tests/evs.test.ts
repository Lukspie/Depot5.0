import { readFileSync } from "node:fs";
import type { FastifyInstance } from "fastify";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { buildApp, registerSimulation } from "../src/app.js";
import { SimClock } from "../src/clock/clock.js";
import { addDays, HOUR, MINUTE, operatingDayStart, zonedToUtc } from "../src/clock/time.js";
import { buildCourierSchedules } from "../src/simulator/couriers.js";
import { Engine } from "../src/simulator/engine.js";
import { CHARGER_KW, CAPACITY_KWH, COMPONENTS, CONSUMPTION_KWH_KM, chargeFrom, DEMO_FAULTS, faultSeverity, STOP_KWH, vanTelemetryAt, type VanInput } from "../src/simulator/evs.js";
import { loadRoutes } from "../src/simulator/routes.js";
import { Hub } from "../src/ws/hub.js";
import { TicketVerifier } from "../src/ws/ticket.js";
import { FakeApp, makeCourierPlan, MemoryStore, SECRET, silentLog, ticket } from "./fixtures.js";

const DAY = "2026-10-23";
const NEXT = addDays(DAY, 1);
const SEED = 42;
const CONTRACT = JSON.parse(readFileSync(new URL("../../contracts/van-telemetry.json", import.meta.url), "utf-8")) as {
  readings: string[];
  components: string[];
  statuses: string[];
};
const van = (plate: string, repairs: VanInput["repairs"] = []): VanInput => ({ plate, charger: 1, repairs });

describe("electric vans: energy and condition (ADR-072)", () => {
  const schedule = buildCourierSchedules(makeCourierPlan(DAY), { seed: SEED, router: null })[0];
  if (!schedule) throw new Error("no schedule");
  const plate = schedule.route.vehiclePlate;

  it("sends the readings and components of the contract shared with the app", () => {
    const t = vanTelemetryAt(SEED, van(plate), schedule, zonedToUtc(NEXT, "10:07"));
    expect(Object.keys(t.readings)).toEqual(CONTRACT.readings);
    expect([...COMPONENTS]).toEqual(CONTRACT.components);
    const seen = new Set<string>();
    for (let at = operatingDayStart(DAY); at < operatingDayStart(NEXT); at += 15 * MINUTE) seen.add(vanTelemetryAt(SEED, van(plate), schedule, at).status);
    for (const s of seen) expect(CONTRACT.statuses).toContain(s);
  });

  it("is a pure function of van, time and seed", () => {
    const t = zonedToUtc(NEXT, "10:07");
    expect(vanTelemetryAt(SEED, van(plate), schedule, t)).toEqual(vanTelemetryAt(SEED, van(plate), schedule, t));
    expect(vanTelemetryAt(SEED + 1, van(plate), schedule, t).readings).not.toEqual(vanTelemetryAt(SEED, van(plate), schedule, t).readings);
  });

  it("leaves full, loses charge on the round, charges at its charger after the return", () => {
    const at = (t: number) => vanTelemetryAt(SEED, van(plate), schedule, t);
    expect(at(schedule.loadStart - MINUTE)).toMatchObject({ status: "charged", soc: 1, plugged: true });
    expect(at(schedule.loadStart + MINUTE)).toMatchObject({ status: "loading", soc: 1, plugged: false });
    const mid = at(Math.round((schedule.depart + schedule.returnAt) / 2));
    expect(mid.status).toBe("driving");
    expect(mid.soc).toBeLessThan(1);
    expect(mid.readings.batteryCurrent).toBeLessThan(0);
    const back = at(schedule.returnAt);
    expect(back.status).toBe("charging");
    expect(back.chargeKw).toBe(back.soc < 0.8 ? CHARGER_KW : CHARGER_KW / 2);
    expect(back.soc).toBeCloseTo(1 - (back.routeKm * CONSUMPTION_KWH_KM + schedule.visits.length * STOP_KWH) / CAPACITY_KWH, 3);
    const later = at(schedule.returnAt + HOUR);
    expect(later.soc).toBeGreaterThan(back.soc);
    expect(at(schedule.returnAt + 10 * MINUTE).readings.batteryCurrent).toBeGreaterThan(0);
    expect(at(schedule.returnAt + 12 * HOUR)).toMatchObject({ status: "charged", soc: 1, chargeKw: 0, fullAt: null });
  });

  it("reports the next round before it starts (planned departure and length)", () => {
    const before = vanTelemetryAt(SEED, van(plate), null, schedule.loadStart - HOUR, schedule);
    expect(before.nextDepartAt).toBe(schedule.depart);
    expect(before.nextRouteKm).toBeGreaterThan(0);
    expect(before.routeKm).toBe(0);
    // once loading starts it is the current round, not the next one
    const loading = vanTelemetryAt(SEED, van(plate), schedule, schedule.loadStart + MINUTE, schedule);
    expect(loading.nextDepartAt).toBeNull();
    expect(loading.routeKm).toBeGreaterThan(0);
  });

  it("charges at half power above 80 % and gives the time it is full", () => {
    const fast = chargeFrom(0.5, HOUR);
    expect(fast.kw).toBe(CHARGER_KW);
    expect(fast.soc).toBeCloseTo(0.5 + CHARGER_KW / CAPACITY_KWH, 5);
    const slow = chargeFrom(0.85, HOUR);
    expect(slow.kw).toBe(CHARGER_KW / 2);
    expect(slow.soc).toBeCloseTo(0.85 + CHARGER_KW / 2 / CAPACITY_KWH, 5);
    const left = chargeFrom(0.5, 0).fullIn ?? 0;
    expect(chargeFrom(0.5, left + 1).soc).toBe(1);
  });

  it("a healthy van stays inside the healthy band of the dataset", () => {
    const healthy = "KE-301KR";
    expect(DEMO_FAULTS[healthy]).toBeUndefined();
    for (let t = operatingDayStart(DAY); t < operatingDayStart(NEXT); t += 15 * MINUTE) {
      const r = vanTelemetryAt(SEED, van(healthy), schedule, t).readings;
      expect(r.soh).toBeGreaterThan(0.9);
      expect(r.batteryTemp).toBeLessThan(36);
      expect(r.motorVibration).toBeLessThan(0.47);
      expect(r.brakePadWear).toBeLessThan(0.3);
      expect(r.tirePressure).toBeGreaterThan(30.5);
    }
  });

  it("the demo battery fault starts again each operating day at 16:00 and a repair ends it", () => {
    const sick = "KE-305KR";
    const before = faultSeverity(SEED, sick, zonedToUtc(DAY, "15:59"), []);
    const half = faultSeverity(SEED, sick, zonedToUtc(DAY, "18:30"), []);
    const full = faultSeverity(SEED, sick, zonedToUtc(DAY, "21:30"), []);
    expect(full.battery).toBe(1);
    expect(half.battery).toBeCloseTo(0.5, 2);
    expect(before.battery).toBeLessThan(full.battery);
    const hot = vanTelemetryAt(SEED, van(sick), null, zonedToUtc(DAY, "21:30")).readings;
    expect(hot.batteryTemp).toBeGreaterThan(50);
    expect(hot.soh).toBeLessThan(0.7);
    const repaired = [{ component: "battery" as const, at: zonedToUtc(DAY, "22:00") }];
    expect(faultSeverity(SEED, sick, zonedToUtc(DAY, "22:30"), repaired).battery).toBe(0);
    // the repair does not reach back in time, and other components are not repaired
    expect(faultSeverity(SEED, sick, zonedToUtc(DAY, "21:30"), repaired).battery).toBe(1);
    expect(faultSeverity(SEED, "KE-302KR", zonedToUtc(DAY, "22:30"), repaired).brakes).toBe(1);
  });

  it("the demo puncture empties the tire over the night", () => {
    const t0 = vanTelemetryAt(SEED, van("KE-307KR"), null, zonedToUtc(DAY, "18:45")).readings.tirePressure;
    const t1 = vanTelemetryAt(SEED, van("KE-307KR"), null, zonedToUtc(NEXT, "05:00")).readings.tirePressure;
    expect(t0).toBeGreaterThan(31);
    expect(t1).toBeLessThan(23);
  });
});

describe("POST /internal/vans/telemetry", () => {
  let http: FastifyInstance;
  const SERVICE = "svc-token";

  beforeAll(async () => {
    const clock = new SimClock({ simTime: operatingDayStart(DAY), speed: 30, paused: true });
    const engine = new Engine({
      clock,
      store: new MemoryStore(),
      app: new FakeApp(),
      hub: new Hub(),
      routes: loadRoutes(),
      log: silentLog,
      realNow: () => Date.parse("2026-01-01T00:00:00Z"),
      config: {
        seed: SEED,
        envSeed: SEED,
        forceCascade: false,
        degradedDevice: null,
        degradationStartedAt: null,
        degradationHours: 6,
        externalDevices: [],
        degradedThreshold: 0.92,
      },
    });
    await engine.init();
    for (let t = clock.now() + 10 * MINUTE; t <= zonedToUtc(NEXT, "13:00"); t += 10 * MINUTE) {
      clock.set(t);
      await engine.step(t);
    }
    http = await buildApp({ logLevel: "silent", allowedOrigins: ["http://localhost:8000"], db: { ping: () => Promise.resolve(), close: () => Promise.resolve() } });
    await registerSimulation(http, { clock, engine, hub: new Hub(), verifier: new TicketVerifier(SECRET), serviceToken: SERVICE });
  });

  afterAll(async () => {
    await http.close();
  });

  const post = (body: unknown, headers: Record<string, string> = { "x-service-token": SERVICE }) =>
    http.inject({ method: "POST", url: "/internal/vans/telemetry", headers, payload: body as object });

  it("only the app (service token); a browser ticket is not enough", async () => {
    expect((await post({ vans: [] }, {})).statusCode).toBe(401);
    expect((await post({ vans: [] }, { authorization: `Bearer ${await ticket("admin")}` })).statusCode).toBe(401);
  });

  it("now: the van of a round is back and charging, a van without a round is full", async () => {
    const res = await post({ vans: [{ plate: "KE-301KR", charger: 1 }, { plate: "KE-399KR", charger: 8 }] });
    expect(res.statusCode).toBe(200);
    const [slot] = res.json<{ slots: { at: string; vans: { plate: string; status: string; soc: number; charger: number; routeKm: number; nextDepartAt: string | null; readings: Record<string, number> }[] }[] }>().slots;
    expect(slot?.at).toBe(new Date(zonedToUtc(NEXT, "13:00")).toISOString());
    const [round, idle] = slot?.vans ?? [];
    expect(round?.routeKm).toBeGreaterThan(0);
    expect(["charging", "charged"]).toContain(round?.status);
    expect(idle).toMatchObject({ plate: "KE-399KR", status: "charged", soc: 1, charger: 8 });
    expect(Object.keys(round?.readings ?? {})).toHaveLength(18);
    // 13:00: today's round is done and the next morning's round is already known (07:30 + 0–6 min)
    const next = Date.parse(round?.nextDepartAt ?? "");
    expect(next).toBeGreaterThanOrEqual(zonedToUtc(addDays(NEXT, 1), "07:30"));
    expect(next).toBeLessThanOrEqual(zonedToUtc(addDays(NEXT, 1), "07:36"));
  });

  it("past slots with repairs (history backfill)", async () => {
    const times = ["18:00", "21:30", "22:30"].map((h) => new Date(zonedToUtc(DAY, h)).toISOString());
    const repairs = [{ component: "battery", at: new Date(zonedToUtc(DAY, "22:00")).toISOString() }];
    const res = await post({ vans: [{ plate: "KE-305KR", repairs }], times });
    expect(res.statusCode).toBe(200);
    const temps = res.json<{ slots: { vans: { readings: { batteryTemp: number } }[] }[] }>().slots.map((s) => s.vans[0]?.readings.batteryTemp ?? 0);
    expect(temps[1]).toBeGreaterThan(temps[0] ?? 99);
    expect(temps[2]).toBeLessThan(36);
  });

  it("rejects unknown components and too many slots; extra fields are dropped (AJV removeAdditional)", async () => {
    expect((await post({ vans: [{ plate: "KE-301KR", repairs: [{ component: "wipers", at: new Date().toISOString() }] }] })).statusCode).toBe(400);
    expect((await post({ vans: [], times: Array.from({ length: 97 }, () => new Date().toISOString()) })).statusCode).toBe(400);
    const extra = await post({ vans: [{ plate: "KE-301KR", soc: 0.1 }] });
    expect(extra.statusCode).toBe(200);
    expect(extra.json<{ slots: { vans: { soc: number }[] }[] }>().slots[0]?.vans[0]?.soc).not.toBe(0.1);
  });
});
