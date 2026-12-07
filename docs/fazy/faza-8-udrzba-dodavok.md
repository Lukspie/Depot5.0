# Fáza 8 – prediktívna údržba elektrických dodávok

> Pre koho: členovia tímu a príprava na obhajobu predmetového zadania „modul prediktívnej údržby“. Čo vzniklo, kde to nájdeš a prečo je to tak.

## Čo vzniklo

| | |
| --- | --- |
| ![Nabíjacie parkovisko](../screenshots/faza-8/1-parkovisko.png) | ![Detail dodávky](../screenshots/faza-8/2-detail-dodavky.png) |
| `/maintenance`: 8 nabíjačiek Budimíra. Obrys dodávky = riziko poruchy, stĺpec = nabitie, animovaný kábel pri nabíjaní, prázdne miesto = dodávka na okruhu | Klik na dodávku: stav, riziko a životnosť, graf 24 h, opatrenie s porovnaním nákladov, senzory voči zdravému pásmu |
| ![Model a dáta](../screenshots/faza-8/3-model-a-data.png) | ![Mobil](../screenshots/faza-8/4-mobil.png) |
| Záložka *Model a dáta*: Random Forest vs. HistGradientBoosting, pôvodné štítky datasetu, 2 vizualizácie, dôležitosť príznakov | 390 px: parkovisko sa posúva do strany, detail je spodný panel |

Ako to pokrýva zadanie:

