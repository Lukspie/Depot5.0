/** Maintenance of the electric vans (phase 8, ADR-072..075): charging yard, van detail, measures. */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, sendJson } from "./client";

export type Component = "battery" | "motor" | "brakes" | "tires";
export type EnergyStatus = "charging" | "charged" | "loading" | "driving" | "parked" | "unknown";
export type ActionKind = "stop" | "night_service" | "restrict" | "monitor";
export type ActionStatus = "proposed" | "approved" | "done" | "rejected" | "obsolete";

export interface Prediction {
  at: string;
  failureProb: number;
  failure: boolean;
  rulDays: number;
  health: number;
  component: Component;
  stress: Record<Component, number>;
  recommendation: ActionKind;
}

export interface ActionOption {
  kind: ActionKind;
  label: string;
  feasible: boolean;
  costEur: number;
  riskLeft: number;
  expectedEur: number;
  note: string;
}

export interface VanAction {
  id: number;
  plate: string;
  kind: ActionKind;
  label: string;
  component: Component;
  status: ActionStatus;
  failureProb: number;
  rulDays: number;
  priority: "high" | "medium" | "low";
  expectedCostEur: number;
  options: ActionOption[];
  reason: string;
  deadline: string | null;
  createdAt: string;
  updatedAt: string;
  decidedAt: string | null;
  doneAt: string | null;
  note: string | null;
}

export interface Van {
  plate: string;
  charger: number;
  status: EnergyStatus;
  plugged: boolean;
  soc: number | null;
  chargeKw: number;
  fullAt: string | null;
  routeKm: number;
  drivenKm: number;
  /** next round that has not started yet */
  nextDepartAt: string | null;
  nextRouteKm: number;
  inService: boolean;
  restricted: boolean;
  prediction: Prediction | null;
  action: VanAction | null;
}

export interface VanFleet {
  depot: string;
  depotName: string;
  at: string | null;
  live: boolean;
  modelAvailable: boolean;
  threshold: number | null;
  horizonDays: number;
  vans: Van[];
}

export interface Reading {
  key: string;
  label: string;
  unit: string;
  value: number;
  component: Component | null;
  normal: number | null;
  critical: number | null;
  stress: number | null;
}

export interface HistoryPoint {
  at: string;
  status: EnergyStatus;
  soc: number;
  failureProb: number;
  rulDays: number;
  health: number;
}

export interface VanDetail extends Van {
  depot: string;
  parcelsNextRound: number | null;
  readings: Reading[];
  history: HistoryPoint[];
  actions: VanAction[];
}

interface Algo {
  accuracy?: number;
  precision?: number;
  recall?: number;
  f1?: number;
  rocAuc?: number;
  threshold?: number;
  confusion?: { tn: number; fp: number; fn: number; tp: number };
  mae?: number;
  rmse?: number;
  r2?: number;
  maeAtRisk?: number;
  trainSeconds?: number;
  note?: string;
}

export interface VanModelInfo {
  available: boolean;
  metrics: {
    task: string;
    features: string[];
    split: { train: string; validation: string; test: string; rows: Record<string, number> };
    failureRate: number;
    classification: Record<string, Algo>;
    regression: Record<string, Algo>;
    chosen: { classifier: string; regressor: string; by: string };
    featureImportance: { feature: string; label: string; drop: number }[];
    originalLabels: Record<string, { rocAuc?: number; rulMae?: number } | number>;
  } | null;
  data: {
    source: string;
    cleaning: Record<string, unknown> & { rawRows: number; cleanRows: number; rowsWithAnyIqrOutlier: number };
    analysis: { maxAbsCorrelationSensorToTarget: Record<string, number>; anomalyModeShare?: Record<string, number> };
  } | null;
}

export function useVanFleet(depot: string | null) {
  return useQuery({
    queryKey: ["maintenance", "vans", depot],
    queryFn: () => getJson<VanFleet>(`/api/maintenance/vans${depot ? `?depot=${encodeURIComponent(depot)}` : ""}`),
    // the charge moves with the simulated clock: poll like the other live screens
    refetchInterval: 3000,
    placeholderData: keepPreviousData,
  });
}

export function useVanDetail(plate: string | null) {
  return useQuery({
    queryKey: ["maintenance", "van", plate],
    queryFn: () => getJson<VanDetail>(`/api/maintenance/vans/${encodeURIComponent(plate ?? "")}`),
    enabled: plate !== null,
    refetchInterval: 5000,
    placeholderData: keepPreviousData,
  });
}

export function useVanModel() {
  return useQuery({
    queryKey: ["maintenance", "model"],
    queryFn: () => getJson<VanModelInfo>("/api/maintenance/model"),
    staleTime: 5 * 60_000,
  });
}

export function useDecideAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, decision, note }: { id: number; decision: "approve" | "reject" | "done"; note?: string }) =>
      sendJson<VanAction>("POST", `/api/maintenance/actions/${String(id)}/${decision}`, note ? { note } : undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["maintenance"] }),
  });
}
