import type { KeyboardEvent } from "react";
import type { Van } from "../../api/maintenance";
import { TONE_COLOR } from "../ui/tone";
import { riskTone, STATUS } from "./labels";

const STALL_W = 118;
const STALL_H = 196;
const TOP = 58; // charger posts along the hall wall
const PAD = 18;
const VAN_W = 62;
const VAN_H = 132;

interface Props {
  vans: Van[];
  selected: string | null;
  onSelect: (plate: string) => void;
}

/** SoC colour: separate from the risk colours (outline), so charge and health never mix. */
function socColor(soc: number): string {
  return soc < 0.2 ? "var(--color-danger-600)" : soc < 0.5 ? "var(--color-warn-600)" : "var(--color-info-600)";
}

function pctText(v: number | null): string {
  return v === null ? "—" : `${String(Math.round(v * 100))} %`;
}

function VanShape({ van, x, y, selected }: { van: Van; x: number; y: number; selected: boolean }) {
  const tone = riskTone(van.prediction);
  const outline = TONE_COLOR[tone];
  const soc = van.soc ?? 0;
  const charging = van.status === "charging";
  const barH = VAN_H - 66;
  return (
    <g transform={`translate(${String(x)} ${String(y)})`}>
      {selected && <rect x={-7} y={-7} width={VAN_W + 14} height={VAN_H + 14} rx={16} fill="none" stroke="var(--color-brand-500)" strokeWidth={3} />}
      {/* body seen from above, cab towards the driveway */}
      <rect width={VAN_W} height={VAN_H} rx={10} fill="var(--color-surface)" stroke={outline} strokeWidth={3} />
      <rect x={6} y={VAN_H - 30} width={VAN_W - 12} height={20} rx={5} fill="var(--color-ink-soft)" opacity={0.85} />
      <rect x={4} y={VAN_H - 36} width={VAN_W - 8} height={3} fill="var(--color-line)" />
      {/* state of charge */}
      <rect x={VAN_W / 2 - 9} y={12} width={18} height={barH} rx={4} fill="var(--color-track)" />
      <rect x={VAN_W / 2 - 9} y={12 + barH * (1 - soc)} width={18} height={barH * soc} rx={4} fill={socColor(soc)} />
      <text x={VAN_W / 2} y={12 + barH + 13} textAnchor="middle" className="fill-[var(--color-ink)] text-[11px] font-bold tabular-nums">
        {pctText(van.soc)}
      </text>
      {charging && (
        <path
          d="M5 -1 L-3 9 H2 L-1 17 L8 5 H3 Z"
          transform={`translate(${String(VAN_W - 16)} 10)`}
          fill="var(--color-warn-600)"
          className="van-bolt"
        />
      )}
      {/* risk badge */}
      {van.prediction && (
        <g transform={`translate(${String(VAN_W - 4)} -6)`}>
          <circle r={14} fill={outline} />
          <text y={4} textAnchor="middle" className="fill-white text-[10px] font-bold">
            {String(Math.round(van.prediction.failureProb * 100))}
          </text>
        </g>
      )}
      {van.inService && (
        <g>
          <rect width={VAN_W} height={VAN_H} rx={10} fill="url(#hatch)" />
          <rect x={4} y={VAN_H / 2 - 10} width={VAN_W - 8} height={20} rx={5} fill="var(--color-danger-600)" />
          <text x={VAN_W / 2} y={VAN_H / 2 + 4} textAnchor="middle" className="fill-white text-[10px] font-bold">
            V SERVISE
          </text>
        </g>
      )}
    </g>
  );
}

/**
 * The charging row of the depot seen from above: chargers along the hall wall, one stall each.
 * The outline of a van is its failure risk, the bar its charge; a van on its round leaves an
 * empty stall with its progress. Every stall is a button (keyboard too) that opens the detail.
 */
