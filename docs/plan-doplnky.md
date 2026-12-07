# Doplnky k plánu (schválené tímom)

Rozšírenia a úpravy oproti [PROMPT.md](PROMPT.md). Odchýlky v návrhu sú zapísané aj ako ADR v [decisions.md](decisions.md).

## Fáza 2 – telematika (navyše k zadaniu)
- Simulátor je **deterministický**: pri rovnakom `SIM_RANDOM_SEED` sa deň odohrá rovnako (meškania, zlé smery, degradácia skenera). Seed sa nastavuje v `.env` aj cez admin API.
- V predvolenom seede je **zaručene** scenár degradácie skenera a aspoň jedno meškanie nočného kamióna, ktoré spôsobí kaskádové varovanie.
- Ovládanie hodín (pauza, rýchlosť, skok na 15:30 / 01:00 / 06:00) je API v telematike. UI v admine môže prísť vo Fáze 3.

## Fáza 3 – na začiatku: malý design systém *(hotové, pozri docs/design/komponenty.md)*
- Komponenty vo `frontend/src/components/ui`: `Badge`, `StatusDot`, `DataTable`, `Card`, `KpiCard`, `SidePanel`, `PageHeader`, `EmptyState`, `Spinner`.
- **Pravidlá:**
  - štítky a stavy sa nezalamujú (`whitespace-nowrap`), bodka a text stavu sú na jednom riadku,
  - tabuľky majú definované šírky stĺpcov a ellipsis,
  - layout sa kontroluje pri šírkach **1280, 1440 a 390 px**.
- Opraviť nimi aktuálne chyby v `/admin`:
  - zalomený štítok „Operátor nakládky“,
  - bodka a „Aktívny“ na dvoch riadkoch,
  - zalamujúce sa meno „(vy)“.
- Komponenty zdokumentovať v `docs/design/komponenty.md`.
- Témy: **Oranžová** (pôvodne „SPS“; oranžová, čierna, sivá – predvolená) a **Modrá** podľa referencie (ADR-032, ADR-044).
- Vizuálny cieľ je [docs/design/reference.png](design/reference.png) (popis v [docs/design/README.md](design/README.md)). Jeho štýl platí pre KPI karty, panely a celkovú paletu na všetkých obrazovkách, nielen v digitálnom tieni.

## Fáza 3b – mapa a sklady *(hotové, ADR-038 až 040)*
- MapLibre GL + OpenFreeMap (svetlý vektorový štýl, náklon ~45°, 3D budovy, vlastné piny, trasa vybraného vozidla, prelet kamery). Rovnaký komponent neskôr pre `/track` a `/courier`.
- Depo v **Budimíri**, hub v **Bratislave** (tabuľka `depots`, `depot_id` v dátovom modeli).
- 3D hala na mape (Three.js custom layer) z rovnakého rozloženia ako `/shadow`, klik na sklad otvorí `/shadow?depot=…`.
- Offline cestná sieť a reálne adresy z OSM, routing A* v telematike bez internetu za behu.

## Pred Fázou 5 (schválené spolu s Fázou 4, ADR-041 až 043 OK) *(hotové, ADR-042 upravené, ADR-044, ADR-045)*
1. **Rate limit `/api/track` – nová stratégia.** Pri limite na IP demo spadne pri 3 otvorených oknách (polling 12/min na okno).
   - Neplatný alebo neexistujúci token: prísny limit na IP (napr. 10/min) ako ochrana proti hádaniu.
   - Platný token: limit podľa tokenu (napr. 30/min), nie podľa IP.
   - Podpora forwarded hlavičiek pre nasadenie za proxy: `uvicorn --proxy-headers`, `forwarded-allow-ips` z `.env`.
   - Test: 5 súbežných klientov s platným tokenom nesmie dostať 429.
   - Upraviť ADR-042.
   - *Hotové:* 60/min na platný odkaz, 10/min neúspechov na IP, `FORWARDED_ALLOW_IPS`.
2. **Stav Fázy 3b:**
   - poslať screenshot `/fleet` s priblíženým Budimírom (3D hala na mape),
   - potvrdiť, že hub (druhý sklad) a `depot_id` v modeli sú hotové (podľa ADR-039 áno),
   - ak niečo chýba, dokončiť to ako prvé.
   - *Hotové:* hub BAH aj `depot_id` (directions, doors, trips, waves, vehicles) existujú, nič nechýba. Screenshot: [docs/screenshots/faza-3b/2-budimir-3d-hala.png](screenshots/faza-3b/2-budimir-3d-hala.png) (aktualizovaný).
3. **Premenovanie projektu na „Depot 5.0“** (v kóde môže ostať `depotrack`).
   - Upraviť UI, README a `docs/`.
   - Tému „SPS“ premenovať na neutrálnu **„Oranžová“** a v UI nepoužívať názov SPS.
   - Depo je „Budimír“.
   - *Hotové (ADR-044):* nové dni majú čiarové kódy s prefixom `DP`, SMS začína „Depot 5.0:“.
4. **Terminológia „digitálny tieň“ (digital shadow).** Pojem „digitálne dvojča / digital twin“ sa nepoužíva: garant ho vyžaduje len pre systém, ktorý priamo riadi fyzické zariadenia.
   - Tieň znamená: realita → model automaticky, model → realita len cez rozhodnutia človeka.
   - Premenovať v UI, kóde (`/twin` → `/shadow`, `src/twin` → `src/shadow`), dokumentácii, ADR a v `docs/PROMPT.md`.
   - V docs vysvetliť rozdiel **model / tieň / dvojča**. Uviesť, čo chýba k dvojčaťu (priame príkazy fyzickým zariadeniam) ako „ďalší rozvoj“.
   - *Hotové (ADR-045).*

## Fáza 5 – Digitálny tieň (`/shadow`) *(hotové, ADR-046 až 049, docs/fazy/faza-5-digitalny-tien.md)*
Podľa §7 zadania, plus nasledujúce rozšírenia.

**Schválené s plánom Fázy 5 (všetky odporúčania z otvorených otázok prijaté):**
- Commity po krokoch:
  1. upgrade na React 19 s kontrolou všetkých obrazoviek,
  2. scéna a panely,
  3. what-if a akcie WMS.
- React 19, R3F 9, drei 10, zustand 5 (ADR-046). Spoločné 3D diely v čistom three.js pre `/shadow` aj mapu, bez `react-three-map`.
- Horizont scenára je do konca prevádzkového dňa (15:00), lebo kaskády vznikajú v noci.
- Presun jazdy na obsadenú bránu: akcia WMS vráti 409, scenár ukáže čakanie.
- Scenáre spúšťa dispečer a admin, ochranka scénu len prezerá. GLTF len ako mechanizmus, predvolene jednoduché tvary.
- **Kaskáda v Pythone aj v TypeScripte:** spoločné testovacie prípady v JSON v repozitári overí pytest aj vitest, aby sa vzorce nerozišli (ADR-047).
- `frameloop="demand"`: kým sa balíky hýbu po páse, `ParcelFlow` volá `invalidate()` každý frame, aby animácia nezamrzla.
- Údržba nesmie odstrániť zaručený scenár degradácie skenera z predvoleného seedu, Fáza 6 ho potrebuje.
- Kontrola fps má konkrétny nástroj aj cieľ (napr. 60 fps pri 1440 px počas večernej vlny). Výsledok sa zapíše do `docs/fazy`.

**Simulácia scenárov (what-if) – panel „Scenár“:**
- Typy zásahov:
  - meškanie jazdy o X min,
  - výpadok zariadenia,
  - zmena čítanosti skenera,
  - pridanie skenera na bránu,
  - presun jazdy na inú bránu.
- Telematika spustí **kópiu simulácie** od aktuálneho času do konca vlny:
  - zrýchlene,
  - bez zápisu do živých dát,
  - deterministicky.
- Výsledok je porovnanie KPI **plán vs. scenár**:
  - meškanie prechodov,
  - kaskádové varovania,
  - neidentifikované balíky,
  - zlé smery.
