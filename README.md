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

## System Diagrams

### User Flow

```mermaid
graph TD
	A["User visits Frontend"] --> B["Redirected to Login"]
	B --> C["Enter Credentials"]
	C --> D["Submit Login"]
	D --> E["Backend validates<br/>& sets HttpOnly cookie"]
	E --> F{"Valid?"}
	F -->|No| G["Show Error"]
	G --> C
	F -->|Yes| H["Redirect to Dashboard"]
	H --> I["FetchUrls from API"]
	I --> J["Display URL Table<br/>with short URLs"]
	J --> K["User enters URL<br/>to shorten"]
	K --> L["POST /api/v1/shorten"]
	L --> M["Backend generates code<br/>& stores in DB"]
	M --> N["Return shortened URL"]
	N --> J
	J --> O["User clicks Expire"]
	O --> P["DELETE /api/v1/urls/{code}"]
	P --> J
	J --> Q["Click Logout"]
	Q --> R["POST /api/v1/auth/logout<br/>Clear cookie"]
	R --> B
```

### URL Shortening Sequence

```mermaid
sequenceDiagram
	actor User
	participant Frontend
	participant Backend API
	participant Service
	participant Repository
	participant Database

	User->>Frontend: Paste URL & Click Shorten
	Frontend->>Backend API: POST /api/v1/shorten {url}
	Backend API->>Service: shorten(original_url)
    
	Service->>Repository: Check if already shortened
	Repository->>Database: Query for active URL
	Database-->>Repository: Return existing or null
    
	alt URL Already Exists & Active
		Repository-->>Service: Found existing
		Service-->>Backend API: Return cached short_url
	else Generate New Code
		Service->>Service: Normalize & validate URL
		Service->>Service: Generate unique code<br/>via SHA256 hash
		Service->>Repository: Save UrlModel
		Repository->>Database: Insert record
		Database-->>Repository: Confirm saved
		Repository-->>Service: Return saved model
		Service-->>Backend API: Return ShortenResult
	end
    
	Backend API-->>Frontend: {short_url, code, expires_at}
	Frontend->>Frontend: Refresh URL list
	Frontend-->>User: Display new short URL
```

### Authentication Flow

```mermaid
sequenceDiagram
	actor User
	participant Frontend
	participant Backend
	participant Database

	User->>Frontend: Enter credentials & click Sign In
	Frontend->>Backend: POST /api/v1/auth/login {username, password}
    
	Backend->>Backend: Load credentials from .env
	Backend->>Backend: Compare username & password
    
	alt Credentials Valid
		Backend->>Backend: Generate JWT token
		Backend->>Frontend: Set HttpOnly secure cookie<br/>+ Bearer token response
		Frontend->>Frontend: Store authenticated flag<br/>in sessionStorage
		Frontend-->>User: Redirect to Dashboard
	else Invalid Credentials
		Backend-->>Frontend: 401 Unauthorized
		Frontend-->>User: Show error message
	end
    
	Note over Frontend,Backend: Protected endpoints require<br/>cookie OR Bearer token
    
	User->>Frontend: Click Logout
	Frontend->>Backend: POST /api/v1/auth/logout
	Backend->>Frontend: Delete HttpOnly cookie
	Frontend->>Frontend: Clear sessionStorage
	Frontend-->>User: Redirect to Login
```

### Component Architecture

