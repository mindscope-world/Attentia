# Attentia (Rewardly)

Attention-rewards marketing platform: advertisers fund campaigns, verified participants watch sponsored content, rate it, and earn micro-rewards.

**Stack:** React 19 + Vite frontend, FastAPI backend, PostgreSQL, Redis, Celery, S3-compatible object storage.

---

## Deployment

There are two supported ways to run Attentia:

1. **Docker Compose** — local development / self-hosted (full stack: Postgres, Redis, SeaweedFS object storage, API, worker, beat).
2. **Render** — production deployment on the free tier (single web service runs API + Celery worker + beat; Neon Postgres; Upstash Redis; Cloudflare R2).

Pick one path and follow it end to end.

---

## Option 1: Docker Compose (local / self-hosted)

### Prerequisites

- Docker and Docker Compose v2 installed.
- About 2–4 GB of free disk for Postgres, Redis, and SeaweedFS volumes.

### Step 1 — Clone and enter the project

```bash
git clone <your-repo>
cd /home/mindscope/Lab/OpenCurrent/startups/Attentia
```

### Step 2 — Review environment variables

The `docker-compose.yml` reads variables from your shell/env file. Sensible defaults exist for local dev, but check these before starting:

| Variable | Default | Notes |
|---|---|---|
| `ENV` | `development` | Set to `production` in prod. |
| `DATABASE_URL` | `postgresql+asyncpg://attentia:attentia@postgres:5432/attentia` | Internal Compose network. |
| `REDIS_URL` | `redis://redis:6379/0` | Cache. |
| `JWT_SECRET` | `dev-only-jwt-secret-change-me-in-production` | **Change this in production.** |
| `S3_SECRET_KEY` | `attentia-secret` | **Change this in production.** |
| `SEED_ADMIN_PASSWORD` | (empty) | If empty, a random admin password is generated and printed on seed. |
| `FRONTEND_URL` | `http://localhost:8080` | Base for email confirmation/reset links. |
| `SMTP_HOST` | (empty) | If empty, confirmation links are written to the API log instead of being emailed. |
| `REQUIRE_EMAIL_VERIFICATION` | `true` | New accounts must click an emailed link before signing in. |

Create a `.env` in the project root if you want to override any of these:

```bash
POSTGRES_PASSWORD=your-secure-password
JWT_SECRET=<32+ random chars>
S3_SECRET_KEY=<32+ random chars>
SEED_ADMIN_PASSWORD=<min 12 chars>
SMTP_HOST=smtp.example.com
SMTP_USER=your-smtp-user
SMTP_PASSWORD=your-smtp-password
FRONTEND_URL=http://localhost:8080
```

### Step 3 — Start the infrastructure

```bash
docker compose up -d postgres redis objectstore
```

Wait until all three are healthy:

```bash
docker compose ps
```

### Step 4 — Run migrations and seed

```bash
docker compose run --rm migrate
```

This applies Alembic migrations (`alembic upgrade head`) and seeds packages, an admin account, a demo participant, an advertiser, and demo campaigns.

> If you set `SEED_ADMIN_PASSWORD`, the admin account uses it. Otherwise a random password is generated and printed — save it.

### Step 5 — Start the API, worker, beat, and frontend proxy

```bash
docker compose up -d api worker beat web
```

### Step 6 — Verify

- API health: `curl http://localhost:8000/api/v1/health/live` → `{"status":"ok"}`
- Full health (includes DB/Redis/S3): `curl http://localhost:8000/api/v1/health`
- Frontend: `http://localhost:8080`

### Step 7 — Stop / cleanup

```bash
docker compose down          # stop containers, keep volumes
docker compose down -v       # stop and delete volumes (loses Postgres/Redis/object data)
```

---

## Option 2: Render + Cloudflare Pages (production, free tier)

Production runs on two services:

| Component | Provider | URL |
|---|---|---|
| Backend API + Celery worker + Celery beat | Render free web service (Docker, `backend/`) | `https://attentia.onrender.com` |
| Frontend | Cloudflare Pages | `https://rewardly-2fp.pages.dev` |
| Postgres | Neon free | Project `silent-mud-70289227`, org `org-soft-queen-32892641` |
| Redis (broker + result backend) | Render free Key Value | Region: Frankfurt |
| Redis (app cache) | Upstash free | `REDIS_URL` (REST endpoint) |
| File storage | Cloudflare R2 | `S3_*` variables |