export function ChargingYard({ vans, selected, onSelect }: Props) {
  const width = PAD * 2 + vans.length * STALL_W;
  const height = TOP + STALL_H + 64;
  const key = (plate: string) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect(plate);
    }
  };
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${String(width)} ${String(height)}`} className="block h-auto w-full" style={{ minWidth: Math.min(width, 720) }} role="group" aria-label="Nabíjacie parkovisko dodávok">
        <defs>
          <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" fill="var(--color-danger-100)" opacity={0.7} />
            <line x1="0" y1="0" x2="0" y2="8" stroke="var(--color-danger-600)" strokeWidth="2" opacity={0.5} />
          </pattern>
        </defs>
        {/* hall wall and asphalt */}
        <rect x={0} y={0} width={width} height={TOP - 16} fill="var(--color-ink-soft)" />
        <text x={PAD} y={26} className="fill-white text-[12px] font-semibold tracking-wide">
          HALA · NABÍJACIE STANICE 11 kW AC
        </text>
        <rect x={0} y={TOP - 16} width={width} height={height - TOP + 16} fill="var(--color-track)" />
        {/* driveway */}
        <line x1={0} x2={width} y1={TOP + STALL_H + 30} y2={TOP + STALL_H + 30} stroke="var(--color-line)" strokeWidth={2} strokeDasharray="18 14" />
        <text x={width - PAD} y={TOP + STALL_H + 54} textAnchor="end" className="fill-[var(--color-ink-faint)] text-[11px]">
          príjazd z brány →
        </text>
        {vans.map((van, i) => {
          const x0 = PAD + i * STALL_W;
          const cx = x0 + STALL_W / 2;
          const vx = cx - VAN_W / 2;
          const vy = TOP + 34;
          const present = van.status !== "driving";
          const st = STATUS[van.status];
          const charging = van.status === "charging";
          return (
            <g
              key={van.plate}
              role="button"
              tabIndex={0}
              aria-label={`${van.plate}, nabíjačka ${String(van.charger)}, ${st.label}, nabitie ${pctText(van.soc)}, riziko ${van.prediction ? pctText(van.prediction.failureProb) : "neznáme"}`}
              aria-pressed={selected === van.plate}
              onClick={() => onSelect(van.plate)}
              onKeyDown={key(van.plate)}
              className="cursor-pointer outline-none [&:focus-visible>rect.stall]:stroke-[var(--color-brand-500)]"
            >
              {/* stall markings */}
              <rect className="stall" x={x0 + 4} y={TOP} width={STALL_W - 8} height={STALL_H} fill="transparent" stroke="transparent" strokeWidth={3} rx={6} />
              <line x1={x0} x2={x0} y1={TOP} y2={TOP + STALL_H} stroke="white" strokeWidth={3} />
              {i === vans.length - 1 && <line x1={x0 + STALL_W} x2={x0 + STALL_W} y1={TOP} y2={TOP + STALL_H} stroke="white" strokeWidth={3} />}
              {/* charger post */}
              <rect x={cx - 13} y={TOP - 12} width={26} height={22} rx={4} fill="var(--color-surface)" stroke="var(--color-line)" />
              <circle cx={cx} cy={TOP - 1} r={4} fill={charging ? "var(--color-ok-600)" : van.plugged ? "var(--color-info-600)" : "var(--color-neutral-600)"} className={charging ? "van-led" : undefined} />
              <text x={cx} y={TOP + 24} textAnchor="middle" className="fill-[var(--color-ink-muted)] text-[10px] font-semibold">
                N{van.charger}
              </text>
              {present && van.plugged && (
                <path
                  d={`M${String(cx - 6)} ${String(TOP + 8)} C ${String(cx - 30)} ${String(TOP + 20)}, ${String(vx + 4)} ${String(vy - 10)}, ${String(vx + 10)} ${String(vy + 4)}`}
                  fill="none"
                  stroke={charging ? "var(--color-ok-600)" : "var(--color-ink-faint)"}
                  strokeWidth={3}
                  strokeLinecap="round"
                  strokeDasharray={charging ? "6 5" : undefined}
                  className={charging ? "van-cable" : undefined}
                />
              )}
              {present ? (
                <VanShape van={van} x={vx} y={vy} selected={selected === van.plate} />
              ) : (
                <g>
                  <rect x={vx} y={vy} width={VAN_W} height={VAN_H} rx={10} fill="none" stroke="var(--color-ink-faint)" strokeWidth={2} strokeDasharray="6 5" />
                  <text x={cx} y={vy + VAN_H / 2 - 4} textAnchor="middle" className="fill-[var(--color-ink-muted)] text-[11px] font-semibold">
                    na trase
                  </text>
                  <text x={cx} y={vy + VAN_H / 2 + 12} textAnchor="middle" className="fill-[var(--color-ink-faint)] text-[10px]">
                    {Math.round(van.drivenKm)} / {Math.round(van.routeKm)} km
                  </text>
                  {selected === van.plate && <rect x={vx - 7} y={vy - 7} width={VAN_W + 14} height={VAN_H + 14} rx={16} fill="none" stroke="var(--color-brand-500)" strokeWidth={3} />}
                </g>
              )}
              <text x={cx} y={TOP + STALL_H - 14} textAnchor="middle" className="fill-[var(--color-ink)] font-mono text-[11px] font-bold">
                {van.plate}
              </text>
              <text x={cx} y={TOP + STALL_H + 4} textAnchor="middle" className="fill-[var(--color-ink-muted)] text-[10px]">
                {st.label}
                {charging ? ` · ${String(van.chargeKw)} kW` : ""}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