| Požiadavka | Kde |
| --- | --- |
| dataset (min. 1 000 záznamov), čistenie, analýza, 2 vizualizácie | Kaggle EVIoT-PredictiveMaint, 175 392 riadkov po čistení, `ml/ev_prepare.py`, grafy `docs/ml/ev-1-korelacie.png` a `ev-2-senzory.png` |
| 2 ML algoritmy, porovnanie, metriky | Random Forest a HistGradientBoosting, klasifikácia (Accuracy, Precision, Recall, F1, ROC-AUC) a regresia RUL (MAE, RMSE, R²), `ml/train_ev.py`, [ml/README.md](../../ml/README.md#5-prediktívna-údržba-elektrických-dodávok-fáza-8) |
| aspoň 3 typy opatrení, aspoň 2 faktory, zdôvodnenie | 4 opatrenia (odstavenie, nočný servis, obmedzenie, sledovanie), faktory riziko, náklady, čas a priorita, `services/van_decision.py`, ADR-075 |
| prepojenie s IS, API, frontend, databáza | rola údržbár v Depot 5.0, `/api/maintenance/*`, stránka `/maintenance`, tabuľky `van_health_predictions` a `van_maintenance_actions` |

## Ako to predviesť (2 minúty)

1. Prihlás sa ako `udrzbar` (heslo z `.env`, predvolene `udrzbar-demo-2026`). Otvorí sa *Údržba dodávok*.
2. Popoludní (v admine skok na 13:00) sa dodávky vracajú z okruhov a nabíjajú: zelený kábel, stĺpec nabitia rastie, „plne nabitá o“ v detaile.
3. Večer (skok na 21:30): KE-305KR má červený obrys a návrh **Okamžité odstavenie** (prehriata batéria, bezpečnostné pravidlo). KE-302KR má **servis v nočnom okne** (brzdy, oprava sa zmestí do noci). KE-307KR si od 19:00 pomaly púšťa pneumatiku, nad ránom aj ona dostane nočný servis. Klik ukáže tabuľku nákladov všetkých 4 opatrení a prečo vyhralo práve toto.
4. *Schváliť* → dodávka je „v servise“, dispečer má kritický alarm. *Oprava hotová* → simulátor od toho času hlási zdravú batériu a ďalšia predikcia je zelená.
5. Záložka *Model a dáta*: porovnanie algoritmov a dôkaz, že pôvodné štítky datasetu sú náhodné.

## Kde to je v kóde

| Časť | Súbor |
| --- | --- |
| simulácia batérie, nabíjania, senzorov a porúch | `telematics/src/simulator/evs.ts`, `POST /internal/vans/telemetry` v `telematics/src/api/vans.ts` |
| príznaky, limity senzorov, stres komponentov (zdieľané s tréningom) | `app/src/depotrack/ml/van.py` |
| čistenie, analýza, grafy | `ml/ev_prepare.py` → `ml/artifacts/ev_data_report.json`, `docs/ml/` |
| štítky a porovnanie algoritmov | `ml/train_ev.py` → `ml/artifacts/van_model.joblib`, `van_model.json` |
| hodnotenie každých 15 sim. minút, história, opatrenia, alarm | `app/src/depotrack/services/van_health.py`, `jobs/scheduler.py` |
| výber opatrenia | `app/src/depotrack/services/van_decision.py` |
| API | `app/src/depotrack/api/maintenance.py` |
| databáza | `app/alembic/versions/20261202_c6139942e51a_van_maintenance.py`, `models/vans.py` |
| frontend | `frontend/src/pages/MaintenancePage.tsx`, `components/maintenance/` |
| testy | `app/tests/test_van_maintenance.py`, `telematics/tests/evs.test.ts`, kontrakt `contracts/van-telemetry.json` |

## Prečo je to tak navrhnuté

- **Pôvodné štítky datasetu sa nedajú použiť** (ADR-073):
  - korelácie všetkých cieľov so senzormi sú pod 0,01 a susedné riadky spolu nesúvisia,
  - oba algoritmy majú na nich ROC-AUC 0,50,
  - zo senzorov datasetu preto odvodzujeme štítky zdokumentovaným pravidlom a model sa učí to. Je to otvorene povedané v UI aj v README.
- **Čistenie neodstraňuje outliery podľa IQR.** Každý senzor má oddelený anomálny režim (~15 %), IQR by zmazal 98 % riadkov. Odstraňujú sa len fyzikálne nemožné hodnoty a neúplný rok.
- **HistGradientBoosting vyhral na validácii** (nie na teste). Random Forest je takmer rovnako presný (F1 0,741 vs. 0,746, MAE 22,7 vs. 22,0 dňa), ale trénuje sa 16–66× dlhšie.
- **Telemetria dodávok je čistá funkcia času** (ADR-072). Simulátor si nepamätá nový stav, takže reset dňa ani replay nič nepokazia a app si dopočíta históriu aj po skoku času.
- **Opatrenie vyberá najnižší očakávaný náklad, bezpečnosť má prednosť** (ADR-075). Čas rozhodne, či sa oprava zmestí do nočného okna. Priorita (balíky na okruhu) zdražie poruchu. Človek návrh schvaľuje.

## Možné otázky na obhajobe

- *Prečo neučíte model na pôvodných štítkoch?* Lebo sú náhodné. Ukážeme to na korelačnej matici a na ROC-AUC 0,50 oboch algoritmov (záložka *Model a dáta*).
- *Nie je potom model len naučené pravidlo?* Áno, z reálnych rozdelení senzorov datasetu a so šumom (F1 0,75, nie 1,0). V praxi by štítky prišli z histórie servisov. Pipeline (čistenie, porovnanie, výber na validácii, opatrenia, API) ostáva rovnaká.
- *Prečo F1 a nie Accuracy?* Porúch je pätina, model „vždy bez poruchy“ má Accuracy 0,78 a F1 0.
- *Prečo prehriata batéria vždy odstaviť, keď cena hovorí obmedziť?* Bezpečnostné pravidlo (ADR-075): batéria s predikovanou poruchou sa môže prehriať na nabíjačke a jej oprava (30 h) sa do noci nezmestí.
- *Odkiaľ sú ceny?* Predpoklady prototypu na jednom mieste (`van_decision.py`, ADR-075), tím ich vie zmeniť.
- *Čo sa stane, keď telematika nebeží?* Stránka ukáže posledné uložené hodnoty („telematika nedostupná“) a hodnotenie čaká. Po návrate doplní zmeškané sloty (najviac 1 deň).
- *Prečo sa demo poruchy opakujú každý deň?* Aby sa dali predviesť v každej situácii, rovnako ako zaručená degradácia skenera (ADR-024).
