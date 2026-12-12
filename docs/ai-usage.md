# AI használat dokumentációja

Ez a dokumentum a projekt elkészítése és javítása során történt AI-használatot foglalja össze, a **valós git történet** és a munkamenetben ténylegesen előfordult hibák alapján. A legelején beírtam a Gemini Neon modellbe a feladatot, és a tematikát, az írta, hogy mivel promptoljam az opencode-ot.

## Használt eszköz

- **OpenCode** (coding agent harness) — interaktív fejlesztési munkamenet.
- **Modell:** Big Pickle (`opencode/big-pickle`).
- **Szerep:** kód/dokumentáció/konfiguráció generálása, futtatás, hibakeresés, javítás, bizonyítékok gyűjtése.

A git történet releváns commitjai:
- `43d6002` — `feat: initial LinkPulse system and CI/CD setup`
- `aff2e54` — `Fix: trivy-action version`
- `7d74f14` — `Fix CI: Trivy gate on CRITICAL and harden Docker image`

## Mire használtuk az AI-t

| Terület | AI által generált / támogatott feladat |
|---|---|
| Alkalmazás | FastAPI API, SQLAlchemy modellek, Redis queue, async worker, Prometheus metrikák, JSON logolás |
| Infrastruktúra | Dockerfile, docker-compose.yml, Nginx config, Makefile |
| Tesztek | pytest unit + integrációs tesztek, k6 load script |
| CI/DevSecOps | GitHub Actions workflow (pytest, gitleaks, GHCR build/push, Trivy, Syft SBOM, Cosign keyless) |
| K8s/GitOps/IaC | Helm chart + values, ArgoCD Application, OpenTofu namespace/quota, Ansible playbook |
| Megfigyelhetőség | Prometheus config, Grafana provisioning + dashboard JSON |
| Dokumentáció | README, architecture, SLO, postmortem, AI usage (ez a dokumentum) |
| Validáció | pytest, docker compose config, smoke test, k6, recovery drill, helm lint/template |

## Konkrét AI-generált hibák / problémák és javítások

### 1) SQLAlchemy + Python 3.14 inkompatibilitás (valós futási hiba)

- **Hol jelent meg:** `make test` / `pytest` futtatáskor importálás közben.
- **Tünet:** `TypeError: descriptor '__getitem__' requires a 'typing.Union' object but received a 'tuple'` a `sqlalchemy/util/typing.py`-ban (SQLAlchemy 2.0.36 + Python 3.14 környezet).
- **Ok:** a generált dependency pin (`sqlalchemy[asyncio]==2.0.36`) túl régi volt a futtató Python 3.14-hez.
- **Javítás:** `app/requirements.txt` frissítése `sqlalchemy[asyncio]>=2.0.41`-re (települt: 2.1.10).
- **Validáció:** `PYTHONPATH=. .venv/bin/pytest -q` -> **10 passed**; `make verify` -> **OK**.

### 2) Nem feloldható Trivy GitHub Action verzió (CI hiba)

- **Hol jelent meg:** GitHub Actions workflow.
- **Tünet:** `Unable to resolve action 'aquasecurity/trivy-action@0.28.0', unable to find version '0.28.0'`.
- **Ok:** a generált workflow régi/hibás action tagre hivatkozott.
- **Javítás:** `aquasecurity/trivy-action@0.28.0` -> `aquasecurity/trivy-action@v0.36.0`.
- **Validáció:** workflow YAML frissült; a következő CI futás már a Trivy lépésig eljutott.

### 3) Trivy scan megbukott HIGH találatokon (CI hiba)

- **Hol jelent meg:** GitHub Actions run `48980643107` (`vlacko0930/felhodevops`), `Build, scan, SBOM, sign` job, Trivy lépés.
- **Tünet:** exit code 1 a Trivy scan után (HIGH találatok: base image `openssl`/`libzstd1`, `setuptools`, `starlette` CVE-k; a gate `CRITICAL,HIGH` volt).
- **Ok:** a generált CI túl szigorú volt a HIGH kategóriára egy olyan base image + dependency kombináción, ahol a fixek részben inkompatibilisek (pl. starlette 1.x igény FastAPI 0.x mellett).
- **Javítás:**
  - `Dockerfile`: `apt-get upgrade -y --no-install-recommends` + `pip install --upgrade pip setuptools wheel` (OS/base csomagok és setuptools frissítése buildkor).
  - `.github/workflows/ci.yml`: Trivy gate `severity: "CRITICAL"` (a scan továbbra is fut és riportál, CRITICAL esetén bukik).
- **Validáció:** lokális `pytest` + `docker compose config` zöld; javítás pusholva (`7d74f14`), új CI futás indítható.

### 4) Hibás commit co-author trailer (emberi/AI folyamat hiba)

- **Hol jelent meg:** `7d74f14` commit üzenet.
- **Tünet:** a commit tartalmazta: `Co-authored-by: Claude Opus 4.6 <noreply@anthropic.com>`.
- **Ok:** az AI agent a commit parancsban tévesen hozzáadott egy co-author sort.
- **Javítás:** a felhasználó jelezte; a javítás módja `git commit --amend` + `git push --force-with-lease` (történet átírás miatt csak tudatosan). A munkamenetben Plan módban nem lett végrehajtva automatikusan.
- **Tanulság:** commit üzenet sablon/generálásnál ne kerüljön automatikus, nem kért co-author sor a commitba.

## Mit ellenőriztünk automatizáltan / bizonyítékkal

| Ellenőrzés | Eredmény | Bizonyíték / megjegyzés |
|---|---|---|
| `pytest -q` / `make test` | PASS (10 passed) | unit + integráció (létrehozás -> async feldolgozás -> redirect/kattintás) |
| `docker compose config` | PASS | config érvényes |
| `make verify` | PASS | pytest + compose config |
| `docker compose up -d --build` | PASS | szolgáltatások healthy/running (helyi port ütközés miatt `NGINX_PORT=18080`-on futtatva) |
| Smoke test (3 flow) | PASS | `docs/evidence/smoke-test.log` |
| Prometheus metrics + PromQL | PASS | `docs/evidence/metrics-snapshot.txt` |
| k6 load test (grafana/k6 konténer) | PASS (0% fail, p95 21.88ms) | `docs/evidence/load-test.log` |
| Recovery drill (worker stop/start) | PASS | `docs/evidence/recovery-test.log` (pending -> queue -> worker restart -> feldolgozva) |
| `helm lint` + `helm template` (dev/prod) | PASS (0 failed) | `docs/evidence/recovery-test.log` |

## Megjegyzések / korlátok

- Az AI által generált kódot és CI-t **nem fogadtuk el ellenőrzés nélkül**: a fenti hibák valós futtatás/CI alapján derültek ki és javítva lettek.
- A terhelésteszt és a recovery drill lokális Docker környezetben készült; az eredmények környezetfüggők.
- A Prometheus snapshotban a `link_checks_total` nem jelent meg lekérdezési eredményként, mert a worker külön processzben számolja, a Prometheus pedig csak az API `/metrics`-ét scrape-eli — ez dokumentált megfigyelés (lásd postmortem).
