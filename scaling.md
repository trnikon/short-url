# Scaling Plan

This document describes the incremental scaling improvements applied to the URL shortener, broken into phases. Kubernetes is intentionally out of scope for this project.

---

## Phase 1 — Redis caching and shared rate limiting

### Problem

- Every `/expand/{code}` request hits PostgreSQL even for the same hot code.
- `POST /shorten` checks for an active URL by normalized URL on every call, creating read pressure.
- SlowAPI uses an in-memory counter per process. Running two backend processes means each has its own counter, so the effective rate limit doubles per origin.

### Solution

- Introduce a Redis service as a shared cache and rate-limit store.
- Cache `expand` results keyed by short code with a TTL equal to the URL's remaining lifetime.
- Cache the active URL lookup in `shorten` keyed by normalized original URL.
- Invalidate both cache entries when a URL is manually expired.
- Point SlowAPI's `storage_uri` at Redis so all backend replicas share one counter per client IP.

### Files changed

| File | Change |
|---|---|
| `pyproject.toml` | Add `redis[asyncio]` runtime dependency |
| `backend/config/settings.py` | Add `redis_url` to `EnvSettings` |
| `backend/infrastructure/cache/client.py` | Module-level async Redis client factory |
| `backend/infrastructure/cache/url_cache.py` | Cache read/write/invalidate helpers |
| `backend/application/services.py` | Inject optional `UrlCache` and use it in `expand`, `shorten`, `expire_url` |
| `backend/interfaces/http/main.py` | Pass `storage_uri` to `Limiter`; close Redis client on shutdown |
| `backend/interfaces/http/dependencies.py` | `get_url_cache` dependency; wire cache into `get_url_service` |
| `docker-compose.yaml` | Add `redis` service; pass `REDIS_URL` to backend |

### Outcome

- Read-heavy expand calls are served from Redis on cache hits; PostgreSQL load drops significantly under traffic.
- Rate limiting state is consistent across all backend replicas.

---

## Phase 2 — Database connection pool tuning and health endpoint

### Problem

- SQLAlchemy's default pool (`pool_size=5, max_overflow=10`) is too small once the backend is replicated or hit by burst traffic. Connections queue up and wait.
- No health endpoint exists for liveness/readiness probes or uptime monitors.
- The query backing `get_active_by_original_url` filters on `original_url`, `expires_at`, and `manual_expired_at` but only `original_url` is indexed individually.

### Solution

- Expose `pool_size`, `max_overflow`, `pool_timeout`, and `pool_pre_ping` as configurable settings with sensible defaults.
- Skip pool settings for SQLite (used in tests) because `aiosqlite` uses a `StaticPool`.
- Add a composite database index on `(original_url, expires_at, manual_expired_at)` to support the active-URL lookup query.
- Add `GET /healthz` that checks both PostgreSQL and Redis connectivity and returns `200 OK` or `503` on failure.

### Files changed

| File | Change |
|---|---|
| `backend/config/settings.py` | Add pool fields to `DatabaseConfig` |
| `backend/config/app.yaml` | Add pool defaults |
| `backend/infrastructure/db/session.py` | Apply pool settings to the engine (skipped for SQLite) |
| `backend/infrastructure/db/models.py` | Add composite `Index` on `(original_url, expires_at, manual_expired_at)` |
| `backend/interfaces/http/main.py` | Add `GET /healthz` endpoint |

### Outcome

- Database connections sustain higher concurrent load without exhaustion.
- Startup probes and monitoring checks have a dedicated endpoint.
- Active-URL query is index-supported for large `urls` tables.

---

## Phase 3 — NGINX reverse proxy and horizontal backend scaling

### Problem

- A single backend process is the only option in the Compose stack.
- There is no stable ingress point that can front multiple replicas.
- If the backend is restarted its port binding may briefly disappear.

### Solution

- Add an NGINX service that acts as the reverse proxy in front of all backend replicas.
- NGINX re-resolves Docker's internal DNS (`127.0.0.11`) every 5 seconds so new replicas are picked up without restarting NGINX.
- Create `docker-compose.scale.yaml` as a Compose override. Layering it on top of the base compose removes the backend's direct port binding and adds NGINX on port `8000`, making it transparent to existing clients.
- Rate limiting remains correct because Redis is the shared store (Phase 1).

### Files changed / created

| File | Change |
|---|---|
| `nginx/nginx.conf` | NGINX configuration with dynamic upstream resolution |
| `docker-compose.scale.yaml` | Compose override adding NGINX; removes backend host port |

### Usage

Single replica (default, unchanged):

```powershell
docker compose up --build
```

Multiple replicas with NGINX load balancing:

```powershell
docker compose -f docker-compose.yaml -f docker-compose.scale.yaml up --build --scale backend=3
```

The backend is still exposed on `http://localhost:8000` via NGINX. Frontend, Prometheus, and Grafana are unchanged.

### Outcome

- Backend scales horizontally with a single flag.
- NGINX absorbs connection spikes and provides a stable ingress.
- No application code changes are required to add or remove replicas.

---

## Skipped: Kubernetes

Kubernetes orchestration was intentionally omitted. The Docker Compose approach covers the project's current scale requirements. If the project is migrated to Kubernetes in the future, the recommended path is:

1. Push images to a registry (ECR, GCR, Docker Hub).
2. Create Deployment manifests for `backend` (HPA on CPU/RPS), `frontend`, `prometheus`, and `grafana`.
3. Use a managed Redis (ElastiCache, Memorystore) or a Redis StatefulSet.
4. Use an Ingress resource (nginx-ingress or ALB) instead of the Compose NGINX service.
5. Use ExternalSecrets or Sealed Secrets for `.env` values.
6. Add Alembic migrations run as an init container before the backend Deployment rolls out.

