import { useState } from "react";
import { useVanFleet, type Van } from "../api/maintenance";
import { ChargingYard } from "../components/maintenance/ChargingYard";
import { COMPONENT, pct0, riskTone, STATUS } from "../components/maintenance/labels";
import { ModelTab } from "../components/maintenance/ModelTab";
import { ActionCard, VanPanel } from "../components/maintenance/VanPanel";
import { Badge, Card, DataTable, EmptyState, KpiCard, PageHeader, SegmentedTabs, Spinner, type Column } from "../components/ui";
import { hhmm } from "../domain/labels";
import { useDepot } from "../hooks/useDepot";

type Tab = "yard" | "model";

/**
 * Maintenance of the electric vans (phase 8, ADR-072..075): the charging yard of the depot with
 * the predicted health of every van, the measures to approve, and the model behind them.
 */
export function MaintenancePage() {
  const { code } = useDepot();
  const fleet = useVanFleet(code);
  const [tab, setTab] = useState<Tab>("yard");
  const [selected, setSelected] = useState<string | null>(null);
  const data = fleet.data;
  const vans = data?.vans ?? [];
  const charging = vans.filter((v) => v.status === "charging").length;
  const present = vans.filter((v) => v.soc !== null && v.status !== "driving");
  const avgSoc = present.length ? present.reduce((s, v) => s + (v.soc ?? 0), 0) / present.length : null;
  const atRisk = vans.filter((v) => v.prediction?.failure).length;
  const open = vans.filter((v) => v.action && (v.action.status === "proposed" || v.action.status === "approved"));
  const toApprove = open.filter((v) => v.action?.status === "proposed").length;
  const columns: Column<Van>[] = [
    { key: "plate", header: "Dodávka", render: (v) => <span className="font-mono font-semibold">{v.plate}</span> },
    { key: "charger", header: "Nabíjačka", width: "6.5rem", hideBelow: "md", render: (v) => `N${String(v.charger)}` },
    { key: "status", header: "Stav", width: "8rem", render: (v) => <Badge tone={STATUS[v.status].tone} size="sm">{STATUS[v.status].label}</Badge> },
    { key: "soc", header: "Nabitie", width: "6rem", align: "right", render: (v) => pct0(v.soc) },
    {
      key: "risk",
      header: "Riziko 30 d",
      width: "7rem",
      align: "right",
      render: (v) => (v.prediction ? <Badge tone={riskTone(v.prediction)} size="sm">{pct0(v.prediction.failureProb)}</Badge> : "—"),
    },
    { key: "rul", header: "RUL", width: "5rem", align: "right", hideBelow: "md", render: (v) => (v.prediction ? `${String(Math.round(v.prediction.rulDays))} d` : "—") },
    { key: "comp", header: "Komponent", hideBelow: "lg", render: (v) => (v.prediction ? COMPONENT[v.prediction.component] : "—") },
    { key: "action", header: "Opatrenie", hideBelow: "md", render: (v) => v.action?.label ?? "sledovať" },
  ];

  return (
    <div className="relative space-y-5">
      <PageHeader
        title="Údržba elektrických dodávok"
        subtitle={
          data
            ? `${data.depotName} · nabíjacie parkovisko · ${data.live ? `simulovaný čas ${hhmm(data.at)}` : "telematika nedostupná, posledné uložené hodnoty"}`
            : "Prediktívna údržba z telemetrie dodávok"
        }
        actions={
          <SegmentedTabs<Tab>
            label="Pohľad"
            items={[
              { id: "yard", label: "Parkovisko" },
              { id: "model", label: "Model a dáta" },
            ]}
            active={tab}
            onChange={setTab}
          />
        }
      />
      {tab === "model" ? (
        <ModelTab />
      ) : fleet.isPending ? (
        <Spinner label="Načítavam dodávky…" className="py-20" />
      ) : fleet.isError || !data ? (
        <EmptyState title="Dodávky sa nepodarilo načítať" />
      ) : (
        <>
          {!data.modelAvailable && (
            <p className="bg-warn-100 text-warn-700 rounded-xl px-4 py-2 text-sm">Model nedostupný: predikcie sa neaktualizujú (ml/README.md).</p>
          )}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Nabíja sa" value={charging} unit={`/ ${String(vans.length)}`} tone="ok" context="11 kW AC" />
            <KpiCard label="Priemerné nabitie" value={pct0(avgSoc)} tone="info" context="dodávky v depe" />
            <KpiCard label="Porucha do 30 dní" value={atRisk} unit="dodávok" tone={atRisk ? "danger" : "ok"} context="predikcia ML" />
            <KpiCard label="Opatrenia" value={toApprove} unit="na schválenie" tone={toApprove ? "warn" : "neutral"} context={`${String(open.length - toApprove)} schválených`} />
          </div>
          <Card title="Nabíjacie parkovisko" subtitle="Obrys = riziko poruchy, stĺpec = nabitie. Kliknite na dodávku." flush>
              <div className="p-3">
                <ChargingYard vans={vans} selected={selected} onSelect={setSelected} />
              </div>
              <div className="text-ink-muted flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 text-xs">
                <span className="flex items-center gap-1.5">
                  <span className="border-ok-600 h-3 w-3 rounded-sm border-2" /> zdravá
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="border-warn-600 h-3 w-3 rounded-sm border-2" /> riziko ≥ 30 %
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="border-danger-600 h-3 w-3 rounded-sm border-2" /> predikovaná porucha
                </span>
                <span>číslo v kruhu = riziko poruchy do {data.horizonDays} dní v %</span>
              </div>
          </Card>
          <Card title="Opatrenia" subtitle="Návrhy z predikcie, schvaľuje údržbár. Najrizikovejšie prvé.">
              {open.length === 0 ? (
                <EmptyState title="Žiadne otvorené opatrenia" description="Všetky dodávky sa len sledujú." />
              ) : (
                <ul className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
                  {open
                    .sort((a, b) => (b.action?.failureProb ?? 0) - (a.action?.failureProb ?? 0))
                    .map((v) =>
                      v.action ? (
                        <li key={v.action.id}>
                          <button type="button" onClick={() => setSelected(v.plate)} className="mb-1 font-mono text-sm font-semibold hover:underline">
                            {v.plate}
                          </button>
                          <ActionCard action={v.action} compact />
                        </li>
                      ) : null,
                    )}
                </ul>
              )}
          </Card>
          <Card title="Prehľad dodávok" flush>
            <DataTable columns={columns} rows={vans} rowKey={(v) => v.plate} onRowClick={(v) => setSelected(v.plate)} />
          </Card>
        </>
      )}
      {selected && tab === "yard" && <VanPanel plate={selected} threshold={data?.threshold ?? null} onClose={() => setSelected(null)} />}
    </div>
  );
}
