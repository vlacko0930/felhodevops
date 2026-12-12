# LinkPulse — Architektúra

## Áttekintés

A LinkPulse egy URL-rövidítő szolgáltatás aszinkron link-ellenőrzéssel. A felhasználó beküld egy URL-t, az API rövid kódot ad, a worker pedig a háttérben ellenőrzi a cél URL elérhetőségét és kinyeri az oldal címét.

## Architektúra diagram (Mermaid)

```mermaid
flowchart LR
    U[Felhasználó / Kliens] -->|HTTP :8080| N[Nginx reverse proxy]
    N --> A[FastAPI API]

    A -->|SQL| P[(PostgreSQL)]
    A -->|RPUSH queue| R[(Redis)]
    A -->|/metrics| PR[Prometheus]
    PR --> G[Grafana]

    W[Python async worker] -->|BLPOP queue| R
    W -->|SELECT/UPDATE| P
    W -->|HTTP GET| T[Cél weboldal]

    subgraph Observability
      PR
      G
    end

    subgraph Data
      P
      R
    end
```

## Komponensek

| Komponens | Technológia | Felelősség |
|---|---|---|
| Reverse proxy | Nginx | Belépési pont, API felé proxyzás, request header-ek |
| API | FastAPI (Python) | Link létrehozás, redirect, státusz, health/ready/metrics |
| Worker | Python async worker | Queue fogyasztás, URL ellenőrzés, DB frissítés |
| Adatbázis | PostgreSQL | Linkek, státusz, kattintásszám, metaadatok |
| Queue | Redis (list) | Aszinkron ellenőrzési feladatok |
| Metrikák | Prometheus | `/metrics` scrape |
| Dashboard | Grafana | RPS, hibaarány, p95 latency vizualizáció |

## Felhasználói folyamatok

### 1. Folyamat — Link rövidítés + aszinkron ellenőrzés (siker út)

1. A kliens `POST /api/links` kérést küld a cél URL-lel.
2. Az API validálja az URL-t, generál egy rövid kódot, beszúr egy `pending` rekordot PostgreSQL-be.
3. Az API beteszi a kódot a Redis queue-ba (`RPUSH`), majd visszaadja a rövid URL-t.
4. A worker `BLPOP`-pal leveszi a feladatot.
5. A worker lekéri a cél URL-t (`httpx`, timeouttal), kiolvassa a HTTP státuszt és a `<title>` tartalmát.
6. A worker `ok` státuszra frissíti a rekordot (`http_status`, `title`, `checked_at`).
7. A kliens `GET /api/links/{code}`-on látja az eredményt.

```mermaid
sequenceDiagram
    participant C as Kliens
    participant API as API
    participant DB as PostgreSQL
    participant Q as Redis
    participant W as Worker
    participant T as Cél URL

    C->>API: POST /api/links {url}
    API->>DB: INSERT link (pending)
    API->>Q: RPUSH code
    API-->>C: 201 {code, short_url, pending}
    W->>Q: BLPOP code
    W->>T: GET target URL
    T-->>W: 200 + HTML title
    W->>DB: UPDATE status=ok, title, http_status
    C->>API: GET /api/links/{code}
    API->>DB: SELECT link
    API-->>C: 200 {status: ok, title, ...}
```

### 2. Folyamat — Átirányítás + kattintásszámlálás

1. A látogató megnyitja a `GET /{code}` rövid linket.
2. Az API lekérdezi a rekordot PostgreSQL-ből.
3. Az API atomikusan növeli a `clicks` számlálót.
4. Az API `307 Temporary Redirect` választ ad a cél URL-re.
5. A Prometheus metrikákon nő a kérés/forgalom számláló, a Grafana dashboardon látszik.

```mermaid
sequenceDiagram
    participant V as Látogató
    participant API as API
    participant DB as PostgreSQL

    V->>API: GET /{code}
    API->>DB: SELECT link
    API->>DB: UPDATE clicks = clicks + 1
    API-->>V: 307 Location: target_url
```

### 3. Folyamat — Hiba és helyreállítás (error/recovery)

Ez a folyamat a tipikus hibautat és a helyreállítást dokumentálja.

**Hiba okok (példák):** cél URL timeout/DNS hiba/5xx, érvénytelen HTML, Redis vagy PostgreSQL átmeneti kiesés.

