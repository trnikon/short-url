# URL Shortener

Async URL shortener with FastAPI, SQLAlchemy (async), PostgreSQL, Typer CLI, and a Vue 3 dashboard.

## Architecture

- `backend/domain`: core entity shapes.
- `backend/application`: business logic (`UrlService`, `AuthService`).
- `backend/infrastructure`: async SQLAlchemy models, sessions, and repository.
- `backend/interfaces/http`: FastAPI routes and auth guards.
- `backend/interfaces/cli`: Typer CLI with `--minify` and `--expand`.
- `backend/config/app.yaml`: central non-secret backend configuration.
- `.env`: secrets and environment-specific settings.

## Backend endpoints

- `POST /api/v1/auth/login`
- `POST /api/v1/auth/logout`
- `POST /api/v1/auth/register`
- `POST /api/v1/urls/shorten`
- `GET /api/v1/urls/expand/{code}`
- `GET /api/v1/urls` (admin auth required)
- `DELETE /api/v1/urls/{code}` (admin auth required)
- `GET /api/v1/health`
- `GET /api/v1/shards` (admin auth required)
- `GET /metrics` (Prometheus scrape endpoint)

## CLI

- `shortener-cli --minify=https://www.example.com/path?q=search`
- `shortener-cli --expand=https://short.ly/fstp4`

If a URL is already shortened and active, minify returns the existing short URL.
If a code is expired or missing, expand returns a clear message.

## Observability

- Prometheus-compatible metrics are exposed at `GET /metrics`.
- HTTP request throughput, latency, in-flight requests, and exception counts are tracked.
- Service-level counters track shorten, expand, expire, auth, and DB session activity.
- Unhandled request failures and auth rejections are logged through the application logger.
- Docker Compose includes a Prometheus server and a Grafana server.
- Prometheus is configured from `monitoring/prometheus/prometheus.yml` and scrapes `backend:8000/metrics`.
- Grafana is preprovisioned with the Prometheus datasource and the `URL Shortener Overview` dashboard.
- Grafana admin credentials come from `.env` / `.env.example`.
- A sample standalone scrape configuration is also available in `prometheus.example.yml`.

## Security notes

- Copy `.env.example` to `.env` and replace all placeholder secrets before running outside a throwaway local environment.
- Backend admin credentials are loaded from `.env`; the README does not assume any fixed password.
- The backend now authenticates the dashboard primarily with an `HttpOnly` session cookie.
- Login and shorten endpoints are rate-limited to reduce brute-force and abuse risk.
- `GET /metrics` is intentionally scrapeable by Prometheus; if you deploy outside a trusted network, protect the backend with a reverse proxy, VPN, or network policy.
- The frontend no longer stores the bearer token in `localStorage`; it relies on the secure session cookie set by the backend.
- Grafana and PostgreSQL credentials are now sourced from environment variables instead of hardcoded Compose values.

## Why Base62 instead of Base64 for short codes?

Base62 is used because short URLs need to remain URL-friendly without extra escaping. Compared with Base64:

- Base62 uses only `0-9`, `A-Z`, and `a-z`.
- Base64 commonly introduces `+`, `/`, and sometimes `=` padding.
- Those Base64 characters are less convenient in path segments and can require encoding, escaping, or extra normalization.
- Base62 is therefore a better fit for human-facing short URL codes even if Base64 is more common for binary encodings.

## Routing note: Vue Router vs backend routes

- In the current setup there is no direct route conflict because the frontend runs on port `8080` and the backend API runs on port `8000`.
- Frontend routes are `/` and `/login`.
- Backend routes are namespaced under `/api/v1/...` plus the non-versioned infrastructure endpoints `/metrics` and `/healthz`.
- If you later place both behind the same origin, consider keeping API routes under an explicit `/api` prefix or configuring a reverse proxy carefully.

## Seed demo data

You can seed the configured database:

```powershell
python seed.py
```

Generate a larger deterministic dataset for load testing and write a k6 fixture file:

```powershell
python seed.py --active-count 500 --output-file loadtests/seed-data.json
```

Or seed a temporary SQLite database explicitly:

```powershell
python seed.py --database-url sqlite+aiosqlite:///C:/temp/url-shortener-seed.sqlite3
```

`seed.py` now does three useful things for prototype testing:

- ensures an admin user exists in `auth_users`
- ensures active, expired, and manually expired URLs exist
- optionally writes a JSON fixture with active short codes for k6

## k6 load test

The repository includes `loadtests/url-shortener.js`, an expand-heavy load test for the v1 API.

1. Seed active URLs and write the fixture file:

```powershell
python seed.py --active-count 500 --output-file loadtests/seed-data.json
```

2. Start the backend:

```powershell
python main.py
```

3. Run k6 against the seeded dataset:

```powershell
k6 run loadtests/url-shortener.js
```

Useful overrides:

```powershell
$env:BASE_URL = "http://127.0.0.1:8000"
$env:URL_FIXTURE = "loadtests/seed-data.json"
$env:VUS = "25"
$env:DURATION = "1m"
k6 run loadtests/url-shortener.js
```

Optional mixed traffic with some `shorten` requests:

```powershell
$env:ENABLE_SHORTEN = "true"
$env:SHORTEN_PERCENT = "5"
k6 run loadtests/url-shortener.js
```

Notes:

- default behavior is expand-heavy to avoid anonymous shorten rate limits dominating the results
- the k6 script reads active short codes from the JSON fixture produced by `seed.py`
- if `k6` is not installed locally, install it separately from the Python dependencies

## Backend demo script

Run a self-contained backend demo that exercises login, shorten, expand, list, expire, logout, and CLI behavior against a temporary SQLite database:

```powershell
python demo.py
```

## Local run

```powershell
python -m pip install -e ".[dev]"
python main.py
```

## Run tests

```powershell
pytest
```

## Frontend end-to-end tests

Install frontend dependencies and Playwright browsers:

```powershell
Push-Location frontend
npm install
npx playwright install chromium
Pop-Location
```

Run the Playwright suite:

```powershell
Push-Location frontend
npx playwright test
Pop-Location
```

## Docker

```powershell
Copy-Item .env.example .env
# Edit .env and replace every placeholder secret before first run
docker compose up --build
```

- Backend: `http://localhost:8000`
- Frontend: `http://localhost:8080`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000`

