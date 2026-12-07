# Depot 5.0

Prototyp informačného systému (WMS) pre prekládkové depo kuriérskej spoločnosti v Budimíri pri Košiciach
s hubom v Bratislave. Školský tímový projekt na predmet AISPU. Proces depa je reálny, všetky dáta sú simulované.
V kóde sa projekt volá `depotrack`.

- Zadanie: [docs/PROMPT.md](docs/PROMPT.md)
- Rozhodnutia: [docs/decisions.md](docs/decisions.md)
- Vysvetlenia po fázach: [docs/fazy/](docs/fazy/)
- Doplnky k plánu: [docs/plan-doplnky.md](docs/plan-doplnky.md), vizuálny cieľ: [docs/design/](docs/design/)

## Architektúra

| Služba | Technológia | Kde beží |
| --- | --- | --- |
| `app` | Python 3.12, FastAPI. Hlavný backend, servíruje aj frontend (React) | kontajner, port 8000 |
| `telematics` | Node.js 22 LTS, TypeScript, Fastify. Simulátor a telemetria | kontajner, port 8080 |
| `db-wms` | PostgreSQL 16, obchodné dáta | kontajner, 127.0.0.1:5433 |
| `db-telemetry` | PostgreSQL 16, telemetria | **Azure Database for PostgreSQL** (predvolené), alebo kontajner v profile `local` (127.0.0.1:5434) |

