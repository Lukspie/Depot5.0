/** Slovak labels and tones of the van maintenance screen (phase 8). */

import type { ActionKind, ActionStatus, Component, EnergyStatus, Prediction } from "../../api/maintenance";
import type { Tone } from "../ui";

export const STATUS: Record<EnergyStatus, { label: string; tone: Tone }> = {
  charging: { label: "nabíja sa", tone: "ok" },
  charged: { label: "nabitá", tone: "info" },
  loading: { label: "nakládka", tone: "brand" },
  driving: { label: "na trase", tone: "neutral" },
  parked: { label: "zaparkovaná", tone: "neutral" },
  unknown: { label: "bez spojenia", tone: "neutral" },
};

export const COMPONENT: Record<Component, string> = {
  battery: "Batéria",
  motor: "Motor",
  brakes: "Brzdy",
  tires: "Pneumatiky a podvozok",
};

export const ACTION_TONE: Record<ActionKind, Tone> = {
  stop: "danger",
  night_service: "warn",
  restrict: "info",
  monitor: "ok",
};

export const ACTION_STATUS: Record<ActionStatus, { label: string; tone: Tone }> = {
  proposed: { label: "na schválenie", tone: "warn" },
  approved: { label: "schválené", tone: "info" },
  done: { label: "hotové", tone: "ok" },
  rejected: { label: "zamietnuté", tone: "neutral" },
  obsolete: { label: "neaktuálne", tone: "neutral" },
};

export const PRIORITY: Record<"high" | "medium" | "low", { label: string; tone: Tone }> = {
  high: { label: "vysoká priorita", tone: "danger" },
  medium: { label: "stredná priorita", tone: "warn" },
  low: { label: "nízka priorita", tone: "neutral" },
};

/** Risk colour of a van: failure predicted = danger, over 30 % = warn. */
export function riskTone(p: Prediction | null): Tone {
  if (!p) return "neutral";
  if (p.failure) return "danger";
  return p.failureProb >= 0.3 ? "warn" : "ok";
}

export const eur = (v: number): string => `${Math.round(v).toLocaleString("sk-SK")} €`;
export const pct0 = (v: number | null | undefined): string => (v === null || v === undefined ? "—" : `${String(Math.round(v * 100))} %`);
export const num = (v: number, d = 2): string => v.toLocaleString("sk-SK", { maximumFractionDigits: d });