- Dotknuté objekty sa zvýraznia v scéne.

**Akcie WMS zo scény** (cez bežné API s RBAC):
- presun jazdy na inú bránu,
- označenie zariadenia na údržbu,
- potvrdenie alarmu.

**Architektúra 3D:**
- Ostávame na **React + Vite + R3F**, nie Next.js. Zapísať ADR s dôvodmi:
  - app je za loginom,
  - SSR nefunguje pre 3D scénu,
  - frontend musí servírovať app (4 kontajnery).
- Bundle:
  - `/shadow` a 3D vrstva mapy cez `React.lazy` a dynamický import,
  - three.js a R3F nesmú byť v hlavnom bundli,
  - overiť analýzou bundlu (`rollup-plugin-visualizer`), výsledok dať do docs.
- Používať hotové komponenty z **drei** (`Instances`, `Html`, `Bounds`, `useGLTF`, `Detailed`, `ContactShadows`, `OrbitControls`), nevymýšľať vlastné.
- Malé komponenty v `src/shadow/` (`Hall`, `Conveyor`, `Dock`, `Truck`, `DevicePin`, `ParcelFlow`, `CameraRig`). Rozloženie len z `/api/layout`.
- Dáta a výkon:
  - vysokofrekvenčné WebSocket dáta do **zustand** store, v scéne ich čítať cez refy v `useFrame` (bez re-renderu pri každom skene),
  - React state len pre panely a výber,
  - `frameloop="demand"` alebo nižšie fps, keď sa nič nehýbe alebo karta nie je viditeľná.
- **Jedna zdieľaná knižnica 3D komponentov** pre `/shadow` aj 3D halu na mape (dnes `components/map/depot3d.ts` v čistom three.js).

## Fáza 5c – Digitálny tieň v2: layout podľa referencie a reálne brány (pred Fázou 5b) *(hotové)*

**Schválené s plánom 5c (kroky 5c-1 layout, 5c-2 scéna v2, 5c-3 reálne brány, 5c-4 GLTF a hub, každý vlastný commit):**
- *5c-1 hotové:* plávajúce panely nad scénou, lišta tieňa, KPI „balíky v aktuálnej vlne“, ovládanie kamery, zoznam Brány/Kamióny/Zariadenia, sledovanie balíka, scenár v draweri, odkazy na `/parcels/:id`, `/fleet?plate=`, `/loading?door=`.
- *5c-2 hotové:* kamera zo strany dvora (~38°), plné steny a strecha s odkrytím (tlačidlo, automaticky pri výbere zariadenia alebo nájdenom balíku), čísla brán na fasáde, sekcionálne brány (otvorené s balíkmi pri kamióne), státia a jazdný pruh na dvore, piny v tvare kvapky s popiskom len pri hoveri alebo výbere, kamióny vo farbách témy. Stále 60 fps (záťažový režim, 1440 px).
- *5c-3 hotové (ADR-050):* `doors.door_drive` a `doors.dock_equipment` s dočasným seedom, dverové senzory `DOOR-SNS-01…08` (open / closed / fault), stav brány v scéne aj v paneli len zo senzora, pri poruche neutrálna brána so štítkom „senzor – porucha“, mostík a teleskopický pás v 3D. Senzor mimo čítanosti, metrík aj ML dát (test).
- *5c-4 hotové (ADR-051, ADR-052):* hub `BAH` presunutý do Ivanky pri Dunaji podľa budovy z OSM (migrácia aj seed, overené z čistého klonu), modely Kenney CC0 (dodávky a autá z Car Kitu 3.1, krabice z Factory Kitu 3.0 ako inštancie geometrie), kamión ostal vlastný diel, kuriérske dodávky pri odstavných plochách. Stále 60 fps v záťažovom režime. Vysvetlenie fázy: [docs/fazy/faza-5c-tien-v2.md](fazy/faza-5c-tien-v2.md).
- Brána má dve polia: `door_drive` (`electric` | `manual`) a `dock_equipment` (`dock_leveler` | `telescopic_conveyor` | `none`). Dočasný seed, kým tím nedodá reálne rozloženie Budimíra:
  - LD-01–02: `electric` + `dock_leveler` (2 hlavné s rampou),
  - LD-03–05: `electric` + `telescopic_conveyor` (plošina),
  - LD-06–08: `electric` + `none`,
  - kuriérske SB: `manual` + `none`.
- `door_sensor` nesmie vstupovať do čítanosti v KPI, do `device_metrics_minutely` ani do dát pre prediktívnu údržbu (Fáza 6). Pokryje to test.
- `*.glb binary` do `.gitattributes` pred prvým modelom, modely spolu do ~2 MB.
- KPI „balíky dňa“ sa mení na **„balíky v aktuálnej vlne“** podľa zadania (5c-1):
  - večerná vlna (15:30–22:00, `services/waves.py`) sú balíky dňa okrem nočných,
  - nočná vlna (01:00–06:00) sú balíky z nočných kamiónov,
  - mimo vĺn KPI ukáže „mimo vlny“ a čas ďalšej vlny.
- Hub sa presunie do Ivanky pri Dunaji, len ak to pokryje offline cestná sieť.
Spätná väzba tímu na Fázu 5: scéna funguje, ale **layoutom sa nepodobá na referenciu** ([docs/design/reference.png](design/reference.png)).
Dnes je `/shadow` stránka s kartami pod sebou a malou scénou v karte, takže sa scrolluje. Cieľom je, aby **layoutovo** zodpovedala referencii.
Nemusí ísť o presnú kópiu. Podrobnejšie veci sa otvárajú v overlayi alebo na samostatnej obrazovke.

**Layout (desktop 1280 / 1440 px, bez scrollu stránky):**
- 3D scéna cez celú plochu pod hornou lištou aplikácie. Všetko ostatné sú **plávajúce panely nad scénou** (biele, zaoblené, tieň, ako v `docs/design/README.md`).
- **Lišta tieňa hore:**
  - prepínač skladu (Budimír / Bratislava) s kontextom, napr. „6/8 brán obsadených“, aby sa nemuselo chodiť cez Flotilu,
  - vyhľadávanie (balík, ŠPZ, brána),
  - živý simulovaný čas,
  - tlačidlo „Scenár“.
- **Vľavo hore:** 3–4 KPI karty.
- **Vpravo:**
  - zvislý stĺpec ovládania kamery: +, −, otočiť vľavo/vpravo, domov,
  - **detailový panel** vybraného objektu (brána, kamión, zariadenie, balík), ktorý sa zatvára krížikom.
- **Vľavo dole:** sledovanie balíka ako horizontálna časová os (kruhové kroky). Zobrazí sa po vyhľadaní alebo kliknutí na balík.
- **Vpravo dole:**
  - taby **Brány x/y · Kamióny · Zariadenia**,
  - riadok = kód, stav, mini progress, „›“,
  - klik zaostrí kameru na objekt a otvorí detail.
- **Scenár (čo ak)** nie je natrvalo na stránke. Otvára sa ako bočný drawer alebo overlay cez scénu.
- **Hlbší detail** (celá história balíka, nakládka, vozidlo na mape) je odkaz na existujúce obrazovky: `/parcels/:id`, `/loading?door=`, `/fleet?plate=`.
- **Mobil 390 px:** scéna hore, panely ako bottom sheet.

**Scéna:**
- Kamera bližšie a viac zboku (izometria ~35–45°). Fasáda s bránami zaberá väčšinu pohľadu, ako v referencii, nie celý areál zhora.
- **Hala:**
  - plné steny a strecha,
  - čísla brán nad bránami na fasáde, otvorené brány s balíkmi v otvore,
  - pás vnútri vidno cez „odkrytie strechy“ (prepínač alebo automaticky pri výbere zariadenia vnútri).
- **Dvor:**
  - asfalt s vyznačenými státiami a prerušovanými jazdnými pruhmi,
  - vjazdová brána so závorou,
  - kamióny na dvore podľa prejazdov.