```mermaid
graph TB
	subgraph Frontend["🎨 Frontend (Vue 3 + Webpack)"]
		UI["Dashboard<br/>Login Page"]
		Store["Pinia Store<br/>Auth / URLs"]
		API["Axios Client<br/>/api/v1"]
	end

	subgraph Backend["🔧 Backend (FastAPI)"]
		Routes["HTTP Routes<br/>/api/v1/auth<br/>/api/v1/shorten<br/>/api/v1/urls"]
		Auth["AuthService<br/>JWT validation<br/>Cookie mgmt"]
		Service["UrlService<br/>Shorten, Expand<br/>Expire logic"]
		Security["Security Guards<br/>Rate limiting<br/>CORS"]
	end

	subgraph Infrastructure["💾 Infrastructure"]
		SQLAlchemy["SQLAlchemy ORM<br/>Async models"]
		Repo["UrlRepository<br/>CRUD ops"]
		DB["PostgreSQL<br/>url_shortener DB"]
	end

	subgraph Observability["📊 Observability"]
		Metrics["Prometheus metrics<br/>HTTP counters<br/>Service counters"]
		Prometheus["Prometheus Server<br/>Scrapes /api/v1/metrics"]
		Grafana["Grafana Server<br/>Dashboards"]
	end

	UI -->|POST/GET/DELETE<br/>+ JWT token| API
	API -->|HTTP| Routes
	Routes -->|delegate to| Auth
	Routes -->|delegate to| Service
	Routes -->|enforce| Security

	Service -->|query| Repo
	Auth -->|uses| Repo
	Repo -->|SQLAlchemy| SQLAlchemy
	SQLAlchemy -->|async driver| DB

	Routes -->|emit| Metrics
	Auth -->|emit| Metrics
	Service -->|emit| Metrics
	Metrics -->|scraped by| Prometheus
	Prometheus -->|datasource| Grafana

	style Frontend fill:#e1f5ff
	style Backend fill:#f3e5f5
	style Infrastructure fill:#e8f5e9
	style Observability fill:#fff3e0
```

## Backend endpoints

- `GET /{code}` (redirect to original URL)
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/logout`
- `POST /api/v1/shorten`
- `GET /api/v1/expand/{code}`
- `GET /api/v1/urls` (auth required)
- `DELETE /api/v1/urls/{code}` (auth required)
- `GET /api/v1/metrics` (Prometheus scrape endpoint)

## CLI

- `shortener-cli --minify=https://www.example.com/path?q=search`
- `shortener-cli --expand=https://short.ly/fstp4`

If a URL is already shortened and active, minify returns the existing short URL.
If a code is expired or missing, expand returns a clear message.

## Observability

- Prometheus-compatible metrics are exposed at `GET /api/v1/metrics`.
- HTTP request throughput, latency, in-flight requests, and exception counts are tracked.
- Service-level counters track shorten, expand, expire, auth, and DB session activity.
- Unhandled request failures and auth rejections are logged through the application logger.
- Docker Compose includes a Prometheus server and a Grafana server.
- Prometheus is configured from `monitoring/prometheus/prometheus.yml` and scrapes `backend:8000/api/v1/metrics`.
- Grafana is preprovisioned with the Prometheus datasource and the `URL Shortener Overview` dashboard.
- Grafana admin credentials come from `.env` / `.env.example`.
- A sample standalone scrape configuration is also available in `prometheus.example.yml`.

## Security notes

- Copy `.env.example` to `.env` and replace all placeholder secrets before running outside a throwaway local environment.
- Backend admin credentials are loaded from `.env`; the README does not assume any fixed password.
- The backend now authenticates the dashboard primarily with an `HttpOnly` session cookie.
- Login and shorten endpoints are rate-limited to reduce brute-force and abuse risk.
- `GET /api/v1/metrics` is intentionally scrapeable by Prometheus; if you deploy outside a trusted network, protect the backend with a reverse proxy, VPN, or network policy.
- Grafana and PostgreSQL credentials are now sourced from environment variables instead of hardcoded Compose values.

## Why Base62 instead of Base64 for short codes?

Base62 is used because short URLs need to remain URL-friendly without extra escaping. Compared with Base64:

- Base62 uses only `0-9`, `A-Z`, and `a-z`.
- Base64 commonly introduces `+`, `/`, and sometimes `=` padding.
- Those Base64 characters are less convenient in path segments and can require encoding, escaping, or extra normalization.
- Base62 is therefore a better fit for human-facing short URL codes even if Base64 is more common for binary encodings.

## Seed demo data

You can seed the configured database:

```powershell
python seed.py
```

Or seed a temporary SQLite database explicitly:

```powershell
python seed.py --database-url sqlite+aiosqlite:///C:/temp/url-shortener-seed.sqlite3
```

## Backend demo script

Run a self-contained backend demo that exercises login, shorten, expand, list, expire, logout, and CLI behavior against a temporary SQLite database:

```powershell
python demo.py
```

## Local run

```powershell
python -m pip install -e "./backend[dev]"
python main.py
```

## Run tests

```powershell
pytest -q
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
npx playwright test --reporter=line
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