**Események:**
1. A worker megpróbálja lekérni a cél URL-t.
2. Hiba esetén a worker korlátozottan újrapróbál (`WORKER_MAX_RETRIES`, backoff).
3. Ha minden próba sikertelen: a rekord `failed` státuszt kap, a `last_error` mező kitöltődik, `checked_at` beáll.
4. A worker strukturált JSON logot ír (`link_check_failed`) és növeli a `link_checks_total{result="failed"}` metrikát.
5. Az API státusz endpoint továbbra is válaszol: a kliens látja a `failed` állapotot és a hibát.
6. **Helyreállítás:**
   - Átmeneti céloldal hiba esetén: új link létrehozása vagy a feladat újra queue-ba helyezése (operátori/recheck folyamat) után a worker újra ellenőrzi.
   - Függőség hiba (DB/Redis) esetén: a `/readyz` `503`-at ad, a konténer orchestráció (Compose restart policy / Kubernetes probe + restart) jelzi és helyreállítja a folyamatot; a függőség visszatérése után az API újra `ready`.
   - Worker újraindulás után a Redis queue-ban maradó feladatok feldolgozhatók.

```mermaid
sequenceDiagram
    participant W as Worker
    participant T as Cél URL
    participant DB as PostgreSQL
    participant API as API
    participant C as Kliens

    W->>T: GET target URL
    T-->>W: timeout / hiba
    W->>W: retry (max N)
    W->>DB: UPDATE status=failed, last_error, checked_at
    C->>API: GET /api/links/{code}
    API->>DB: SELECT
    API-->>C: 200 {status: failed, last_error}
    Note over W,DB: Helyreállítás: dependency visszatér / recheck -> újra OK
```

## Technológiai döntések (ADR)

### ADR-001 — FastAPI + SQLAlchemy async
- **Döntés:** FastAPI + SQLAlchemy 2.x async engine.
- **Indok:** Gyors API fejlesztés, OpenAPI támogatás, async I/O jó illeszkedik a DB/HTTP hívásokhoz.
- **Következmény:** Egységes Python stack API+worker oldalon.

### ADR-002 — Redis alapú queue
- **Döntés:** Redis list (`RPUSH`/`BLPOP`) az aszinkron ellenőrzési feladatokhoz.
- **Indok:** Egyszerű, lokálisan könnyen futtatható, nincs szükség nehéz üzenetbrokerre a beadandó méretéhez.
- **Következmény:** At-least-once jellegű feldolgozásra tervezhető; a worker idempotensen frissít státuszt.

### ADR-003 — PostgreSQL perzisztencia
- **Döntés:** PostgreSQL a link rekordokhoz.
- **Indok:** Megbízható relációs tároló, tranzakciók, könnyű lokális futtatás Dockerrel.
- **Következmény:** Séma egyszerű, migráció nélkül `create_all` induláskor (demo/beadandó szint).

### ADR-004 — Prometheus + Grafana megfigyelhetőség
- **Döntés:** Prometheus scrape + Grafana dashboard.
- **Indok:** Széles körben használt, egyszerű lokális compose integráció, jól mutatja az SLI metrikákat.
- **Következmény:** Az API `/metrics` endpointot biztosít; a dashboard JSON verziózott.

### ADR-005 — Helm + ArgoCD GitOps
- **Döntés:** Helm chart + ArgoCD Application manifest.
- **Indok:** Deklaratív deployment, környezetenkénti values (dev/prod), GitOps-ready struktúra.
- **Következmény:** A chart önmagában is telepíthető; ArgoCD a kívánt állapotot a Git repóból szinkronizálja.

### ADR-006 — OpenTofu lokális infra
- **Döntés:** OpenTofu a Kubernetes providerrel, namespace + ResourceQuota kezelésre.
- **Indok:** Lokálisan reprodukálható (kind/minikube), nincs cloud fiók/secret szükség.
- **Következmény:** Az infra a környezet alap erőforrásait kezeli, nem a teljes app telepítést.

### ADR-007 — Keyless image signing (Cosign)
- **Döntés:** Cosign keyless aláírás GitHub Actions OIDC-vel.
- **Indok:** Nem kell privát kulcsot tárolni a repóban/secretben; CI identitás alapján ellenőrizhető.
- **Következmény:** Csak pusholt image digestre fut, megfelelő `id-token` permissionnel.

### ADR-008 — DevSecOps CI
- **Döntés:** gitleaks + trivy + syft + cosign a CI-ban.
- **Indok:** Secret leak, sérülékenység, SBOM és supply-chain integritás lefedése.
- **Következmény:** A pipeline reprodukálható minőség- és biztonsági kapukat ad.
