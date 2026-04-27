# Architecture Differences: `master` vs `scaling`

This document compares architecture-level differences between the `master` branch and the `scaling` branch.

- Scope: runtime architecture, data path, infrastructure, and operability.
- Goal: show what changed to improve scale characteristics in `scaling`.
- Evidence source: `git diff --name-status master..scaling` and `git log --left-right --cherry-pick master...scaling`.

## At a Glance

| Area | `master` | `scaling` |
|---|---|---|
| Backend topology | Single backend instance focus | Designed for horizontal backend scaling |
| Caching | Primarily DB-backed reads | Redis cache layer for hot-path lookups |
| Rate limiting | In-memory/per-process characteristics | Distributed/shared limiter across replicas |
| Queueing | No dedicated event queue infra | Redis-backed queue primitives + worker path |
| Database reads | Single DB path | Read-replica/shard-aware session/router additions |
| Ingress | Direct backend exposure | NGINX reverse proxy option for replica fan-out |
| Deployment profiles | Base compose only | Base compose + `docker-compose.scale.yaml` override |
| Load testing | Not emphasized | `loadtests/url-shortener.js` introduced |

## 1) Application Layer Changes

### `master`
- URL workflows centered in `UrlService` and HTTP endpoints.
- Simpler auth + URL lifecycle path.

### `scaling`
- New services for scale-related concerns:
  - `backend/application/analytics_service.py`
  - `backend/application/user_service.py`
- Existing service/security modules updated for scale behavior:
  - `backend/application/services.py`
  - `backend/application/security.py`

**Why it matters**
- Business logic is split to support higher-throughput concerns (analytics/user-oriented flows) and reduce coupling in core request paths.

## 2) Data and Persistence Architecture

### `master`
- Core URL model/repository/session stack with a simpler DB access path.

### `scaling`
- Additional persistence components for higher load and role separation:
  - `backend/infrastructure/db/analytics_models.py`
  - `backend/infrastructure/db/analytics_repository.py`
  - `backend/infrastructure/db/user_repository.py`
  - `backend/infrastructure/db/shard_router.py`
- Session behavior updated:
  - `backend/infrastructure/db/session.py` modified
- Core model updates:
  - `backend/infrastructure/db/models.py` modified

**Why it matters**
- Creates room for read/write routing strategies and analytics isolation as traffic grows.

## 3) Cache, Queue, and Distributed Coordination

### `master`
- No dedicated cache/queue infrastructure modules.

### `scaling`
- Redis-backed cache layer:
  - `backend/infrastructure/cache/client.py`
  - `backend/infrastructure/cache/url_cache.py`
- Queue/event path added:
  - `backend/infrastructure/queue/event_queue.py`
  - `backend/workers/analytics_processor.py`
- Distributed rate limiting support:
  - `backend/infrastructure/rate_limiting/distributed_limiter.py`

**Why it matters**
- Offloads hot reads from PostgreSQL, enables asynchronous/event-driven processing, and keeps throttling consistent across multiple backend replicas.

## 4) HTTP/API Layer and Versioned Routing

### `master`
- API versioning and redirect-related work appears in branch history.

### `scaling`
- HTTP interface is further modularized for maintainability at scale:
  - `backend/interfaces/http/v1/routes.py`
  - `backend/interfaces/http/v1/dependencies.py`
  - Updates in `backend/interfaces/http/main.py` and `dependencies.py`

**Why it matters**
- Route decomposition improves maintainability as endpoint count and cross-cutting concerns (auth, cache, limiter, observability) grow.

## 5) Deployment and Ingress Topology

### `master`
- Base `docker-compose.yaml` stack as the primary deployment model.

### `scaling`
- Adds an explicit scaling deployment profile:
  - `docker-compose.scale.yaml`
- Adds NGINX ingress for backend replica fan-out:
  - `nginx/nginx.conf`
- Compose updates to support scale-oriented dependencies and wiring:
  - `docker-compose.yaml` modified

**Why it matters**
- Enables `--scale backend=N` style horizontal scaling with a stable ingress layer.

## 6) Observability and Performance Tooling

### `master`
- Existing Prometheus/Grafana integration.

### `scaling`
- Observability/metrics updated for new architecture paths:
  - `backend/infrastructure/observability/metrics.py`
  - `monitoring/prometheus/prometheus.yml`
  - `prometheus.example.yml`
- Load test entry added:
  - `loadtests/url-shortener.js`

**Why it matters**
- Better visibility into scaled behavior and a reproducible way to stress key endpoints.

## 7) Frontend and E2E Implications

### `master`
- Frontend targets baseline backend behavior.

### `scaling`
- Frontend/API client and tests adjusted to align with evolving backend routes and behaviors:
  - `frontend/src/api.js`
  - `frontend/src/store/auth.js`
  - `frontend/src/store/urls.js`
  - `frontend/src/views/DashboardView.vue`
  - `frontend/tests/e2e/app.spec.js`
  - `frontend/playwright.config.js`

**Why it matters**
- Client compatibility is preserved while backend topology and route organization evolve.

## 8) Packaging/Layout and Operational Docs

### `master`
- Earlier project layout conventions.

### `scaling`
- Packaging/layout and test config were reworked in branch history:
  - `pyproject.toml` path changed (rename in diff)
  - `pytest.ini` removed
  - Dockerfile/.dockerignore layout differs by branch history
- Dedicated scaling guidance added:
  - `scaling.md`

**Why it matters**
- Tooling and build contexts are adapted for the scaling-oriented workflow.

## Key Trade-offs Introduced by `scaling`

- Higher operational complexity (Redis, NGINX, worker/queue paths) in exchange for throughput headroom.
- More moving parts to monitor and test, but stronger elasticity and consistency under multi-instance load.
- Better long-term maintainability via modularized HTTP v1 routing and expanded infra boundaries.

## Suggested Usage by Branch Intent

- Use `master` when you want the simpler baseline architecture.
- Use `scaling` when you need to run multiple backend replicas and reduce DB pressure via cache/queue/distributed controls.

## Reproduce This Comparison

```powershell
Set-Location "C:\Users\Nikon\PycharmProjects\url-shortener"
git --no-pager log --left-right --cherry-pick --oneline master...scaling
git --no-pager diff --name-status master..scaling
```

Optional deep-dive by file:

```powershell
Set-Location "C:\Users\Nikon\PycharmProjects\url-shortener"
git --no-pager diff master..scaling -- backend/interfaces/http/main.py
Set-Location "C:\Users\Nikon\PycharmProjects\url-shortener"
git --no-pager diff master..scaling -- backend/application/services.py
Set-Location "C:\Users\Nikon\PycharmProjects\url-shortener"
git --no-pager diff master..scaling -- docker-compose.yaml docker-compose.scale.yaml nginx/nginx.conf
```

