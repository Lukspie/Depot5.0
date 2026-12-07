import { useVanModel } from "../../api/maintenance";
import { Badge, Card, EmptyState, Spinner } from "../ui";
import { num } from "./labels";

const ALGOS = ["RandomForest", "HistGradientBoosting"] as const;
const ALGO_LABEL: Record<string, string> = { RandomForest: "Random Forest", HistGradientBoosting: "HistGradientBoosting" };

const f = (v: number | undefined, d = 3) => (v === undefined ? "—" : v.toLocaleString("sk-SK", { minimumFractionDigits: d, maximumFractionDigits: d }));

/** Comparison of the two algorithms, the data report and the 2 charts (ml/train_ev.py, ev_prepare.py). */
export function ModelTab() {
  const q = useVanModel();
  if (q.isPending) return <Spinner className="py-12" />;
  const m = q.data?.metrics;
  const data = q.data?.data;
  if (!m) return <EmptyState title="Model nie je natrénovaný" description="Spustite python ml/ev_prepare.py a ml/train_ev.py (ml/README.md)." />;
  const cls = m.classification;
  const reg = m.regression;
  const orig = m.originalLabels;
  const origAlgo = (a: string) => (typeof orig[a] === "object" ? orig[a] : undefined);
  const rows: { label: string; key: string; get: (a: string) => string; better: "max" | "min" }[] = [
    { label: "Accuracy", key: "acc", get: (a) => f(cls[a]?.accuracy), better: "max" },
    { label: "Precision", key: "prec", get: (a) => f(cls[a]?.precision), better: "max" },
    { label: "Recall", key: "rec", get: (a) => f(cls[a]?.recall), better: "max" },
    { label: "F1", key: "f1", get: (a) => f(cls[a]?.f1), better: "max" },
    { label: "ROC-AUC", key: "auc", get: (a) => f(cls[a]?.rocAuc), better: "max" },
    { label: "Prah (z validácie)", key: "thr", get: (a) => f(cls[a]?.threshold, 2), better: "max" },
    { label: "RUL: MAE (dni)", key: "mae", get: (a) => f(reg[a]?.mae, 1), better: "min" },
    { label: "RUL: MAE pri riziku ≤ 30 d", key: "maer", get: (a) => f(reg[a]?.maeAtRisk, 1), better: "min" },
    { label: "RUL: R²", key: "r2", get: (a) => f(reg[a]?.r2), better: "max" },
    { label: "Tréning klasifikátora (s)", key: "tc", get: (a) => f(cls[a]?.trainSeconds, 1), better: "min" },
    { label: "Tréning regresora (s)", key: "tr", get: (a) => f(reg[a]?.trainSeconds, 1), better: "min" },
  ];
  const maxDrop = Math.max(...m.featureImportance.map((x) => x.drop), 0.0001);
  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
        <Card title="Porovnanie algoritmov" subtitle={`Test: rok ${m.split.test} (${(m.split.rows.test ?? 0).toLocaleString("sk-SK")} riadkov), tréning ${m.split.train}, validácia ${m.split.validation}`}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[30rem] text-sm">
              <thead className="text-ink-muted text-xs">
                <tr>
                  <th className="py-2 text-left font-medium">Metrika</th>
                  {ALGOS.map((a) => (
                    <th key={a} className="py-2 text-right font-medium">
                      {ALGO_LABEL[a]}
                      {(m.chosen.classifier === a || m.chosen.regressor === a) && (
                        <Badge tone="ok" size="sm">
                          vybraný
                        </Badge>
                      )}
                    </th>
                  ))}
                  <th className="py-2 text-right font-medium">Baseline</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key} className="border-line border-t">
                    <td className="py-1.5">{r.label}</td>
                    {ALGOS.map((a) => (
                      <td key={a} className="py-1.5 text-right tabular-nums">
                        {r.get(a)}
                      </td>
                    ))}
                    <td className="text-ink-muted py-1.5 text-right tabular-nums">
                      {r.key === "acc" ? f(cls.baselineMajority?.accuracy) : r.key === "f1" ? "0" : r.key === "mae" ? f(reg.baselineMedian?.mae, 1) : r.key === "r2" ? f(reg.baselineMedian?.r2) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-ink-muted mt-3 text-xs">
            Úloha: porucha do 30 dní (klasifikácia) a zostávajúca životnosť v dňoch (regresia). Model sa vyberá podľa validácie ({m.chosen.by}), testovací rok
            nerozhoduje. Baseline: vždy „bez poruchy“ a medián RUL. Podiel porúch {num(m.failureRate * 100, 1)} %.
          </p>
        </Card>
        <Card title="Pôvodné štítky datasetu sú šum" subtitle="Rovnaké algoritmy na cieľoch z Kaggle">
          <ul className="space-y-2 text-sm">
            {ALGOS.map((a) => (
              <li key={a} className="flex justify-between gap-2">
                <span>{ALGO_LABEL[a]}</span>
                <span className="tabular-nums">
                  ROC-AUC {f(origAlgo(a)?.rocAuc)} · MAE {f(origAlgo(a)?.rulMae, 1)}
                </span>
              </li>
            ))}
            <li className="text-ink-muted flex justify-between gap-2">
              <span>MAE pri predikcii mediánu</span>
              <span className="tabular-nums">{typeof orig.rulMaeMedianBaseline === "number" ? num(orig.rulMaeMedianBaseline, 1) : "—"}</span>
            </li>
          </ul>
          <p className="text-ink-muted mt-3 text-xs">
            AUC 0,5 je hádanie mincou a MAE nie je lepšie ako medián. Štítky preto odvodzujeme zo senzorov zdokumentovaným pravidlom (ADR-073): odchýlka od zdravého
            pásma po komponentoch → degradácia so šumom → RUL, porucha = RUL ≤ 30 dní.
          </p>
          {data && (
            <dl className="border-line mt-3 grid grid-cols-2 gap-2 border-t pt-3 text-xs">
              <dt className="text-ink-muted">Riadky pôvodne / po čistení</dt>
              <dd className="text-right tabular-nums">
                {data.cleaning.rawRows.toLocaleString("sk-SK")} / {data.cleaning.cleanRows.toLocaleString("sk-SK")}
              </dd>
              <dt className="text-ink-muted">Riadky s outlierom podľa IQR</dt>
              <dd className="text-right tabular-nums">{num(data.cleaning.rowsWithAnyIqrOutlier * 100, 0)} % (neodstraňujú sa)</dd>
              <dt className="text-ink-muted">Najväčšia |r| senzor → porucha</dt>
              <dd className="text-right tabular-nums">{f(data.analysis.maxAbsCorrelationSensorToTarget.Failure_Probability, 4)}</dd>
            </dl>
          )}
        </Card>
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Vizualizácia 1: korelácie" subtitle="Senzory voči cieľom datasetu">
          <img src="/ml/ev-1-korelacie.png" alt="Heatmapa korelácií senzorov a cieľových premenných, všetky hodnoty blízko nuly" className="w-full rounded-lg" loading="lazy" />
        </Card>
        <Card title="Vizualizácia 2: rozdelenie senzorov" subtitle="Bežná prevádzka a anomálny režim">
          <img src="/ml/ev-2-senzory.png" alt="Histogramy šiestich senzorov s oddeleným anomálnym režimom a hranicami pásiem" className="w-full rounded-lg" loading="lazy" />
        </Card>
      </div>
      <Card title="Čo model používa" subtitle={`Permutačná dôležitosť (pokles ROC-AUC), ${ALGO_LABEL[m.chosen.classifier] ?? m.chosen.classifier}`}>
        <ul className="space-y-1.5">
          {m.featureImportance.slice(0, 10).map((x) => (
            <li key={x.feature} className="grid grid-cols-[minmax(8rem,14rem)_1fr_4rem] items-center gap-3 text-sm">
              <span className="truncate">{x.label}</span>
              <span className="bg-track h-2 overflow-hidden rounded-full">
                <span className="bg-info-600 block h-full rounded-full" style={{ width: `${String(Math.max(1, (x.drop / maxDrop) * 100))}%` }} />
              </span>
              <span className="text-right tabular-nums">{num(x.drop, 3)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
