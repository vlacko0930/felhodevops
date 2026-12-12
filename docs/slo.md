# LinkPulse — SLI / SLO

## Szolgáltatás célja

A LinkPulse rövid linkeket hoz létre, átirányítja a látogatókat, és aszinkron ellenőrzi a cél URL-ek állapotát. Az SLO-k a felhasználói élmény szempontjából kritikus útvonalakra fókuszálnak.

## SLI-k és SLO-k

| SLI | Mérés | SLO cél | Időablak |
|---|---|---:|---|
| API rendelkezésre állás | Sikeres (nem 5xx) `/healthz`, `/api/links`, `/{code}` kérések aránya | >= 99.5% | 30 nap |
| Redirect sikeresség | `GET /{code}` nem 5xx válaszok aránya (létező kódokra) | >= 99.9% | 30 nap |
| API p95 válaszidő | `http_request_duration_seconds` histogram p95 | < 300 ms (API endpointok) | 30 nap |
| Redirect p95 válaszidő | `/{code}` p95 latency | < 200 ms | 30 nap |
| Aszinkron feldolgozási idő | Link létrehozástól `checked_at`-ig tartó idő (worker feldolgozás) | 95% < 60 s | 30 nap |
| Ellenőrzési sikeresség (belső) | Worker check futások technikai sikeressége (nem worker hiba) | >= 99% | 30 nap |

> Megjegyzés: a "cél URL nem elérhető" (külső 4xx/5xx/timeout) üzleti/externális hiba, nem LinkPulse platform hiba; ezt a `status=failed` és `last_error` jelzi.

## Prometheus lekérdezések (példák)

**Hibaarány (5xx):**
```promql
sum(rate(http_requests_total{status=~"5.."}[5m]))
/
clamp_min(sum(rate(http_requests_total[5m])), 0.001)
```

**p95 válaszidő:**
```promql
histogram_quantile(
  0.95,
  sum(rate(http_request_duration_seconds_bucket[5m])) by (le, path)
)
```

**Kérésszám (RPS):**
```promql
sum(rate(http_requests_total[5m])) by (path)
```

**Worker check hibák:**
```promql
sum(rate(link_checks_total{result="failed"}[5m]))
```

## Hibakeret (error budget)

30 napos időablakra:

- **99.5% rendelkezésre állás** -> havi hibakeret: **0.5%**.
  - 30 nap = 43 200 perc, ebből 0.5% = **216 perc** (3 óra 36 perc) megengedett kiesés/h hibás válasz arány.
- **99.9% redirect sikeresség** -> havi hibakeret: **0.1%**.
  - 30 napra ez **43.2 perc**nek megfelelő hibaidő.

### Hibakeret politika

- Ha a hibakeret > 50% még rendelkezésre áll: normál fejlesztési ütem.
- Ha a hibakeret 25-50% között: óvatos release, extra review.
- Ha a hibakeret < 25%: feature freeze, megbízhatósági javítások prioritása.
- Ha a hibakeret elfogyott: incident review + helyreállító intézkedések kötelezőek.

## Riasztási küszöbök

| Riasztás | Feltétel | Súlyosság | Akció |
|---|---|---|---|
| API magas 5xx arány | 5xx arány > 5% 5 percen át | critical | API/DB/Redis log vizsgálat, rollback/restart |
| API emelkedett 5xx arány | 5xx arány > 1% 30 percen át | warning | trend figyelés, hibakeret ellenőrzés |
| Magas p95 latency | p95 > 500 ms 10 percen át | warning | DB/Redis terhelés, erőforrások, lassú endpointok |
| Kritikus p95 latency | p95 > 1 s 5 percen át | critical | azonnali beavatkozás, skálázás/restart |
| Readiness hiba | `/readyz` 503 > 2 percen át | critical | Postgres/Redis elérhetőség ellenőrzés |
| Worker check hiba spike | `link_checks_total{result="failed"}` arány > 20% 10 percen át | warning | külső célok / DNS / timeout / worker log |
| Nincs feldolgozás | 0 sikeres check 15 percen át, miközben van létrehozott link | warning | worker futás/queue ellenőrzés |

## Operátori ellenőrzőlista (hiba esetén)

1. `docker compose ps` / Kubernetes pod státusz ellenőrzése.
2. `GET /readyz` válasz és reason ellenőrzése.
3. API/worker logok szűrése `request_id` / `code` alapján (JSON log).
4. Prometheus/Grafana: RPS, 5xx, p95 panelek.
5. Függőségek: PostgreSQL (`pg_isready`), Redis (`PING`).
6. Helyreállítás: dependency restart, worker újraindítás, érintett linkek recheck/újrafelvétel.