### Backend — Render Blueprint

The repo includes `render.yaml`, a Render Blueprint. Apply it through Render's dashboard: **Blueprints → Create blueprint instance → connect your repo**.

### Before you apply the blueprint

1. **Set up Neon Postgres.** Create a free project, get the **direct** (non-pooled) connection string:

   ```
   postgresql+asyncpg://USER:PASS@<NEON_DIRECT_HOST>/DBNAME?ssl=require
   ```

   Import your existing data if you have live users.

2. **Pick one strong secret** (≥32 chars) and reuse it for `JWT_SECRET` and `ADDRESS_DERIVATION_SECRET` across all backend services. Do not regenerate if you have live users — deposit addresses derive from `ADDRESS_DERIVATION_SECRET` and changing it breaks them and logs everyone out.

3. **SMTP.** Render free web services block outbound ports 25, 465, and 587. If `REQUIRE_EMAIL_VERIFICATION=true`, use an SMTP provider on an alternate port (e.g. Resend: 2465/2587, Brevo: 2525) and set `SMTP_PORT` accordingly.

4. **Frontend URL.** After the frontend deploys, set `VITE_API_URL` on the frontend to the API URL, and set `CORS_ORIGINS` / `FRONTEND_URL` on the API to the frontend URL (`https://rewardly-2fp.pages.dev`).

5. **TRIAL_ADS.** Set `TRIAL_ADS` on the Render backend to the number of free trial ads for new unsubscribed users (default `3`).

### Apply

```bash
git add render.yaml
git push
```

Then in Render: **Blueprints → Create blueprint instance**, select the repo, fill in every `<YOUR_...>` placeholder (R2 keys, Redis URL, SMTP credentials, secrets), and apply.

### Frontend — Cloudflare Pages

The frontend builds with Vite (`npm run build`, output to `dist/`). Connect the repo to Cloudflare Pages:

- Build command: `npm run build`
- Publish directory: `dist`
- Environment variable: `VITE_API_URL=https://attentia.onrender.com`
- Enable **Single Page App** so React Router routes serve `index.html`.

### After deployment

1. Open the API service's **Environment** and confirm `ENV=production`.
2. Hit `https://attentia.onrender.com/api/v1/health/live` → `{"status":"ok"}`.
3. Full health (includes DB/Redis/S3): `https://attentia.onrender.com/api/v1/health`.
4. On the frontend service, enable **Single Page App** so React Router routes serve `index.html`.
5. Set up an uptime pinger hitting `/api/v1/health/live` every ~10 minutes — Render free services spin down after 15 minutes idle, which stops Celery beat (deposit scan every 30s, deposit expiry every 5 min, campaign sync every 5 min).

---

## Project structure

```
backend/          FastAPI API (users/auth, packages, campaigns, assets,
                  verification, rewards, payments, analytics, admin)
src/              React 19 + Vite frontend
docker-compose.yml Local dev stack (Postgres, Redis, SeaweedFS, API, worker, beat, web)
render.yaml       Render Blueprint (free-tier production)
plan.md           Development plan & status
```

---

## Key environment variables (backend)

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection (asyncpg driver). |
| `REDIS_URL` | App cache (Upstash in prod). |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | Celery broker/result (Render KV in prod). |
| `JWT_SECRET` | Signs access tokens — must match across all backend services. |
| `ADDRESS_DERIVATION_SECRET` | Derives deposit addresses — must match across services. |
| `S3_ENDPOINT_URL` / `S3_PUBLIC_ENDPOINT_URL` | Object storage (SeaweedFS locally, R2 in prod). |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | Object storage credentials. |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` | Outgoing mail for verification/reset links. |
| `REQUIRE_EMAIL_VERIFICATION` | `true` = new accounts must confirm email before signing in. |
| `SEED_ADMIN_PASSWORD` | Admin password (min 12 chars in production). |
| `FRONTEND_URL` | Base URL for email links. |
| `CORS_ORIGINS` | Allowed browser origins. |