- **Piny** v tvare kvapky nad objektmi, popisky len pri hoveri alebo výbere. Dnes sa popisky brán prekrývajú („LD-08 · SE“, „06 · HE“…).
- Farby z témy (Oranžová / Modrá), nie natvrdo modrá z referencie.
- Kvalita nad primitívami: GLTF z existujúceho mechanizmu je teraz vítaný, napr. CC0 balíky od Kenney (vozidlá, krabice, pás). Licenciu over a zapíš ju.
- Výkon ostáva: 60 fps pri 1440 px počas večernej vlny.

**Reálne typy brán v depe (podľa skúsenosti z depa SPS):**
- **2 hlavné kamiónové brány:** elektrická sekcionálna brána na tlačidlo a **vyrovnávací mostík (rampa)**, ktorý sa zdvihne ku kamiónu.
- **3 brány na plošine:** **vysúvací (teleskopický) pás** do kamióna, ovládaný tlačidlami.
- **Kuriérske brány:** často **mechanické, na lanko** (ručné).
- V dátach to bude vybavenie brány, napr. `doors.equipment`: `dock_leveler`, `telescopic_conveyor`, `manual`, a podľa neho iný 3D model. Ktorá brána má aké vybavenie, je v seede alebo rozložení a dá sa upraviť bez zmeny kódu.
- **Stav brány** (otvorená / zatvorená / porucha) vidíme z lacného **dverového kontaktného senzora** (retrofit, sedí k príbehu Depot 5.0), v simulátore ako udalosti. Tieň stav **len zobrazuje**, bránu neovláda. Inak by to bolo dvojča (ADR-045).

**Rozloženie skladov:**
- **Budimír:** skutočné rozloženie (poradie brán, ich typy, plochy, pás) dodá tím (Lukspie). Dovtedy ostáva súčasné, ale všetko je dátami v `/api/layout`, nič natvrdo.
- **Bratislava:** hub SPS v **Ivanke pri Dunaji**. Tvar a rozmery haly skús zistiť z budov v OSM extrakte (`tools/osm`). Ak tam nie sú, ostane schematická hala.

## Zmena plánu pred odovzdaním (6. 11. 2026, termín nedeľa 8. 11.)
Poradie práce:
1. **5d skrátená** *(hotové: hotfix, krok 1, krok 2, alarmy, prah 15 min)*:
   - hotfix 400 *(hotové)*,
   - krok 1 ovládanie času,
   - krok 2 situácie vrátane `calm-night`,
   - z kroku 5 len uzavretie starých alarmov a KPI alarmov len pre aktuálny deň,
   - z kroku 4 len prah oneskoreného prechodu 15 min.
2. **Azure** *(hotové a overené 7. 11. 2026, ADR-056)*:
   - db-telemetry pôjde do Azure Database for PostgreSQL Flexible Server (B1MS, PG 16). Server vytvorí používateľ, návod bude v README (portal aj az CLI, firewall, `sslmode=require`),
   - telematika sa pripája cez `TELEMETRY_DATABASE_URL` so SSL a migračný runner (ADR-012) prejde aj proti Azure,
   - kontajner db-telemetry ostane ako záloha v compose profile `local` (offline demo, testy). Predvolený režim je Azure (ADR-056),
   - overiť: skeny pribúdajú, `/system` ukazuje Azure DB ako healthy, latencia nebrzdí simuláciu (dávky zápisov), testy bežia proti lokálnej DB.
3. **Fáza 6 – ML** (PROMPT §8) *(hotové všetky 4 časti, ADR-057 až 060, ml/README.md)*. Poradie je priorita a každá časť má časový limit. Ak sa nestihne, vznikne jednoduchšia verzia a zapíše sa.
   1. **Predikcia meškania kamiónov:**
      - HistGradientBoostingRegressor na histórii z `gen:history`, príznaky podľa §8,
      - metrika MAE v minútach voči baseline (priemer na smer),
      - inferencia v app plní `predicted_arrival` pre tabuľu ETA a kaskádu.
   2. **Prediktívna údržba skenerov:**
      - IsolationForest nad `device_metrics_minutely` (bez `door_sensor`),
      - úloha každých 5 sim. minút, nad prahom alarm „klesajúca čítanosť, skontrolovať optiku“,
      - musí zachytiť zaručenú degradáciu zo seedu (test),
      - skóre rizika v paneli zariadenia v tieni.
   3. **Brána (CV):**
      - predtrénovaný YOLO (car/truck/bus) v ONNX a OCR ŠPZ nad onnxruntime (napr. RapidOCR), slovenská ŠPZ overená regexom, ak sa dá, bez torch v image app,
      - `POST /api/gate/detect` (obrázok → typ, ŠPZ, istota → prejazd cez telematiku), `/gate` pre ochranku s uploadom, `ml/gate_video.py` na hostovi,
      - licencie modelov (YOLO od Ultralytics je AGPL).
   4. **IoT skener na nakládke (prototyp):**
      - `ml/dock_scanner.py` na hostovi (webkamera alebo video): QR a čiarové kódy, počítanie krabíc prechodom cez čiaru, posiela skeny rovnakým API ako simulátor,
      - skript na tlač štítkov balíkov dňa (PDF s QR).
   - **Spoločné:**
     - artefakty v `ml/artifacts` (`*.onnx`, `*.joblib` binary). Bez artefaktu app naštartuje a UI ukáže „model nedostupný“,
     - tréning jedným príkazom, `ml/README.md` pre každý model (dáta, príznaky, metriky, obmedzenia),
     - testy (načítanie modelov, inferencia cez HTTP, detekcia degradácie) a reviewer na konci.
4. **Z 5b len** *(hotové)* oprava poradia zastávok na `/courier` (85/92 hotových, ale „ďalšia“ je č. 2, ETA nesedia).
5. **Nedeľa, minimálna Fáza 7:**
   - `docs/architektura.md` (mermaid: služby, Azure, toky dát, bezpečnosť), `docs/api.md` (endpointy oboch backendov z OpenAPI), `docs/demo.md` (scenár obhajoby so situáciami),
   - README a `docs/fazy/faza-6-ml.md`,
   - kontrola z čistého klonu (bez mazania volumes) a screenshoty hlavných obrazoviek v situácii `evening-peak`.

## Fáza 7b – demo (7. 11. 2026, pred odovzdaním)
Poradie je priorita. Po každom bode commit, reviewer po bodoch 1 a 2 a na konci. Čo sa nestihne kvalitne, ide do „Po odovzdaní“.
1. **Brána – rozhodovanie** (ML odporúča, pravidlá rozhodujú, pri neistote rozhodne človek) *(hotové, ADR-061)*:
   - identitu vozidla neurčuje obraz. Model určí typ (osobné, dodávka, kamión), OCR prečíta ŠPZ a identitu rozhodne porovnanie s vozovým parkom (`vehicles`) a so zoznamom povolených externých ŠPZ,
   - kuriérska dodávka so známou ŠPZ → prejazd automaticky,
   - kamión so známou ŠPZ → prejazd. S neznámou alebo neprečítanou ŠPZ → prejazd povolený, ale vznikne príznak „overiť“, ktorý ochranka potvrdí a tým zruší,
   - osobné vozidlo, ktorého ŠPZ nie je v DB → zamietnuté, čaká na rozhodnutie ochranky (povoliť / zamietnuť, s poznámkou),
   - nízka istota modelu alebo OCR (prahy v konfigurácii) → vždy rozhodne ochranka,
   - na `/gate` front rozhodnutí pre ochranku, každé rozhodnutie ide do auditu (kto, kedy, prečo),
   - simulátor generuje mix prejazdov (dodávky, kamióny, občas neznáme auto),
   - testy cez HTTP pre každú vetvu, ADR, vyhodnotenie na našich fotkách v `ml/README.md` (správne / spolu pre typ a ŠPZ) a obmedzenia bez prikrášľovania.
