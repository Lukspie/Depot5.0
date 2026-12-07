/**
 * Electric vans (phase 8, ADR-072): battery, charging and condition sensors for the app's
 * predictive maintenance. The app is the source of truth for the fleet and the repairs, so it
 * sends the vans (plate, charger, repairs) and gets their readings at the asked times.
 */

import type { FastifyPluginAsync } from "fastify";
import { COMPONENTS, SLOT_MS, type VanInput } from "../simulator/evs.js";
import type { Engine } from "../simulator/engine.js";
import { serviceTokenGuard } from "./guards.js";

export interface VanRoutesDeps {
  engine: Engine;
  serviceToken: string;
}

interface Body {
  vans: { plate: string; charger?: number | null; repairs?: { component: (typeof COMPONENTS)[number]; at: string }[] }[];
  times?: string[];
}

/** at most one day of 15-minute slots in one request (history backfill after a jump) */
export const MAX_TIMES = (24 * 60 * 60_000) / SLOT_MS;

export const vanRoutes: FastifyPluginAsync<VanRoutesDeps> = async (app, { engine, serviceToken }) => {
  app.post<{ Body: Body }>(
    "/internal/vans/telemetry",
    {
      preHandler: serviceTokenGuard(serviceToken),
      schema: {
        tags: ["internal"],
        summary: "Batéria, nabíjanie a senzory elektrických dodávok (volá app, prediktívna údržba)",
        body: {
          type: "object",
          required: ["vans"],
          additionalProperties: false,
          properties: {
            vans: {
              type: "array",
              maxItems: 200,
              items: {
                type: "object",
                required: ["plate"],
                additionalProperties: false,
                properties: {
                  plate: { type: "string", minLength: 1, maxLength: 16 },
                  charger: { type: ["integer", "null"], minimum: 1, maximum: 99 },
                  repairs: {
                    type: "array",
                    maxItems: 100,
                    items: {
                      type: "object",
                      required: ["component", "at"],
                      additionalProperties: false,
                      properties: {
                        component: { type: "string", enum: [...COMPONENTS] },
                        at: { type: "string", format: "date-time" },
                      },
                    },
                  },
                },
              },
            },
            times: { type: "array", maxItems: MAX_TIMES, items: { type: "string", format: "date-time" } },
          },
        },
      },
    },
    (req) => {
      const vans: VanInput[] = req.body.vans.map((v) => ({
        plate: v.plate,
        charger: v.charger ?? null,
        repairs: (v.repairs ?? []).map((r) => ({ component: r.component, at: Date.parse(r.at) })),
      }));
      const times = req.body.times?.map((t) => Date.parse(t));
      const iso = (ms: number | null): string | null => (ms === null ? null : new Date(ms).toISOString());
      return {
        slots: engine.vanTelemetry(vans, times).map((s) => ({
          at: iso(s.at),
          vans: s.vans.map((v) => ({ ...v, at: iso(v.at), fullAt: iso(v.fullAt), nextDepartAt: iso(v.nextDepartAt) })),
        })),
      };
    },
  );
  await Promise.resolve();
};
