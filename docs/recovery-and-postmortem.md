# Helyreállítás és hibáztatásmentes incidenselemzés (postmortem)

Ez a dokumentum a **valós, lokálisan lefuttatott** hiba-/helyreállítási próba alapján készült. A bizonyítékok a `docs/evidence/` mappában találhatók.

## Összefoglaló

- **Dátum (UTC):** 2026-12-12
- **Érintett komponens:** `worker` (aszinkron link-ellenőrző)
- **Szimulált hiba:** a worker konténer leállítása (`docker compose stop worker`)
- **Hatás:** a worker leállása alatt létrehozott linkek `pending` állapotban maradtak, amíg a worker vissza nem indult
- **Felhasználói hatás:** a rövid link létrehozása és a redirect továbbra is működött; az aszinkron státuszellenőrzés késlelt (nem veszett el, queue-ban maradt)
- **Helyreállítás:** worker újraindítása (`docker compose start worker`) után a queue feldolgozása megtörtént
- **Súlyosság:** alacsony (lokális drill, nincs adatvesztés, nincs tartós kiesés)

## Bizonyítékok

- `docs/evidence/recovery-test.log` — teljes terminálkimenet (worker stop/start, pending bizonyíték, queue, feldolgozás, helm lint/template)
- `docs/evidence/smoke-test.log` — alap működés + hibaút (nem elérhető cél URL -> `failed`)
- `docs/evidence/metrics-snapshot.txt` — Prometheus `/metrics` és PromQL snapshot
- `docs/evidence/load-test.log` — k6 terhelésteszt (grafana/k6 konténerből)

## Idővonal (UTC, a recovery-test.log alapján)

| Idő | Esemény |
|---|---|
| 13:52:58 | Kezdeti állapot: minden szolgáltatás fut (`api`, `worker`, `postgres`, `redis`, `nginx`, `prometheus`, `grafana`). |
| 13:53:03 | **Hiba befecskendezése:** `docker compose stop worker` — a worker konténer leáll. |
| 13:53:04 | Új link létrehozása worker nélkül: `POST /api/links` -> `201`, `code=89mFehdo`, `status=pending` (URL: `https://example.org/recovery-test`). |
| 13:53:07 | **Bizonyíték (pending):** 3 másodperc várakozás után `GET /api/links/89mFehdo` még mindig `pending`, `checked_at=null`, `last_error=null`. |
| 13:53:07 | **Bizonyíték (queue):** Redis `LLEN linkpulse:check_queue` = `76` (a k6 terhelésteszt backlogja + az új link). A queue tartalma látható (`LRANGE`). |
| 13:53:08 | **Helyreállítás:** `docker compose start worker` — worker újraindul. |
| 13:53:10 | Worker fut (`Up 2 seconds`). A backlog feldolgozása megkezdődik. |
| 13:53:30 | A vizsgált link feldolgozva: `status=failed`, `http_status=404`, `title="Example Domain"`, `last_error="Unexpected HTTP status: 404"`, `checked_at=2026-12-12T13:53:30.869730Z`. |
| 13:53:30 | Redis queue kiürült: `LLEN linkpulse:check_queue` = `0`. |

## Mi történt valójában?

1. A worker leállt, ezért nem volt fogyasztó a Redis listán (`linkpulse:check_queue`).
2. Az API a leállás alatt is fogadta a kéréseket: a link DB rekord `pending` státusszal létrejött, a feladat a Redis queue-ba bekerült.
3. A rendszer **nem veszített adatot**: a queue megőrizte a feladatokat.
4. A worker újraindulása után a backlogot sorban feldolgozta. Mivel a k6 terhelésteszt sok linket hagyott a queue-ban (76 elem), a vizsgált link feldolgozása késlelt (kb. ~22 másodperc a worker indulása után).
5. A vizsgált link végül `failed` lett, mert a cél URL (`https://example.org/recovery-test`) HTTP 404-et adott — ez a worker elvárt viselkedése (a feldolgozás megtörtént, a státusz helyesen tükrözi a külső válasz hibát).

## Gyökérok (root cause)