2. **Kuriér – mobilná aplikácia** *(hotové, ADR-062)*:
   - `/courier` na desktope v ráme telefónu (~390 × 844) v strede, na telefóne na celú obrazovku, spodná navigácia (Zastávky / Mapa / Skener), veľké tlačidlá, mapa s ďalšou zastávkou a trasou,
   - simulovaný Bluetooth skener spárovaný s vozidlom („Skener pripojený · KE-301KR“). Sken balíka v dodávke vyberie ďalšiu zastávku a ukáže ju na mape,
   - typ doručenia: osobné odovzdanie (časové okno), do schránky, do výdajného boxu (seed ~60 / 25 / 15 %). Poradie rešpektuje okná osobných odovzdaní, boxy a schránky vypĺňajú medzery (heuristika lepšia ako nearest neighbor), ETA a „stihneš / nestihneš okno“, ADR,
   - oprava: pred nakládkou UI ukáže stav nakládky, nie neaktívne „Doručené“,
   - appka sa otvorí na telefóne v rovnakej Wi-Fi (`http://<IP PC>:8000/courier`): origin, cookies a CSRF pre LAN, postup v `docs/demo.md`.
3. **Dispečeri** *(hotové)*: 3 dispečerské účty v seede (mená, smena ranná / poobedná / nočná), viditeľné v admine, heslá z `.env`.
4. **Ranná nakládka** *(hotové)*: kuriéri od 6:30 nakladajú dodávky pri odstavných plochách, dodávky stoja v areáli depa v tieni aj na mape Flotily a potom vyrážajú. Kamióny ako doteraz.
5. **Layouty skladov** (ak ostane čas) *(presunuté do „Po odovzdaní“, nestihlo sa kvalitne)*: Budimír, Ivanka pri Dunaji a nový sklad Žilina (len layout a vozidlá). Geometria z OSM (`tools/osm`, ADR-051), satelitné snímky tímu len na kontrolu počtu a strany rámp. Rampy, státia a parkovanie dodávok v tieni aj vo Flotile. Keď budova v OSM nie je jednoznačná, nehádať a vypísať kandidátov.

## Fáza 7c – sklady (schválené 8. 11. 2026)
Cieľ: mapa a digitálny tieň so skutočnými layoutmi a prevádzkou 5 skladov: **Budimír (BUD)**, **Ivanka pri Dunaji (BAH, hub BA)**, **Žilina (ZIL)**, **Dunajská Streda (DS)**, **Trenčín (TN)**. Pred začatím je git tag `pre-depots`. Po každom kroku commit, reviewer po krokoch 2, 3 a na konci. Nepushovať bez potvrdenia.

**Východiská (stav k tagu `pre-depots`):**
- Layout skladu už je dáta v DB (`depots.layout`, `doors`) a `/api/layout?depot=…` z neho kreslí tieň aj 3D halu na mape (ADR-039, 040). BUD a BAH existujú, ZIL a DS nie.
- Simulátor je jednoskladový: plán jázd, balíky, kuriéri, brána a mix prejazdov sú len pre BUD. BAH je cieľ diaľkových kamiónov BA (stav „hub“ z jázd). Diaľkový smer ZA dnes končí v bode Žilina, nie v sklade.
- Offline cestná sieť má ulice len pri Košiciach, inde diaľnice a cesty I. a II. triedy (ADR-038).
- Satelitné snímky v `docs/design/` zatiaľ nie sú (`satelit-zilina.png`, `satelit-dunajska-streda.png`). Bez nich sú strany rámp, vjazd a parkoviská predpoklad a tak budú aj označené.

**Krok 1 – geometria a dáta layoutu (app, tools/osm)** *(hotové pre BUD, BAH, ZIL, DS, TN, ADR-064; ZIL a TN podľa snímok; DS čaká na rozmery haly z merania tímu; BUD a BAH na snímky a popis)*
- *(skutočnosť: `tools/osm/extract_depots.py` → `seed/data/depots_osm.json`, layout počíta `seed/depots.py`, zápis krokom seedu namiesto Alembic migrácie, ADR-064)* `tools/osm/build_depot_layouts.py`: z OSM extraktu vytiahne footprint haly a polygón areálu (way id v súbore anotácií), prevedie ich do lokálnych metrov skladu (x na východ, y na juh, ako dnes) a zlúči s ručnými anotáciami `tools/osm/depots.json` (strana a počet rámp, typ brán podľa ADR-050, kuriérske brány, odstavné plochy, vjazd, státia kamiónov, parkovisko dodávok, jazdné pruhy). Výsledok `app/src/depotrack/seed/data/depots.json` je v gite, za behu sa nič nesťahuje.
- Layout JSON rozšírim o areál: `site` (polygón), `gate` (vjazd so závorou a kamerou, smer), `truckStands`, `vanParking`, `lanes`. Staré polia (`hall`, `belt`, `yardGate`) ostanú kompatibilné.
- ZIL: areál way `810621382`, hala way `321455829` (127 × 33 m), rampy na západnej dlhej strane (k ulici SNP), administratíva na južnom konci, návesy parkujú na východnej strane.
- DS: podľa výberu z kandidátov (nižšie).
- BUD a BAH: spresnenie z OSM (footprint, areál). Strany a počty rámp, vjazd a státia podľa satelitu, keď ho dodáš. Dovtedy ostane súčasný predpoklad a ADR to povie.
- Migrácia (upsert skladov, brán a layoutu) a seed z toho istého `depots.json`, test, že čistá DB aj existujúca DB skončia rovnako (ako `test_depots.py`). ADR-064.

**Krok 2 – UI (mapa a tieň), bez novej prevádzky** *(hotové)*
- Flotila: piny a 3D haly všetkých skladov, tlačidlá skladov nad mapou, pri priblížení areál (vjazd, státia, parkovisko, pruhy) z layoutu.
- Tieň: prepínač skladov ako rozbaľovací zoznam (4 sklady sa do pilulky pri 390 px nezmestia bez zalamovania), scéna kreslí areál z layoutu, KPI a taby sa vzťahujú na zvolený sklad. Vzhľad podľa `docs/design/maketa-tien/`.
- Komponenty nemajú nič natvrdo: všetko z `/api/layout`.
- Screenshoty 1280/1440/390. **Reviewer.**

**Krok 3 – prevádzka v každom sklade (app + telematika)**
- 3a *(presunuté do „Po odovzdaní“)* **cestná sieť:** `build_osm_data.py` dostane ďalšie výrezy s ulicami okolo Žiliny, Dunajskej Stredy a Ivanky (rovnaký postup ako Košice). `roads.json.gz` narastie odhadom o 0,5–1 MB. Overím, že trasy kamiónov BUD sa nezmenili (determinizmus). Ak by výrez nešiel, dodávky pôjdu po hlavných cestách a zapíšem to ako obmedzenie.
- *(Žilina hotová: kuriéri, brána, kamióny ZA, ADR-065)*
- *(Ivanka hotová: kuriéri BA-východ a Senec, brána, ADR-066)*
- **Zmena 8. 11. 2026 (odovzdanie):** Dunajská Streda a Trenčín len ako layout v tieni a na mape so zaparkovanými dodávkami (ADR-066). Ich prevádzka a 3a sú presunuté do „Po odovzdaní“.
- 3b **vlastní kuriéri skladov:** rajóny okolo mesta (ZIL napr. 4, DS 3, BAH 4), dodávky a kuriéri v seede, balíky pre tieto rajóny (vlastný prúd generátora, BUD sa nezmení), trasy s oknami z ADR-062. Telematika: plán kuriérov pre všetky sklady (každá trasa má svoj sklad), parkovanie podľa `vanParking` z layoutu, nakládka od 6:30, odchod, večerný návrat.
- **Trenčín (TN):** nový sklad ako Dunajská Streda (vlastní kuriéri, brána so 7b). Napájacia jazda **z Ivanky po D1** (~125 km): Ivanka je centrálny hub a napája aj Dunajskú Stredu. Žilina je depo, nie hub (ZA tam končí z Budimíra), preto nie zo Žiliny. Poradie prevádzky v kroku 3: Žilina → Ivanka → Dunajská Streda → Trenčín.
- 3c **kamióny:** diaľkový ZA končí a začína v ZIL (státie na rampe, odchod), BA v BAH ako dnes. DS: **návrh** napájacia jazda BAH ↔ DS (DS nemá vlastný smer z Budimíra). Animácia príjazdu cez bránu skladu, státie na rampe, odchod.
- 3d **brána každého skladu:** mix prejazdov a pravidlá z Fázy 7b pre každý sklad (`gate_events.depot`, `gate_passages.depot` v novej migrácii db-telemetry `008`), vlastný prúd `rngFor(seed, deň, "gate-mix", sklad)`. Prúd BUD ostane s pôvodným kľúčom, takže jeho čísla sa nezmenia.
- Determinizmus: každý sklad má vlastné prúdy RNG. Testy: rovnaký seed dá rovnaké dni, situácie z 5d fungujú (reset dňa pre všetky sklady), BUD dáva rovnaké skeny ako pred 7c.
- **Reviewer.**

