# LinkPulse

**LinkPulse** egy lokálisan reprodukálható URL-rövidítő + aszinkron link-ellenőrző DevOps beadandó projekt.

A rendszer egy FastAPI alapú API-ból, egy Python async workerből, PostgreSQL-ből, Redis-ből, Nginx reverse proxyból és Prometheus+Grafana megfigyelhetőségből áll. A worker a létrehozott linkeket aszinkron ellenőrzi (HTTP státusz + `<title>` kinyerés).

> **Biztonság:** a repó **nem tartalmaz valós secretet**. Minden érzékeny érték dummy/template (`.env.example`, Helm `secret.yaml` placeholder). A `.env` fájl gitignore-olt.

## Fő funkciók

- URL rövidítés (`POST /api/links`, alias: `POST /shorten`)
- Átirányítás + kattintásszámláló (`GET /{code}` -> 307 redirect)
- Link státusz lekérdezés (`GET /api/links/{code}`)
- Health/ready endpointok (`GET /healthz`, `GET /readyz`)
- Prometheus metrikák (`GET /metrics`)
- Strukturált JSON logolás (API + worker)
- Aszinkron worker: cél URL HTTP státusz + HTML `<title>` ellenőrzés

## Gyorsindítás (tiszta környezetben)

Előfeltételek: Docker + Docker Compose plugin, `make`, Python 3.12+ (tesztekhez).

```bash
cp .env.example .env
make up
```

Szolgáltatások:
- App (Nginx-en keresztül): http://localhost:8080
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (alapértelmezett dummy belépés: `admin` / `admin_change_me_local`)

Leállítás:

```bash
make down
```

## API példa

```bash
# Link létrehozása
curl -s -X POST http://localhost:8080/api/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com"}'

# Státusz lekérdezése
curl -s http://localhost:8080/api/links/<CODE>

# Átirányítás (redirect)
curl -i http://localhost:8080/<CODE>

# Health / ready / metrics
curl -s http://localhost:8080/healthz
curl -s http://localhost:8080/readyz
curl -s http://localhost:8080/metrics | head
```

## Tesztelés

```bash
# Unit + integrációs tesztek (venv + deps automatikusan)
make test

# Docker Compose konfiguráció ellenőrzés
docker compose config >/dev/null

# Teljes helyi ellenőrzés
make verify

# Terhelésteszt (k6 szükséges)
make loadtest
```

Az integrációs teszt a kért fő folyamatot fedi le: **link létrehozás -> aszinkron feldolgozás (worker) -> státusz OK -> átirányítás/kattintásszámláló**.

## Mappastruktúra

```text
.
├── app/                  # FastAPI API + async worker + közös modulok
├── nginx/                # Nginx reverse proxy config
├── tests/                # pytest unit/integration + k6 load test
├── .github/workflows/    # CI (pytest, gitleaks, build/push, trivy, syft, cosign)
├── charts/linkpulse/     # Helm chart (dev/prod values, probes, HPA)
├── gitops/               # ArgoCD Application manifest
├── infra/tofu/           # OpenTofu (lokális namespace + resource quota)
├── infra/ansible/        # Ansible playbook (idempotens környezet előkészítés)
├── observability/        # Prometheus + Grafana provisioning/dashboards
├── docs/                 # Architektúra, SLO
├── docker-compose.yml
├── Makefile
└── .env.example
```

## CI / DevSecOps

A `.github/workflows/ci.yml` tartalmazza:
- `pytest` tesztek
- `gitleaks` secret scan
- Docker image build + push GHCR-re (`ghcr.io`)
- `trivy` image vulnerability scan
- `syft` SBOM generálás + artifact feltöltés
- `cosign` keyless aláírás (OIDC, pusholt image digestre)

## Dokumentáció

- [docs/architecture.md](docs/architecture.md) — architektúra, folyamatok, ADR-ek
- [docs/slo.md](docs/slo.md) — SLI/SLO, hibakeret, riasztások
- [docs/recovery-and-postmortem.md](docs/recovery-and-postmortem.md) — hiba/helyreállítási próba, hibáztatásmentes postmortem
- [docs/ai-usage.md](docs/ai-usage.md) — AI használat, valós hibák/javítások, ellenőrzések

## Bizonyítékok (valós futtatási kimenetek)

- [docs/evidence/smoke-test.log](docs/evidence/smoke-test.log) — 3 felhasználói folyamat (create/check/redirect + hibaút) `curl` kimenet
- [docs/evidence/metrics-snapshot.txt](docs/evidence/metrics-snapshot.txt) — Prometheus `/metrics` + PromQL lekérdezések
- [docs/evidence/load-test.log](docs/evidence/load-test.log) — k6 terhelésteszt (`grafana/k6` konténerrel futtatva)
- [docs/evidence/recovery-test.log](docs/evidence/recovery-test.log) — worker leállítás/újraindítás recovery drill + `helm lint/template` (dev/prod)
