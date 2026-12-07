import { BatteryCharging, Check, Wrench, X } from "lucide-react";
import { useState } from "react";
import { useDecideAction, useVanDetail, type HistoryPoint, type Reading, type VanAction, type VanDetail } from "../../api/maintenance";
import { hhmm } from "../../domain/labels";
import { Badge, Button, EmptyState, KeyValue, SidePanel, Spinner, type Tone } from "../ui";
import { ACTION_STATUS, ACTION_TONE, COMPONENT, eur, num, pct0, PRIORITY, riskTone, STATUS } from "./labels";

const W = 360;
const H = 96;

/** 24 h of one van: failure risk (line) and state of charge (area), one shared 0–100 % axis. */
function HistoryChart({ points, threshold }: { points: HistoryPoint[]; threshold: number | null }) {
  const [hover, setHover] = useState<number | null>(null);
  if (points.length < 2) return <p className="text-ink-muted text-sm">História sa zbiera po 15 minútach simulovaného času.</p>;
  const x = (i: number) => 4 + (i / (points.length - 1)) * (W - 8);
  const y = (v: number) => 6 + (1 - v) * (H - 18);
  const risk = points.map((p, i) => `${x(i).toFixed(1)},${y(p.failureProb).toFixed(1)}`).join(" ");
  const soc = points.map((p, i) => `${x(i).toFixed(1)},${y(p.soc).toFixed(1)}`).join(" ");
  const h = hover === null ? null : points[hover];
  return (
    <figure>
      <div className="text-ink-muted mb-1 flex items-center gap-4 text-xs">
        <span className="flex items-center gap-1.5">
          <span className="bg-danger-600 h-0.5 w-4" /> riziko poruchy
        </span>
        <span className="flex items-center gap-1.5">
          <span className="bg-info-600/25 h-2.5 w-4 rounded-sm" /> nabitie
        </span>
        {threshold !== null && (
          <span className="flex items-center gap-1.5">
            <span className="border-ink-faint w-4 border-t border-dashed" /> prah {pct0(threshold)}
          </span>
        )}
      </div>
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        className="h-auto w-full touch-none"
        role="img"
        aria-label="Vývoj rizika poruchy a nabitia za 24 hodín"
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          const i = Math.round(((e.clientX - r.left) / r.width) * (points.length - 1));
          setHover(Math.max(0, Math.min(points.length - 1, i)));
        }}
        onPointerLeave={() => setHover(null)}
      >
        {[0, 0.5, 1].map((g) => (
          <line key={g} x1={0} x2={W} y1={y(g)} y2={y(g)} stroke="var(--color-line-soft)" />
        ))}
        <polygon points={`${x(0).toFixed(1)},${y(0).toFixed(1)} ${soc} ${x(points.length - 1).toFixed(1)},${y(0).toFixed(1)}`} fill="var(--color-info-600)" opacity={0.18} />
        {threshold !== null && <line x1={0} x2={W} y1={y(threshold)} y2={y(threshold)} stroke="var(--color-ink-faint)" strokeDasharray="4 4" />}
        <polyline points={risk} fill="none" stroke="var(--color-danger-600)" strokeWidth={2} strokeLinejoin="round" />
        {h && hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={0} y2={H - 12} stroke="var(--color-ink-faint)" />
            <circle cx={x(hover)} cy={y(h.failureProb)} r={4} fill="var(--color-danger-600)" stroke="var(--color-surface)" strokeWidth={2} />
          </g>
        )}
        <text x={2} y={H - 1} className="fill-[var(--color-ink-faint)] text-[9px]">
          {hhmm(points[0]?.at)}
        </text>
        <text x={W - 2} y={H - 1} textAnchor="end" className="fill-[var(--color-ink-faint)] text-[9px]">
          {hhmm(points[points.length - 1]?.at)}
        </text>
      </svg>
      <figcaption className="text-ink-muted h-4 text-xs tabular-nums">
        {h ? `${hhmm(h.at)} · riziko ${pct0(h.failureProb)} · životnosť ${num(h.rulDays, 0)} d · nabitie ${pct0(h.soc)} · ${STATUS[h.status].label}` : "Prejdite myšou po grafe."}
      </figcaption>
    </figure>
  );
}

function stressTone(s: number | null): Tone {
  if (s === null || s === 0) return "ok";
  return s >= 0.6 ? "danger" : "warn";
}