**Krok 4 – kontroly a dokumentácia**
- testy: seed a layout každého skladu, API, simulácia nového skladu (dodávky naložia a vyrazia, kamióny prídu a odídu), determinizmus,
- všetky kontroly zelené, test z čistého klonu,
- screenshoty: mapa so všetkými skladmi, tieň každého skladu v situácii `evening-peak` a ráno 6:45,
- ADR-064 (layouty), ADR-065 (prevádzka viacerých skladov), README (zoznam skladov, obmedzenia), `docs/fazy/faza-7c-sklady.md`, zmienka v `docs/AI-pouzitie.md`. **Záverečný reviewer.**

**Riziká a otvorené otázky (navrhnutý default):**
- **Rozsah:** krok 3 je najväčší a mení jadro simulátora (doteraz jeden sklad). Odhad: kroky 1–2 rádovo hodiny, krok 3 viac ako všetko ostatné. Default: poradie 3b (kuriéri) → 3d (brána) → 3c (kamióny) → 3a (ulice). Ak by niečo nešlo kvalitne, zastavím sa a navrhnem orezanie, nie polovičatý stav.
- **DS kamióny:** default napájacia jazda BAH ↔ DS ráno a večer (nový smer s domovským skladom BAH). Alternatíva: DS len s kuriérmi a prejazdmi bránou, bez kamiónov.
- **BAH kuriéri:** zadanie hovorí o vlastných kuriéroch „pre každý sklad“. Default áno, rajóny Bratislava-východ a Senec.
- **Satelitné snímky** pre BUD, BAH, ZIL, DS: bez nich sú rampy, vjazd a státia predpoklad (okrem toho, čo si napísal pre ZIL).
- **DS:** výber budovy z kandidátov nižšie.

**Dunajská Streda – kandidáti z OSM** (`python tools/osm/find_hub.py tools/osm/cache/slovakia-latest.osm.pbf 47.94,17.54,48.04,17.72`, 7. 11. 2026). **Objekt s „SPS“ alebo „Slovak Parcel Service“ v názve, prevádzkovateľovi či značke v oblasti nie je.** Najväčšie budovy (OSM id, stred, rozmery, tagy):

| OSM | stred | rozmery | plocha | tagy |
| --- | --- | --- | --- | --- |
| way `1152416066` | 47,99252 / 17,57477 | 384 × 154 m | 55 458 m² | building=yes |
| way `666588016` | 47,98868 / 17,57022 | 312 × 190 m | 47 659 m² | warehouse, „RLS Logisticke Centrum“ |
| way `1152416073` | 47,98637 / 17,56803 | 245 × 151 m | 32 371 m² | building=yes, „Mondelez SR Production“ |
| way `1152416075` | 47,99137 / 17,57236 | 408 × 85 m | 30 437 m² | building=yes |
| way `1152416065` | 47,98722 / 17,57916 | 216 × 161 m | 28 407 m² | building=yes |
| way `839149661` | 47,98513 / 17,61955 | 155 × 120 m | 17 831 m² | industrial |
| way `839149660` | 47,98565 / 17,62092 | 274 × 64 m | 17 604 m² | industrial |
| way `61639879` | 47,98320 / 17,62323 | 194 × 90 m | 17 426 m² | warehouse |
| way `785924304` | 48,00576 / 17,63492 | 169 × 101 m | 13 716 m² | building=yes |
| way `71668849` | 47,96176 / 17,60741 | 158 × 82 m | 11 345 m² | building=yes |

Prekládkové depo kuriérov je pravdepodobne menšie ako tieto haly (Žilina má 127 × 33 m), takže tu nemusí byť vôbec. **Nevyberám, čakám na tvoj výber:** OSM id budovy, alebo súradnice a satelitná snímka `docs/design/satelit-dunajska-streda.png`. Potom skript vypíše budovy v okolí bodu a vyberieme presne.


## Fáza 7d – UI/UX v2 (schválené 8. 11. 2026 s defaultmi)
Vizuálne ciele sú schválené makety: `docs/design/maketa-dispecing/` (README = design systém v2), `docs/design/maketa-login/`, `docs/design/maketa-tien/`. Tieň v 5b/5c nebol postavený podľa makety, teraz je to povinné.

**Pravidlo pre každú obrazovku s maketou:**
- pred kódovaním screenshot súčasného stavu pri 1440 px a tabuľka v `docs/fazy/faza-7d-ui.md`: položka | maketa | teraz | čo zmením,
- po implementácii tá istá tabuľka so stavom ✓/✗ a screenshoty vedľa makety (1440, 1280, 390),
- commit, až keď sú všetky položky ✓. Odchýlku napíšem s dôvodom a čakám na súhlas,
- reviewer kontroluje tabuľku proti screenshotom a maketám, nielen kód.

**Krok 1 – design systém v2** (frontend, ADR-067) *(hotové, menu podľa roly bez sivých položiek schválené: tokeny, komponenty, shell, `/api/shell`, tabuľka v `docs/fazy/faza-7d-ui.md`)*
- Tokeny v `index.css` podľa README makety: pozadie `#f4f4f2`, karta s okrajom 1 px `#e7e6e2` a radius 12, stavy ok/info/warn/danger/neutral, Inter s tabulárnymi číslami, riadok tabuľky 52 px, hlavička 34 px. Primárne tlačidlo čierne, oranžová len na zvýraznenie. Téma Modrá ostane (tie isté tokeny, iná primárna).
- Komponenty v štýle shadcn/ui v `components/ui`, napojené na tokeny: `AppHeader`, `KpiCard` so sparkline, `DataTable` so skupinami a akciami, `StatusBadge`, `DeltaBadge`, `RiskChip`, `AlertItem`, `SegmentedTabs`, `FilterChips`, `StackedBar`, `DayTimeline`, plus `Select`, `DropdownMenu`, `Popover`, `Tooltip`, `Dialog`.
- **Nové závislosti:** len Radix primitíva (balík `radix-ui`, dostupnosť: klávesnica, focus, ARIA). Sparklines a pruhy vlastné SVG, bez Recharts (menší bundle, stačí nám to). Bez `class-variance-authority` a `tailwind-merge`, ostane vlastný malý `cn`.
- `lib/format.ts`: slovenský formát čísel a percent (`88,9 %`, `1 989`), čas `06:06`, relatívny čas (`o 3 h 20 min`, `pred 5 min`) zo simulovaného času. Použije sa všade.
- Shell: bočná lišta podľa makety (sekcie Prevádzka / Systém, odznak pri Bráne, zbalenie na pruh 72 px), horná lišta `AppHeader` (sklad, drobčeky, hľadanie Ctrl K, vlna, živý čas a rýchlosť, alarmy).
- `docs/design/komponenty.md` prepísaný na v2.