- **Közvetlen ok:** a worker processz/konténer nem futott (szimulált leállítás).
- **Hozzájáruló tényező:** a queue-ban backlog volt (k6 terheléstesztből származó korábbi linkek), ami növelte a helyreállítás utáni feldolgozási késleltetést.
- **Rendszerjellemző:** a worker single-consumer, soros feldolgozású; nagy backlog esetén a várakozási idő nő.

## Mi működött jól?

- Az API a worker kiesése alatt is elérhető maradt (`/healthz`, `/readyz`, link létrehozás, redirect).
- A Redis queue perzisztálta a feldolgozatlan feladatokat (adatvesztés nem történt).
- A worker újraindítás után automatikusan folytatta a feldolgozást (kézi beavatkozás nélkül).
- A hibás külső URL-ek kezelése korrekt: `failed` státusz, `last_error`, `checked_at`, mérhető állapot.
- A smoke testben a DNS-hiba (`invalid.invalid.test`) is korrektül `failed` lett (`Name or service not known`).

## Mi nem működött / javítandó észrevételek

- **Backlog késleltetés:** a k6 után felhalmozott queue miatt a helyreállítás utáni feldolgozás lassú volt. Élesben érdemes queue méret metrikát, alertet és worker skálázást (replica/HPA) bevezetni.
- **Worker metrika láthatóság:** a `link_checks_total` a worker processzben nő, de Prometheus jelenleg csak az API `/metrics` endpointját scrape-eli; ezért a worker check metrika nem látszik a Prometheus snapshotban (lásd `docs/evidence/metrics-snapshot.txt`). Javaslat: worker külön metrics endpoint, vagy Pushgateway / közös metrika export.
- **Külső URL validáció:** a `https://example.org/recovery-test` 404-es válasza `failed` státuszt eredményez (várt), de ez üzleti döntés kérdése lehet (4xx-et tekintsünk-e "ellenőrzött, de hibás" állapotnak).

## Helyreállítási lépések (runbook)

```bash
# 1) Állapot ellenőrzése
docker compose ps
curl -sS http://localhost:18080/healthz
curl -sS http://localhost:18080/readyz

# 2) Worker logok / hiba azonosítása
docker compose logs --tail=200 worker

# 3) Worker újraindítása
docker compose start worker
# vagy teljes újraindítás
docker compose restart worker

# 4) Queue ellenőrzése
docker compose exec -T redis redis-cli LLEN linkpulse:check_queue

# 5) Feldolgozás igazolása
curl -sS http://localhost:18080/api/links/<CODE>
```

Kubernetes/Helm környezetben: `kubectl get pods`, `kubectl logs deploy/<release>-worker`, `kubectl rollout restart deploy/<release>-worker`, readiness probe jelzi a függőségi hibát.

## Helm ellenőrzés (bizonyíték)

A `docs/evidence/recovery-test.log` tartalmazza a valós `helm lint` és `helm template` kimeneteket:

- `helm lint /charts/linkpulse` (alap) — **PASS** (0 failed)
- `helm lint -f values-dev.yaml` — **PASS** (0 failed)
- `helm lint -f values-prod.yaml` — **PASS** (0 failed)
- `helm template` dev/prod: dev 1/1 replica, prod 2/2 replica + HPA renderelődik.

## Tanulságok / akciópontok

| Akció | Prioritás | Megjegyzés |
|---|---:|---|
| Queue hossz metrika + riasztás | magas | `LLEN` / backlog alapú alert (Prometheus exporter vagy app metrika) |
| Worker skálázás | közepes | több worker replica / HPA jellegű skálázás backlog alapján |
| Worker metrics export | közepes | `link_checks_total` legyen Prometheusban is látható |
| Dead-letter / retry policy finomítás | közepes | tartósan hibás URL-ek kezelése, max retry, backoff paraméterezés |
| Riasztás "nincs feldolgozás" esetre | magas | SLO-ban definiált: 0 sikeres check 15 percen át |
| Runbook automatizálás | alacsony | smoke/recovery script a `make` targetek közé |