/** Sensors of one component against their healthy band and critical value. */
function Readings({ readings }: { readings: Reading[] }) {
  const watched = readings.filter((r) => r.component !== null);
  const other = readings.filter((r) => r.component === null);
  const groups = (["battery", "motor", "brakes", "tires"] as const).map((c) => ({ c, rows: watched.filter((r) => r.component === c) }));
  return (
    <div className="space-y-4">
      {groups.map(({ c, rows }) => (
        <section key={c}>
          <h4 className="text-ink-muted mb-1 text-xs font-semibold tracking-wide uppercase">{COMPONENT[c]}</h4>
          <ul className="space-y-1.5">
            {rows.map((r) => {
              const tone = stressTone(r.stress);
              return (
                <li key={r.key} className="grid grid-cols-[1fr_auto] items-center gap-x-3 text-sm">
                  <span className="truncate">{r.label}</span>
                  <span className="font-medium tabular-nums">
                    {num(r.value)} {r.unit}
                  </span>
                  <span className="bg-track col-span-2 mt-0.5 h-1.5 overflow-hidden rounded-full" title={`zdravé po ${num(r.normal ?? 0)}, kritické ${num(r.critical ?? 0)}`}>
                    <span className="block h-full rounded-full" style={{ width: `${String(Math.max(4, (r.stress ?? 0) * 100))}%`, background: `var(--color-${tone}-600)` }} />
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      <details className="text-sm">
        <summary className="text-ink-muted cursor-pointer text-xs font-semibold tracking-wide uppercase">Ďalšie príznaky modelu ({other.length})</summary>
        <KeyValue rows={other.map((r) => [r.label, `${num(r.value)} ${r.unit}`])} />
      </details>
    </div>
  );
}

/** The van's measure: why, what the alternatives cost, and the decision buttons. */
export function ActionCard({ action, compact = false }: { action: VanAction; compact?: boolean }) {
  const decide = useDecideAction();
  const [note, setNote] = useState("");
  const st = ACTION_STATUS[action.status];
  const open = action.status === "proposed" || action.status === "approved";
  return (
    <div className="border-line rounded-xl border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={ACTION_TONE[action.kind]}>{action.label}</Badge>
        <Badge tone={st.tone} size="sm">
          {st.label}
        </Badge>
        <Badge tone={PRIORITY[action.priority].tone} size="sm">
          {PRIORITY[action.priority].label}
        </Badge>
      </div>
      <p className="text-ink-soft mt-2 text-sm">{action.reason}</p>
      {action.deadline && open && <p className="text-ink-muted mt-1 text-xs">Termín: {hhmm(action.deadline)} (simulovaný čas)</p>}
      {!compact && (
        <table className="mt-3 w-full text-xs">
          <caption className="text-ink-muted mb-1 text-left">Porovnanie opatrení (očakávané náklady na 30 dní)</caption>
          <thead className="text-ink-muted">
            <tr>
              <th className="py-1 text-left font-medium">Opatrenie</th>
              <th className="py-1 text-right font-medium">Cena</th>
              <th className="py-1 text-right font-medium">Zvyšné riziko</th>
              <th className="py-1 text-right font-medium">Očakávané</th>
            </tr>
          </thead>
          <tbody>
            {action.options.map((o) => (
              <tr key={o.kind} className={`border-line border-t ${o.kind === action.kind ? "font-semibold" : ""} ${o.feasible ? "" : "text-ink-faint line-through"}`} title={o.note}>
                <td className="py-1">{o.label}</td>
                <td className="py-1 text-right tabular-nums">{eur(o.costEur)}</td>
                <td className="py-1 text-right tabular-nums">{pct0(o.riskLeft)}</td>
                <td className="py-1 text-right tabular-nums">{eur(o.expectedEur)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {action.note && <p className="text-ink-muted mt-2 text-xs">Poznámka: {action.note}</p>}
      {open && (
        <div className="mt-3 space-y-2">
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={500}
            placeholder="Poznámka (nepovinné)"
            aria-label={`Poznámka k opatreniu ${action.plate}`}
            className="border-line bg-surface focus:border-brand-500 focus:ring-brand-100 w-full rounded-lg border px-3 py-1.5 text-sm outline-none focus:ring-4"
          />
          <div className="flex flex-wrap gap-2">
            {action.status === "proposed" ? (
              <>
                <Button size="sm" icon={<Check size={14} />} disabled={decide.isPending} onClick={() => decide.mutate({ id: action.id, decision: "approve", note })}>
                  Schváliť
                </Button>
                <Button size="sm" variant="secondary" icon={<X size={14} />} disabled={decide.isPending} onClick={() => decide.mutate({ id: action.id, decision: "reject", note })}>
                  Zamietnuť
                </Button>
              </>
            ) : (
              <Button size="sm" icon={<Wrench size={14} />} disabled={decide.isPending} onClick={() => decide.mutate({ id: action.id, decision: "done", note })}>
                {action.kind === "restrict" ? "Obmedzenie ukončené" : "Oprava hotová"}
              </Button>
            )}
          </div>
          {decide.isError && <p className="text-danger-700 text-xs">Rozhodnutie sa nepodarilo uložiť (opatrenie sa medzitým zmenilo?).</p>}
        </div>
      )}
    </div>
  );
}

const TZ = "Europe/Bratislava";
const localDay = (iso: string) => new Date(iso).toLocaleDateString("sk-SK", { timeZone: TZ });

/** The van's current courier round: under way, loading, finished, or none today. */
function routeLabel(d: VanDetail): string {
  if (d.routeKm <= 0) return d.nextDepartAt ? "momentálne žiadny" : "okruh nie je priradený";
  const km = `${num(d.routeKm, 0)} km`;
  if (d.status === "driving") return `${num(d.drivenKm, 0)} / ${km}`;
  if (d.status === "loading") return `nakládka · ${km}`;
  return `dokončený · ${km}`;
}

/** The next round that has not started yet: departure (simulated time) and length. */
function nextRouteLabel(d: VanDetail): string {
  if (!d.nextDepartAt) return "zatiaľ nie je naplánovaný";
  const ref = d.prediction?.at ?? d.nextDepartAt;
  const day = localDay(d.nextDepartAt) === localDay(ref) ? "dnes" : "zajtra";
  return `${day} o ${hhmm(d.nextDepartAt)} · ${num(d.nextRouteKm, 0)} km`;
}

export function VanPanel({ plate, threshold, onClose }: { plate: string; threshold: number | null; onClose: () => void }) {
  const q = useVanDetail(plate);
  const d = q.data;
  const p = d?.prediction ?? null;
  const st = d ? STATUS[d.status] : null;
  return (
    <SidePanel
      open
      onClose={onClose}
      eyebrow={d ? `Dodávka · nabíjačka N${String(d.charger)}` : "Dodávka"}
      title={plate}
      subtitle={d ? `${d.depot}${d.parcelsNextRound !== null ? ` · ${String(d.parcelsNextRound)} balíkov na ďalšom okruhu` : ""}` : undefined}
      icon={<BatteryCharging size={22} />}
      inset="md:top-4 md:right-4 md:max-h-[calc(100%-2rem)] md:w-[28rem]"
    >
      {q.isPending ? (
        <Spinner className="py-8" />
      ) : !d ? (
        <EmptyState title="Dodávku sa nepodarilo načítať" />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2">
            {st && <Badge tone={st.tone}>{st.label}</Badge>}
            {p && <Badge tone={riskTone(p)}>{p.failure ? "porucha do 30 dní predikovaná" : `riziko ${pct0(p.failureProb)}`}</Badge>}
            {d.inService && <Badge tone="danger">v servise</Badge>}
            {d.restricted && <Badge tone="info">prevádzka s obmedzením</Badge>}
          </div>
          <KeyValue
            rows={[
              ["Nabitie", d.soc === null ? "—" : `${pct0(d.soc)}${d.status === "charging" ? ` · ${String(d.chargeKw)} kW` : ""}`],
              ["Plne nabitá o", d.fullAt ? hhmm(d.fullAt) : d.status === "charged" ? "nabitá" : "—"],
              ["Okruh", routeLabel(d)],
              ["Ďalší okruh", nextRouteLabel(d)],
              ["Riziko poruchy do 30 dní", p ? pct0(p.failureProb) : "—"],
              ["Zostávajúca životnosť (RUL)", p ? `${num(p.rulDays, 0)} dní` : "—"],
              ["Zdravie (z odchýlok senzorov)", p ? pct0(p.health) : "—"],
              ["Najslabší komponent", p ? COMPONENT[p.component] : "—"],
              ["Predikcia z", p ? hhmm(p.at) : "—"],
            ]}
          />
          <section>
            <h3 className="mb-2 text-sm font-semibold">Posledných 24 h</h3>
            <HistoryChart points={d.history} threshold={threshold} />
          </section>
          <section>
            <h3 className="mb-2 text-sm font-semibold">Opatrenie</h3>
            {d.action ? <ActionCard action={d.action} /> : <p className="text-ink-muted text-sm">Bez opatrenia, dodávka sa len sleduje.</p>}
          </section>
          <section>
            <h3 className="mb-2 text-sm font-semibold">Senzory voči zdravému pásmu</h3>
            <Readings readings={d.readings} />
          </section>
          {d.actions.filter((a) => a.id !== d.action?.id).length > 0 && (
            <section>
              <h3 className="mb-2 text-sm font-semibold">História opatrení</h3>
              <ul className="divide-line divide-y text-sm">
                {d.actions
                  .filter((a) => a.id !== d.action?.id)
                  .map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-2 py-1.5">
                      <span className="min-w-0 truncate">
                        {a.label} · {COMPONENT[a.component].toLowerCase()}
                      </span>
                      <Badge tone={ACTION_STATUS[a.status].tone} size="sm">
                        {ACTION_STATUS[a.status].label} {hhmm(a.doneAt ?? a.decidedAt ?? a.updatedAt)}
                      </Badge>
                    </li>
                  ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </SidePanel>
  );
}