**Krok 2 – Depot 5.0 ako produkt pre sieť skladov** (app + frontend, ADR-068) *(hotové)*
- Migrácia `users.home_depot_id` (FK na depots, nullable pre admina), seed: kuriéri podľa skladu (`kurier0N` BUD, `kurierza0N` ZIL, `kurierba0N` BAH), operátor, ochranka a dispečeri BUD. Krok seedu doplní aj existujúcu DB.
- Prepínanie: admin a dispečer smú všetky sklady, operátor, ochranka a kuriér len domovský. Backend stráži sklad pri nakládke, bráne (front, prejazdy, fotka), kuriérovi, tieni a alarmoch (cudzí sklad → 403). HTTP test pre každú rolu.
- `/api/auth/me` vráti domovský sklad a zoznam povolených skladov. Admin nastaví domovský sklad v správe používateľov.
- UI: bez natvrdo písaného „Budimír“. Bočná lišta ukazuje zvolený sklad, prepínač skladu v hornej lište len pre roly, ktoré smú prepínať. Zvolený sklad je v URL (`?depot=`) a pamätá sa. Tabuľa na fasáde tieňa „Depot 5.0 · <SKLAD>“.

**Krok 3 – Login podľa makety** (app + frontend) *(hotové)*
- Verejný endpoint `GET /api/public/login-info` (bez prihlásenia, s rate limitom): sklady (názov, typ, poloha z DB), spojenia siete z dát (smery s cieľovým skladom, pre sklady bez prevádzky prerušovane), stav služieb a príznak demo režimu. App dostane `SIM_CONTROLS_ENABLED` z compose.
- Tmavý panel so schémou siete (SVG z polôh skladov), formulár so zobrazením hesla, chybové stavy: zlé údaje (401), zablokovaný účet (403), veľa pokusov (429 s časom), nedostupný server. Info o 8 h smene.
- Pri demo režime rozbaľovací blok „Demo účty“ pod formulárom, v ostrom režime skrytý.

**Krok 4 – Dispečing podľa makety** (app + frontend) *(hotové, ADR-069)*
- `GET /api/dashboard/history?depot=`: KPI dňa v 30-min bodoch od 15:00 (balíky, naložené, kamióny pri bránach, čítanosť, alarmy) pre sparklines a zmenu.
- Jazdy: taby Odchody / Príchody, filtre Všetky / Diaľkové / Prechody / S rizikom, skupiny „Večerné diaľkové odchody“ a „Ranné prechody“, relatívny čas, nenaložené balíky, „nakládka od“, ML odhad s odchýlkou, riziko (kaskáda, skener), menu akcií na riadku.
- Štruktúrované alarmy (typ, čas, nadpis, čipy faktov, akcie Otvoriť scenár / Detail balíka / Poslať na údržbu / Potvrdiť), balíky podľa smerov (skladané pruhy), časová os dňa 15:00 → 15:00. Doplním, čo API ešte nevracia (fakty alarmu, nakládka od).
- Export dňa: CSV jázd dňa.

**Krok 5 – Digitálny tieň podľa makety** (frontend, ADR-070) *(hotové)*, kontrolný zoznam z README makety, všetko ✓:
- 5a layout: zbalená navigácia 72 px, scéna cez celú plochu bez scrollu pri 1280/1440, horná lišta v jednom riadku, 4 nízke KPI v riadku (pod 1380 px dva), detail 360 px + stĺpec kamery, taby s legendou vpravo dole, sledovanie balíka vľavo dole,
- 5b scéna: kamera izometria zo strany dvora, fasáda diagonálne stredom, strecha zatvorená; farby podľa tabuľky, tri odtiene na objekt, `ContactShadows`; fasáda (rebrovaný plech, oranžová atika, rámy brán, tmavé tabuľky čísel brán, tabuľa „Depot 5.0 · <SKLAD>“, otvorené brány s krabicami); dvor (žlté státia, prerušovaný pruh, závora, vrátnica); kamióny (biele návesy, ťahače tmavé a oranžové), dodávky biele s oranžovým pruhom,
- 5c piny v tvare kvapky, popisky pri hoveri, plávajúce štítky len pre vybraný, degradovaný, prichádzajúci a čakajúci kamión.

**Krok 5d – vnútro skladu** (app + telematika + frontend, ADR-071, spresnené tímom 8. 11. 2026) *(hotové)*. Náčrt skutočnej linky Budimíra: [nacrt-linka-budimir.png](design/nacrt-linka-budimir.png) (schematický, orientácia podľa existujúceho layoutu Budimíra).
- **Budimír – súčasný stav:** kancelária skladníkov pri jednej stene; brány G1 a G2 s rampou (poobedná smena, vykládka prechodov), ďalšia brána G nižšie. Kuriérske brány K1–K4 vedľa seba, každá s krátkym prívodným pásom do zberného pásu, ktorý sa napája na hlavný obeh. Ďalšie ručné vstupy z vozíkov pre kuriérov z opačnej strany budovy (parkujú vzadu), druhé napojenie na obeh z opačnej strany. Hlavný obeh = slučka, skener na nadchode nad horným úsekom slučky. Zo slučky 3 pásy k 3 bránam diaľkových kamiónov (BB, BA, ZA), medzi nimi vyvýšená plošina pre nočné kamióny s teleskopickými pásmi. Jeden výstup „Prechody + KE“ do časti haly vpravo od linky, kde sa balíky pre prechody a košických kuriérov ručne rozhadzujú na ich plochy a brány. Nejasnosti náčrtu (napr. „M“) ako predpoklad v ADR.
- **Budimír – návrh Depot 5.0** (druhý variant layoutu): automatické výstupy zo slučky (výsuvné kolieskové triediče) pre každý prechod a kuriérsky rajón so spádovými žľabmi na odstavné plochy namiesto ručného rozhadzovania; viacstranový skenovací tunel namiesto skenera na nadchode; recirkulácia (neprečítaný balík ide ďalšie kolo, po 2 kolách na stanicu ručného dokódovania pri kancelárii skladníkov); senzory počtu na každom vstupe a výstupe ako kontrolné body.
- **Implementácia:** linka ako graf v dátach layoutu (uzly: vstupy, zberný pás, slučka, tunel / skener, výstupy, žľaby, dokódovanie, plošina; hrany = pásy s dĺžkou a rýchlosťou), dva varianty „súčasný stav“ a „návrh“. Kontrolné body ako zariadenia v db-telemetry (migrácia). Simulátor generuje prechody balíkov cez kontrolné body podľa dĺžky a rýchlosti pásov a podľa variantu (súčasný stav: ručné rozhadzovanie s časom navyše, návrh: automatický výstup), deterministicky s vlastným prúdom RNG. Golden test Budimíra (skeny pri bránach) sa nesmie zmeniť. `parcel_events` dostanú kontrolný bod, časová os balíka ich ukáže.
- **Tieň pri odkrytej streche:** pásy, slučka, nadchod so skenerom, plošina, výstupy, piny kontrolných bodov, balíky po trase (max. 300 inštancií, 60 fps). Prepínač „Súčasný stav / Návrh Depot 5.0“ a panel porovnania (priepustnosť za hodinu, neprečítané, čas od vstupu po odstavnú plochu, ručné manipulácie). Klik na kontrolný bod: priepustnosť za hodinu, čítanosť, neprečítané, front pri dokódovaní. Vyhľadaný balík zvýrazní svoju trasu a aktuálny kontrolný bod.
- **Ostatné sklady:** linku navrhnem primerane veľkosti haly (Žilina a Ivanka menšia slučka alebo rovný pás s výstupmi, Dunajská Streda a Trenčín krátky pás alebo ručné triedenie), z rovnakých dielov, len variant „súčasný stav“. Zapíšem do ADR.
- **Testy** (generovanie prechodov, determinizmus, oba varianty, API kontrolných bodov), ADR, screenshoty vnútra Budimíra v oboch variantoch, `docs/demo.md` (krok s prepínačom variantov).

**Krok 6 – ostatné obrazovky** (Flotila, Nakládka, Brána, Kuriéri, Admin, Tabuľa, Stav systému): nové komponenty, horná lišta a tokeny, layout bez zmeny.