Jedna databáza je v Azure (požiadavka učiteľa), druhá lokálne. Prečo práve telemetria a ako prepnúť, vysvetľuje ADR-056 a časť [Azure](#azure-db-telemetry-v-azure-database-for-postgresql).

## Spustenie

Potrebuješ Docker Desktop (alebo Docker Engine s Compose v2).

```bash
cp .env.example .env          # pri prvom spustení; hodnoty change-me zmeň
docker compose up --build     # .env.example štartuje offline (lokálna db-telemetry, profil local)
# Azure: v .env nastav TELEMETRY_DATABASE_URL a COMPOSE_PROFILES= (prázdne), časť Azure nižšie
```

| Adresa | Čo |
| --- | --- |
| http://localhost:8000 | aplikácia |
| http://localhost:8000/api/docs | OpenAPI hlavného backendu |
| http://localhost:8080/docs | Swagger telematiky |

Databázy v DBeaveri: host `localhost`, port `5433` (wms) / `5434` (telemetry v profile `local`), meno a heslo podľa `.env`. Azure DB: host `<server>.postgres.database.azure.com`, port 5432, SSL `require`.

## Azure: db-telemetry v Azure Database for PostgreSQL

Telemetria (skeny, GPS, merania, stav simulátora) beží v **Azure Database for PostgreSQL – Flexible Server**. Server si vytvoríš sám, telematika sa k nemu pripojí cez `TELEMETRY_DATABASE_URL`. Pri štarte si sama vytvorí tabuľky (migrácie `telematics/sql`, ADR-012).

**Portál (portal.azure.com):**
1. *Create a resource → Azure Database for PostgreSQL → Flexible server*.
2. *Basics:*
   - resource group napr. `rg-depot50`, server name napr. `dp-telemetry-<meno>`, region *Germany West Central* alebo *West Europe*,
   - *PostgreSQL version* **16**,
   - *Workload type* Development, *Compute + storage* **Burstable, Standard_B1ms**, 32 GiB,
   - *Authentication* PostgreSQL authentication only, admin `telematics` a silné heslo.
3. *Networking:* Public access, **Add current client IP address**. Ak ide o iný počítač, pridaj jeho verejnú IP. SSL (`require_secure_transport`) nechaj zapnuté.
4. *Review + create*. Po vytvorení otvor *Databases → Add* a vytvor databázu `depotrack_telemetry`.

**az CLI (to isté):**

```bash
az login
az group create -n rg-depot50 -l germanywestcentral
az postgres flexible-server create -g rg-depot50 -n dp-telemetry-<meno> -l germanywestcentral \
  --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 16 \
  --admin-user telematics --admin-password '<silne-heslo>' --public-access <tvoja-verejna-IP>
az postgres flexible-server db create -g rg-depot50 -s dp-telemetry-<meno> -d depotrack_telemetry
# ďalšia IP (napr. škola):
az postgres flexible-server firewall-rule create -g rg-depot50 -n dp-telemetry-<meno> \
  -r skola --start-ip-address <IP> --end-ip-address <IP>
# keď sa nepoužíva (šetrí kredit): az postgres flexible-server stop -g rg-depot50 -n dp-telemetry-<meno>
```

**`.env`:**

```bash
TELEMETRY_DATABASE_URL=postgres://telematics:<heslo>@dp-telemetry-<meno>.postgres.database.azure.com:5432/depotrack_telemetry?sslmode=require
COMPOSE_PROFILES=
```

Špeciálne znaky v hesle zakóduj (`@` → `%40`, `#` → `%23`). `sslmode=require` overí certifikát servera (Azure používa verejné CA). Len ak by overenie zlyhalo, `sslmode=no-verify` spojenie stále šifruje.

Potom `docker compose up -d --build telematics app`. Na **http://localhost:8000/system** má telematika pri databáze *Azure Database for PostgreSQL · TLS · N ms* a stav *OK*.

- Nová databáza znamená nový stav simulátora, simulácia začne dnes o `SIM_START_TIME`. Ak už lokálne prebehli neskoršie simulované dni, nastav pri prvom štarte `SIM_START_DATE` na deň po poslednom (napr. `SIM_START_DATE=2027-03-13 docker compose up -d telematics`). Hodiny sa posunú vpred a WMS nedostane už odohraný deň. Známy stav dňa potom pripravíš situáciou (napr. `?situation=evening-peak`).
- Prepnutie späť na offline: `COMPOSE_PROFILES=local`, `TELEMETRY_DATABASE_URL=` (prázdne), `docker compose up -d`.
- Testy (vitest, pytest) Azure nepotrebujú, bežia proti pamäťovému úložisku a lokálnej db-wms.

Zastavenie: `docker compose down`. Zmazanie dát: `docker compose down -v`.

## Prihlasovacie údaje

Používatelia vzniknú pri prvom štarte (seed). Heslá sa berú z `.env`, v kóde nie sú.
Predvolené hodnoty v `.env.example` slúžia **len na vývoj a demo**.

| Používateľ | Rola | Heslo (premenná v `.env`) | Predvolené v `.env.example` |
| --- | --- | --- | --- |
| `admin` | Administrátor | `SEED_ADMIN_PASSWORD` | `admin-demo-2026` |
| `dispecer` | Dispečer, ranná zmena (Jana Horváthová) | `SEED_DISPATCHER_PASSWORD` | `dispecer-demo-2026` |
| `dispecer2` | Dispečer, poobedná zmena (Michal Fedor) | `SEED_DISPATCHER_PASSWORD` | `dispecer-demo-2026` |
| `dispecer3` | Dispečer, nočná zmena (Zuzana Molnárová) | `SEED_DISPATCHER_PASSWORD` | `dispecer-demo-2026` |
| `operator` | Operátor nakládky | `SEED_OPERATOR_PASSWORD` | `operator-demo-2026` |
| `ochranka` | Ochranka | `SEED_SECURITY_PASSWORD` | `ochranka-demo-2026` |
| `udrzbar` | Údržbár elektrických dodávok, Budimír (Fáza 8) | `SEED_MAINTENANCE_PASSWORD` | `udrzbar-demo-2026` |
| `kurier01` … `kurier08` | Kuriér, Budimír (Košice) | `SEED_COURIER_PASSWORD` | `kurier-demo-2026` |
| `kurierza01` … `kurierza04` | Kuriér, Žilina | `SEED_COURIER_PASSWORD` | `kurier-demo-2026` |
| `kurierba01` … `kurierba03` | Kuriér, Ivanka pri Dunaji (Bratislava-východ, Senec) | `SEED_COURIER_PASSWORD` | `kurier-demo-2026` |

Heslá sa nastavujú len pri prvom seede. Neskôr ich mení admin v aplikácii, alebo treba spustiť
`docker compose down -v`, ktoré zmaže všetky dáta.

## Obrazovky

| Adresa | Kto | Čo |
| --- | --- | --- |
| http://localhost:8000/ | dispečer, admin | Dispečing |
| http://localhost:8000/loading | operátor, admin | Nakládka pri bránach |
| http://localhost:8000/fleet | dispečer, admin | Flotila na mape |
| http://localhost:8000/shadow?depot=BUD | dispečer, ochranka, admin | Digitálny tieň: 3D hala naživo s plávajúcimi panelmi, brány so senzormi, panely zariadení a kamiónov, hľadanie balíka, scenár „čo ak“ a akcie (dispečer) |
| http://localhost:8000/board?key=tabula-demo-2026 | verejné (kľúč `BOARD_KEY`) | Tabuľa príchodov a odchodov |
| http://localhost:8000/gate | ochranka, admin | Brána: fotka vozidla → typ a ŠPZ (model), rozhodnutie pravidiel, front „Čaká na ochranku“ (povoliť / zamietnuť s dôvodom, overiť kamión), audit prejazdov, povolené externé ŠPZ |
| http://localhost:8000/maintenance | údržbár, admin | Údržba elektrických dodávok: nabíjacie parkovisko naživo (nabitie, nabíjanie, riziko poruchy), detail dodávky so senzormi a 24 h histórie, opatrenia na schválenie, záložka *Model a dáta* (porovnanie Random Forest a HistGradientBoosting, 2 vizualizácie datasetu; [docs/fazy/faza-8-udrzba-dodavok.md](docs/fazy/faza-8-udrzba-dodavok.md)) |
| http://localhost:8000/courier | kuriér (dispečer len náhľad), admin | Mobilná appka kuriéra (na PC v ráme telefónu): nakládka, simulovaný Bluetooth skener, zastávky s typom doručenia a oknom, mapa, „Doručené“ / „Nezastihnutý“. Na telefóne cez `http://<IP PC>:8000/courier` ([docs/demo.md](docs/demo.md)) |
| http://localhost:8000/track/&lt;token&gt; | verejné (odkaz zo SMS) | Sledovanie zásielky pre zákazníka (mobil) |
| http://localhost:8000/admin | admin | Používatelia, smery, zariadenia, simulácia, simulované SMS |
| http://localhost:8000/system | všetci | Stav systému a živý WebSocket |

Téma (Oranžová / Modrá) sa prepína v hornej lište.

Mapa Flotily: `/fleet?view=BUD` otvorí priblížené depo Budimír s 3D halou, `/fleet?plate=KE-102LH` vybrané vozidlo.

Sledovanie zásielky: kuriéri nakladajú ráno od 6:30 (v admine situácia *Kuriéri ráno*, 06:55). Každý balík naskenovaný do dodávky „pošle“ zákazníkovi SMS s odkazom `/track/<token>`. Odkazy sú v *Administrácia → Notifikácie* (tlačidlo „Otvoriť“).
Platný odkaz zvládne 60 požiadaviek za minútu (asi 5 otvorených okien), neplatné odkazy sú obmedzené na 10 za minútu z jednej IP (ADR-042). Za reverznou proxy nastav `FORWARDED_ALLOW_IPS`.

Digitálny tieň: `/shadow?depot=BUD&door=LD-02` otvorí panel kamióna, `&device=DOCK-SCN-02` panel skenera, `&fps=1` ukáže fps scény. Demo za 2 minúty je v [docs/fazy/faza-5-digitalny-tien.md](docs/fazy/faza-5-digitalny-tien.md), tieň v2 (layout, brány so senzormi, GLTF modely, hub Ivanka) v [docs/fazy/faza-5c-tien-v2.md](docs/fazy/faza-5c-tien-v2.md). `/shadow?depot=BAH` je hub v Ivanke pri Dunaji, `ZIL` Žilina, `DS` Dunajská Streda, `TN` Trenčín (sklady v [docs/fazy/faza-7c-sklady.md](docs/fazy/faza-7c-sklady.md)). Tlačidlo *Odkryť strechu* ukáže triediacu linku a v Budimíre prepínač *Súčasný stav / Návrh Depot 5.0* (ADR-071).

**Digitálny tieň, nie dvojča:** 3D pohľad automaticky zrkadlí realitu (skeny, vozidlá, zariadenia), ale do fyzického sveta zasahuje len cez rozhodnutia človeka v bežných obrazovkách WMS. Rozdiel model / tieň / dvojča vysvetľuje ADR-045.

## Mapy a geodáta

- Mapový podklad: [OpenFreeMap](https://openfreemap.org) (štýl Positron, © OpenMapTiles), dáta **© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)**. Podklad potrebuje v prehliadači internet.
- Cestná sieť a adresy pre simuláciu sú odvodené z OpenStreetMap (ODbL 1.0) a sú uložené v repozitári. Postup výroby je v [tools/osm/README.md](tools/osm/README.md). Za behu systém nič zo siete nesťahuje.
- 3D modely v digitálnom tieni (dodávka, autá, krabice): [Kenney](https://kenney.nl) Car Kit 3.1 a Factory Kit 3.0, licencia CC0 ([frontend/public/models/LICENSE.txt](frontend/public/models/LICENSE.txt)).
- Sklady (layout haly a areálu z OSM, ADR-064):

  | Kód | Sklad | Prevádzka v simulácii |
  | --- | --- | --- |
  | BUD | Budimír (prekládkové depo pri Košiciach) | plná: večerná a nočná vlna, 8 kuriérov |
  | BAH | Ivanka pri Dunaji („hub Bratislava“) | kamióny BA, brána, 3 kuriéri Bratislava-východ a Senec (ADR-066) |
  | ZIL | Žilina | kamióny ZA, brána, 4 kuriéri (ADR-065) |
  | DS | Dunajská Streda | len layout a zaparkované dodávky (ADR-066) |
  | TN | Trenčín | len layout a zaparkované dodávky (ADR-066) |

  Obmedzenia: offline cestná sieť má ulice len okolo Košíc, dodávky Žiliny a Ivanky jazdia po hlavných cestách. Strany a počty rámp sú z poznámok tímu podľa satelitu, predpoklady sú v layoute (`source.assumed`). Hala v Dunajskej Strede je v OSM len čiastočne.

## Simulácia

Telematika simuluje deň depa so zrýchleným časom (predvolene 60×, štart 15:00). Pri rovnakom
`SIM_RANDOM_SEED` sa deň odohrá rovnako. V predvolenom scenári je vždy porucha nočného kamióna,
ktorá spustí kaskádové varovanie, a degradácia skenera `DOCK-SCN-02`.

Ovládanie (admin): Swagger na http://localhost:8080/docs, autorizácia `Bearer <ticket>`. Ticket
vydá `POST /api/auth/ws-ticket` po prihlásení a platí 60 s.

| Akcia | Volanie |
| --- | --- |
| čas, rýchlosť, seed | `GET /sim/clock` (verejné) |
| pauza / pokračovanie | `POST /sim/clock/pause`, `POST /sim/clock/resume` |
| rýchlosť | `PUT /sim/clock/speed {"speed": 600}` |
| skok na ľubovoľný čas, bez dát (preskočí) | `POST /sim/clock/jump {"to": "18:30"}` |
| skok s dátami (rýchlo dosimuluje úsek, ADR-053) | `POST /sim/clock/jump {"to": "18:30", "mode": "replay"}` |
| krok o N minút s dátami (+5 / +15 / +60) | `POST /sim/clock/step {"minutes": 15}` |
| čistý reset dňa (seed z .env, bez údržby, presunov a alarmov dňa) | `POST /sim/reset` |
| situácie (zoznam, načítanie: čistý reset + pretočenie do času, ADR-054) | `GET /sim/situations`, `POST /sim/situations/evening-peak` |
| zmena seedu (deň znova od 15:00) | `PUT /sim/seed {"seed": 7}` |
| deň znova od 15:00 | `POST /sim/restart-day` |
| prehľad scenára (meškania, porucha) | `GET /sim/scenario` |
| vypnúť / zapnúť / opraviť zariadenie | `PUT /sim/devices/DOCK-SCN-05 {"enabled": false}`, `{"repair": true}` |

**Situácie na demo:** `evening-peak` (18:30), `night-cascade` (02:10), `calm-night` (23:30, bez kaskády v pláne), `morning-departures` (05:45), `couriers-morning` (06:55), `scanner-ld05` (06:00), `off-wave` (10:00). Načítajú sa v *Administrácia → Simulácia → Situácie* alebo odkazom pre admina, napr. http://localhost:8000/shadow?depot=BUD&situation=evening-peak. Rovnaká situácia dá vždy rovnaké čísla.

Ovládanie simulácie je len pre admina. **V ostrom režime nastav `SIM_CONTROLS_ENABLED=false`**: všetky ovládacie endpointy vrátia 403 a admin UI ich skryje. Scenár „čo ak“ funguje ďalej.

Príklad s curl je v [docs/fazy/faza-2-telematika.md](docs/fazy/faza-2-telematika.md#ako-to-overiť).

História pre tréning ML (6 mesiacov jázd a metrík skenerov do `ml/data/`, mimo git):
```bash
cd telematics && npm ci && npm run gen:history -- --days 180 --out ../ml/data
```

## Nasadenie v Azure

Aplikácia beží aj v Azure (Container Apps + Azure Database for PostgreSQL, región Spain Central):

**https://depot-app.ashystone-b52d08aa.spaincentral.azurecontainerapps.io**

| Používateľ | Rola | Heslo (Azure) |
| --- | --- | --- |
| `admin` | Administrátor | `9BCKq7DSJLOu` |
| `dispecer`, `dispecer2`, `dispecer3` | Dispečer (ranná, poobedná, nočná zmena) | `qG7QUFVH923s` |
| `operator` | Operátor nakládky | `vST8ult9STBN` |
| `ochranka` | Ochranka | `KwEU4JZhLdyT` |
| `kurier01` … `kurier08`, `kurierza01` … `kurierza04`, `kurierba01` … `kurierba03` | Kuriér | `dDXAWwOLAVME` |
| `udrzbar` | Údržbár elektrických dodávok | `52uDICrmFeeZ` |

Heslá platia len pre Azure, lokálne sú demo heslá z `.env`. Sú tu kvôli prezentácii: pred odovzdaním alebo zverejnením repozitára ich zmeň (admin v *Administrácia → Používatelia*).

| Zdroj (resource group `rg-depot50`) | Názov |
| --- | --- |
| Container Apps | `depot-app`, `depot-telematics` (každá 1 replika) |
| PostgreSQL Flexible Server B1ms | `depot50-pg-0otaze-es` (databázy `depotrack_wms`, `depotrack_telemetry`) |
| Container Registry | `depot50acr0otaze` |

Nová verzia: lokálne `docker compose build`, potom `az acr login -n depot50acr0otaze`, `docker tag` + `docker push` image do registra a `az containerapp update -g rg-depot50 -n depot-app --image depot50acr0otaze.azurecr.io/depot-app:<verzia>` (rovnako `depot-telematics`). Študentské predplatné nepovoľuje `az acr build`.
Šetrenie kreditu: `az containerapp update … --min-replicas 0 --max-replicas 0` pre obe aplikácie a `az postgres flexible-server stop -g rg-depot50 -n depot50-pg-0otaze-es`.

## Dataset prediktívnej údržby dodávok (Fáza 8)

Modul *Údržba dodávok* sa učí na verejnom datasete:

| | |
| --- | --- |
| Zdroj | Kaggle [EVIoT-PredictiveMaint](https://www.kaggle.com/datasets/datasetengineer/eviot-predictivemaint-dataset) (autor datasetengineer) |
| Licencia | CC BY-NC-SA 4.0 (nekomerčné použitie, uviesť zdroj) |
| Súbor | `EV_Predictive_Maintenance_Dataset_15min.csv`, 89 MB |
| Obsah | 175 393 riadkov po 15 minútach (2020–2024), 24 senzorov (batéria, motor, brzdy, pneumatiky, prostredie, jazda) a 5 cieľov (porucha, RUL, TTF, zdravie komponentu, typ údržby) |

**Súbor nie je v gite** (veľkosť, licencia). Stiahni ho z Kaggle (treba prihlásenie) do `ml/data/`.
Natrénovaný model (`ml/artifacts/van_model.joblib`) a grafy (`docs/ml/`) v repozitári sú, takže aplikácia beží aj bez datasetu.

Pretrénovanie:

```bash
pip install -r ml/requirements-host.txt
python ml/ev_prepare.py        # čistenie, analýza, 2 grafy
docker compose run --rm --no-deps -u root -v "$PWD/ml:/app/ml" app python ml/train_ev.py   # Git Bash: MSYS_NO_PATHCONV=1 a $(pwd -W)
docker compose build app
```

**Dôležité zistenie:** pôvodné cieľové premenné datasetu nezávisia od senzorov (|r| < 0,01, oba modely na nich ROC-AUC 0,50). Štítky sa preto odvodzujú zo senzorov zdokumentovaným pravidlom.
Po čistení ostáva 175 392 riadkov. Výsledok na teste (rok 2024): HistGradientBoosting F1 0,75, ROC-AUC 0,94, MAE zostávajúcej životnosti 22 dní. Random Forest dosahuje F1 0,74 a MAE 23 dní.
Podrobnosti: [ml/README.md](ml/README.md#5-prediktívna-údržba-elektrických-dodávok-fáza-8), ADR-072 až 075 a [docs/fazy/faza-8-udrzba-dodavok.md](docs/fazy/faza-8-udrzba-dodavok.md).

## Vývoj a testy

```bash
# app: testy, lint, typy (v kontajneri, potrebuje db-wms;
# testy si vytvoria vlastnú databázu depotrack_test, dáta aplikácie nemenia)
docker compose run --rm app pytest
docker compose run --rm --no-deps app sh -c "ruff check . && ruff format --check . && mypy src"

# telematics
cd telematics && npm ci && npm run typecheck && npm run lint && npm test

# frontend (dev server s hot reloadom, /api sa proxuje na localhost:8000)
cd frontend && npm ci && npm run dev
```

## Stav fáz

- [x] Fáza 0: kostra (4 kontajnery, healthchecky, hello endpointy, frontend z `app`)
- [x] Fáza 1: dáta a auth (schémy, migrácie, seed, sessions, RBAC, správa používateľov)
- [x] Fáza 2: telematika (hodiny, deterministický simulátor, WebSocket s ticketom, REST medzi backendmi, kaskáda)
- [x] Fáza 3: design systém (témy Oranžová / Modrá) + jadro WMS (dispečing, nakládka, flotila, tabuľa ETA, detail balíka, admin simulácie)
- [x] Fáza 3b: MapLibre mapa, 3D sklady, depo Budimír + hub Bratislava, offline routing po reálnych cestách
- [x] Fáza 4: zákazník a kuriér (trasy kuriérov po uliciach, sledovanie zásielky so súkromím, `/courier`, simulované SMS)
- [x] Pred Fázou 5: názov Depot 5.0, digitálny tieň (`/shadow`), nový rate limit sledovania
- [x] Fáza 5: digitálny tieň (React 19 + R3F scéna, panely, scenáre „čo ak“, akcie WMS zo scény, údržba skenerov)
- [x] Fáza 5c: digitálny tieň v2 (layout podľa referencie, scéna v2, brány so senzormi, GLTF modely Kenney, hub v Ivanke)
- [x] Fáza 5d (skrátená): ovládanie času s replayom, situácie, hotfix scenára „čo ak“, hygiena alarmov
- [x] Azure: db-telemetry v Azure Database for PostgreSQL (ADR-056)
- [ ] Fáza 5b: UX review (všetky obrazovky, 3 šírky)
- [x] Fáza 6: ML (predikcia meškania, prediktívna údržba skenerov, brána YOLOX + OCR, IoT skener; ml/README.md)
- [ ] Fáza 7: dokončenie
- [x] Fáza 7b: demo (brána s pravidlami a ochrankou, mobilná appka kuriéra, 3 dispečeri, ranná nakládka)
- [x] Fáza 7c: sklady (layouty 5 skladov z OSM, prevádzka Žiliny a Ivanky, brána každého skladu)
- [x] Fáza 7d: UI/UX v2 podľa makiet (design systém, sieť skladov, login, dispečing, tieň) a vnútro skladu (triediaca linka, kontrolné body, návrh Depot 5.0; [docs/fazy/faza-7d-ui-v2.md](docs/fazy/faza-7d-ui-v2.md))
- [x] Fáza 8: prediktívna údržba elektrických dodávok (dataset Kaggle EVIoT, 2 algoritmy, opatrenia, rola údržbár, parkovisko s nabíjačkami; [docs/fazy/faza-8-udrzba-dodavok.md](docs/fazy/faza-8-udrzba-dodavok.md))