**Krok 7 – kontroly a dokumentácia:** lint, typecheck, testy, tabuľky v `faza-7d-ui.md`, reviewer, `docs/AI-pouzitie.md` (Fáza 7d), README. Commit po krokoch, nepushovať bez potvrdenia.

**Doplnenia tímu pri schválení:**
- Demo účty: len mená a roly, klik vyplní meno, heslá cez API nikdy.
- Dispečing Žiliny a Ivanky: rovnaký layout, obsah podľa skladu. Časová os dňa depa (príchod kamióna, nakládka kuriérov 6:30, odchod kuriérov, večerný odchod), KPI pre depo bez triedenia (balíky z kamióna, na doručenie, doručené). Žiadne prázdne vlny ani nulové karty, ktoré tam nepatria.
- Zabudnuté heslo: len vysvetlenie (reset robí administrátor).
- Ctrl K rešpektuje sklad a rolu ako ostatné API (test).
- Ak chýba čas, vynechať krok 6, nie tieň.
- Poistky: po kroku 2 golden test Budimíra a demo scenáre z `docs/demo.md` ako admin aj dispečer, na konci fázy test z čistého klonu. Screenshoty pre tabuľky v rovnakom stave ako maketa (dispečing `night-cascade` okolo 02:25, tieň `evening-peak` okolo 18:40).

**Otvorené otázky (navrhnutý default, schválené):**
1. *Demo účty na logine:* default zoznam mien a rolí, klik vyplní meno, heslo nie (API heslá neposiela, sú v `.env` a README). Alternatíva: v demo režime aj heslá (pohodlnejšie na obhajobe, ale heslá idú cez verejné API).
2. *Dispečing pre Žilinu a Ivanku* (nemajú vlastné vlny ani odchody): default ten istý layout s ich dátami: prichádzajúce a odchádzajúce diaľkové kamióny, kuriéri (trasy, zastávky), brána, alarmy. Vlny a balíky podľa smerov len tam, kde existujú.
3. *„Zabudnuté heslo?“* z makety: obnova hesla neexistuje, default odkaz otvorí vysvetlenie „heslo obnoví administrátor“, nie falošný formulár.
4. *Hľadanie Ctrl K:* default balík (čiarový kód), ŠPZ, jazda a brána, výsledok otvorí detail balíka, vozidlo vo Flotile alebo tieň.
5. *Poradie:* 1 → 2 → 3 → 4 → 5 → 6. Tieň (krok 5) je najväčší. Ak by nestačil čas, navrhnem orezanie kroku 6, nie tieňa.

## Fáza 8 – prediktívna údržba elektrických dodávok (2. 12. 2026) *(hotové, ADR-072 až 075, docs/fazy/faza-8-udrzba-dodavok.md)*
Zadanie predmetu: dataset (min. 1 000 záznamov), čistenie, analýza, 2 vizualizácie, 2 ML algoritmy s metrikami, aspoň 3 typy opatrení s 2 faktormi, prepojenie s IS (API, frontend, databáza). Schválené s defaultmi:
- dataset Kaggle EVIoT-PredictiveMaint. Pôvodné ciele sú šum, preto sa štítky odvodzujú zo senzorov (používateľ zvolil „re-label“),
- rola údržbár (`udrzbar`), nová 2D stránka `/maintenance` s nabíjacím parkoviskom Budimíra (nie 3D tieň),
- Random Forest vs. HistGradientBoosting, 4 opatrenia (odstavenie, nočný servis, obmedzenie, sledovanie) podľa rizika, nákladov, času a priority.

## Po odovzdaní
- 5d krok 3 (incidenty v živej simulácii), krok 4 okrem prahu 15 min (výber zo zoznamov s predikciou, rezerva do závislých odchodov, nové KPI, horizont ďalšieho dňa, golden testy), krok 6 (e2e Playwright).
- 5d krok 5 okrem uzavretia starých alarmov (deduplikácia, automatické uzatváranie vyriešených).
- 7c (ADR-066): prevádzka **Dunajskej Stredy** (vlastní kuriéri, napájacia jazda Ivanka ↔ DS ráno a večer, brána) a **Trenčína** (kuriéri, napájacia jazda z Ivanky po D1, brána so 7b). Rozmery haly DS z merania tímu a popis Budimíra dodá tím, potom spresniť layout a ADR-064.
- 7c (záverečný reviewer, odporúčané):
  - test aktualizácie z DB pred Fázou 7c s už naplánovaným dňom (kroky `depot-ops:*`, `couriers-depots:*`),
  - stĺpec sklad pri prejazdoch v db-telemetry (migrácia `009`),
  - počet pripravených balíkov pri kuriérskych bránach Žiliny a Ivanky (dnes 0, balíky majú smer ZA / BA),
  - cieľ smeru ZA pri zmene stredu haly Žiliny (krok `depot-ops` ho nastaví len raz),
  - limit áut na dvore v tieni pre každý sklad zvlášť.
- 7c krok 3a: ulice okolo Žiliny, Ivanky, Dunajskej Stredy a Trenčína v offline cestnej sieti (`build_osm_data.py`, rovnaký postup ako Košice), overiť, že trasy Budimíra sa nezmenili. Dovtedy dodávky mimo Košíc jazdia po hlavných cestách.
- *(hotové vo Fáze 7c)* 7b bod 5: layouty skladov Budimír, Ivanka pri Dunaji a Žilina (rampy, státia, parkovanie dodávok v tieni aj vo Flotile).
  - Satelitné snímky tímu v `docs/design/` zatiaľ nie sú.
  - Žilina v OSM (`python tools/osm/find_hub.py tools/osm/cache/slovakia-latest.osm.pbf 49.16,18.62,49.28,18.86`, 7. 11. 2026):
    - jediný objekt s „Slovak Parcel Service“ je **areál** way `810621382` (`landuse=industrial`, stred 49,18727 / 18,84900, 160 × 108 m),
    - v areáli leží celá jediná budova: way `321455829` (`building=industrial`, bez názvu, stred 49,18703 / 18,84911, 127 × 33 m, 2 919 m², dlhá strana ~73°). Je to **kandidát na halu skladu**. Podľa tímu (satelitná snímka): **rampy na západnej dlhej strane, administratívna časť na južnom konci**,
    - ostatné veľké budovy v oblasti (napr. `810621390` ~0,3 km juhovýchodne, haly 3–4 km severozápadne) nie sú v areáli SPS a za kandidátov ich nepovažujeme.
- 7b bod 2: kratšie trasy kuriérov pri oknách (okná ponúkať podľa plánovanej trasy, alebo 2-opt na pozadí). Dnes +82 % km a väčšina návratov po 15:00 (ADR-062).
- Fáza 5b okrem `/courier`: UX review všetkých obrazoviek, `/shadow` podľa makety, `/board` pri 390 px, nové screenshoty Fázy 4.

## Fáza 5d – Simulácia a testovanie (pred Fázou 5b)
Problém: scenár „čo ak“ v praxi veľmi nefunguje. Testovať konkrétne situácie je pracné (čakanie na 15:00, skoky bez dát) a v areáli sa nahromadilo 260+ aktívnych alarmov (4. 11. 2026: 202 `wrong_direction` a 81 `cascade_delay` od 25. 10.).

0. **Diagnóza ako prvý krok, bez opráv:** zistiť, prečo scenár nefunguje.
   - Overiť ho v rôznych časoch (10:00, 15:45, 18:30, 02:00, 05:45) a so všetkými typmi zásahov.
   - Výsledky dať do tabuľky (čas, zásah, očakávané, skutočné, príčina) a zastaviť sa.
1. **Ovládanie času** (admin, API telematiky):
   - skok na ľubovoľný čas HH:MM, nielen predvoľby,
   - dva režimy skoku:
     - „preskočiť“ (dnešné správanie, ADR-025),
     - „pretočiť s dátami“ (rýchlo dosimuluje preskočený úsek, aby skeny, prejazdy a alarmy nadväzovali),
   - pauza a krok +5 / +15 / +60 min,
   - „čistý reset dňa“: zmaže alarmy, okná údržby, presuny jázd a zásahy, vráti seed a začne deň znova.
2. **Situácie**, teda pomenované deterministické predvoľby (seed + čas + vložené udalosti), načítané jedným klikom do pár sekúnd:
   - Večerná vlna – špička (18:30), Nočné kamióny s kaskádou (02:10), Ranné odchody (05:45), Kuriéri ráno (07:20), Degradácia skenera LD-05, Mimo vlny (10:00).
   - **Pokojná noc (`calm-night`)**: v pláne nie je žiadna kaskáda (bez zaručenej poruchy), aby scenár ukázal, ako kaskáda vznikne (napr. meškanie nočného BA).
   - Dostupné v admine, cez API a cez URL (`?situation=evening-peak`), aby ich používal aj skript na screenshoty, e2e testy a demo na obhajobe.
   - Rovnaká situácia musí dať vždy rovnaké čísla (test).
3. **Vkladanie incidentov do živej simulácie** (nie do what-if), na demo a testy:
   - meškanie jazdy o X min,
   - skener degradovaný alebo offline,
   - balík v zlom smere,
   - neznáma ŠPZ na bráne,
   - porucha dverového senzora,
   - nezastihnutí zákazníci.

   Každý zásah sa zaloguje, je viditeľný v admine a čistý reset ho vráti.
4. **Oprava scenára „čo ak“:**
   - funguje v každom čase; keď v horizonte nie sú budúce jazdy, UI to jasne povie a ponúkne horizont ďalšieho dňa,
   - jazdu a zariadenie vyberáš zo zoznamu, nie písaním,
   - výsledok je tabuľka plán vs. scenár s rozdielom a zvýraznením v scéne,
   - golden testy: každý typ zásahu v 2–3 situáciách s očakávaným smerom zmeny KPI,
   - *hotfix pred krokom 1:* validácia `read_rate` a `move_trip` (400) opravená, HTTP test pre každý typ zásahu,
   - **oneskorený prechod** je odchod viac ako 15 min po pláne. Prah je v konfigurácii, aby náhodné prevádzkové meškanie nenasýtilo KPI,
   - panel ukazuje **rezervu do závislých odchodov** („rezerva 3 h 05 min“),
   - **nové KPI:** meškanie diaľkových odchodov a balíky, ktoré nestihnú svoj odchod,
   - **výber jazdy** ukazuje predikovaný čas (nočný BA ~06:05). Prebehnuté jazdy sa v zozname nezobrazujú.
5. **Hygiena alarmov:**
   - deduplikácia a automatické uzatváranie vyriešených alarmov,
   - situácie štartujú bez starých alarmov,
   - KPI nesmie ukazovať stovky alarmov z minulých dní.
6. **E2E testy:** Playwright na hostovi ako dev závislosť frontendu, nie nový kontajner (ostávajú 4).
   - Pre každú situáciu načítať hlavné obrazovky ako správna rola.
   - Overiť, že v konzole nie sú chyby a že stránka nepreteká pri 1280 / 1440 / 390 px, a urobiť screenshoty.
   - Jeden príkaz typu `npm run e2e`, postup v README.

**Schválené s plánom 5d (defaulty otvorených otázok OK) a doplnenia tímu:**
- *Krok 0 hotový:* diagnóza je v [docs/fazy/faza-5d-diagnoza.md](fazy/faza-5d-diagnoza.md).
- **Replay:**
  - najprv zmerať, kde je úzke hrdlo,
  - prednosť má dávkový interný endpoint v app (hromadný insert) pred štartovacou snímkou,
  - snímka len ako automatická cache s kľúčom (seed, situácia, verzia kódu), nie ručne udržiavaný súbor.
- **Krok +N min a replay o N min sú rovnaký kód.** Test: step 60 == replay 60 (rovnaké skeny).
- **E2E `/track`:** token sa po načítaní situácie vytiahne z admin API notifikácií. Tokeny sa nerobia deterministické (ADR-042).
- **README:** veta, že v ostrom režime sa nastavuje `SIM_CONTROLS_ENABLED=false` (krok 1).
- **Staré alarmy** sa uzavrú (audit ostane), nezmažú sa. Čistý reset maže len alarmy aktuálneho dňa.
- **`SIM_CONTROLS_ENABLED=false`** vypne ovládanie času, situácie aj incidenty. Scenár „čo ak“ nie.
- **Horizont ďalšieho dňa vo what-if:** plán a manifesty D+1 vygeneruje app rovnakým seedom cez interné API, len na čítanie. Konečné rozhodnutie v kroku 4 podľa diagnózy.

**Pravidlá:**
- Ovládanie simulácie je len pre admina. V ostrom režime sa vypína premennou `SIM_CONTROLS_ENABLED`.
- Determinizmus simulátora ostáva.
- ADR pre situácie, režimy skoku a e2e.
- Commit po krokoch, reviewer po krokoch 1–4.

## Fáza 5b – UX review (po Fáze 5)
- **Vizuálny cieľ pre `/shadow` je schválená maketa [docs/design/maketa-tien/](design/maketa-tien/README.md)** (README + PNG). V 5b sa digitálny tieň upraví podľa nej. Reviewer porovnáva screenshot s `tien-maketa.png`, nie s `reference.png`. Showcase čas je situácia „Večerná vlna – špička“ z Fázy 5d.
- Prejsť všetky obrazovky za každú rolu a urobiť screenshoty pri 3 šírkach. Spísať zoznam problémov a opraviť ich.
- Osobitne skontrolovať:
  - `/board`: čitateľný na veľkom displeji z diaľky,
  - `/loading`: veľké prvky a výrazný alarm,
  - `/courier` a `/track`: plne použiteľné na mobile.
- Nájdené pri upgrade na React 19 (nesúvisí s ním): `/board` pri 390 px vodorovne preteká o ~150 px (tabuľa jázd).
- Nafotiť znova screenshoty Fázy 4 (ešte ukazujú „DepoTrack“ a „Digitálne dvojča“).

## Fáza 7 – doplnky
- **Offline PMTiles výrez SR** ako záloha mapového podkladu pre obhajobu bez internetu: súbor servíruje app, ostávajú 4 kontajnery (ADR-040).
- **Deprecation warning v testoch app** (Starlette `TestClient` nad `httpx`): odsúhlasené vyriešiť až vo Fáze 7.

## Otvorené otázky (zatiaľ nerozhodnuté)
- **Simulácia kuriérov na mape:** dodávky už jazdia po uliciach vo `/fleet` (Fáza 4). Upresniť s tímom, čo konkrétne chýba (napr. viditeľnejší pohyb, zastávky, prehrávanie dňa).
- ~~Limit pre platný token na `/api/track`~~ → rozhodnuté pred Fázou 5: **60/min na token** (ADR-042), hodnota je v `.env`.
- ~~„SPS“ mimo UI textov~~ → rozhodnuté pred Fázou 5 (ADR-044): prefix `DP` pre nové dni, SMS „Depot 5.0:“, kontext SPS ostáva v `docs/PROMPT.md` a v starších ADR ako história. Tím to môže zmeniť.
- **3D stack pre Fázu 5:**
  - R3F 9 a drei 10 vyžadujú React 19, projekt je na React 18. Možnosti:
    - upgrade na React 19,
    - R3F 8 a drei 9 (kompatibilita s three 0.186 neoverená).
  - Zdieľaná knižnica pre mapu potrebuje most R3F ↔ MapLibre custom layer. Možnosti:
    - `react-three-map`, ktorý vyžaduje `react-map-gl` (dnešný `MapView` používa čistý maplibre-gl),
    - vlastný most cez R3F `createRoot` (zadanie však žiada nevymýšľať vlastné).
- **Jednorazová chyba v testoch app:**
  - pri behu podmnožiny testov raz padol `test_depots` s `cache lookup failed for type`,
  - celý beh aj beh z čistého klonu prešli,
  - sledovať, či sa zopakuje.

## Pravidlá práce
- `docker compose down -v` ani mazanie volumes sa nespúšťa bez výslovného súhlasu.
