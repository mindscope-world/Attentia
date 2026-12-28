# Deployment info

No secrets are stored in this file. Credentials live in Fly secrets, the Supabase, Upstash and Cloudflare dashboards, and your password manager.

## Frontend (Cloudflare Pages)

| | |
|---|---|
| Project | `rewardly` |
| URL | https://rewardly-2fp.pages.dev |
| Production branch | `feat/referral-withdraw-gate` (a deploy with any other `--branch` is only a Preview and is not served at the URL above) |
| Dashboard | Cloudflare → Workers & Pages → `rewardly` |
| Type | Direct upload (no Git integration yet) |
| API proxy | `functions/api/[[path]].ts` forwards `/api/*` to the backend |
| Env var | `API_ORIGIN=https://rewardlyglobal.fly.dev` (Pages secret) |

Redeploy after frontend changes (run from the repo root so `functions/` is included):

```bash
npm run build
npx wrangler pages deploy dist --project-name rewardly --branch feat/referral-withdraw-gate
```

## Backend (Fly.io)

| | |
|---|---|
| App | `rewardlyglobal` (org: personal) |
| Region | `fra` (Frankfurt) |
| URL | https://rewardlyglobal.fly.dev |
| API base | https://rewardlyglobal.fly.dev/api/v1 |
| Liveness | https://rewardlyglobal.fly.dev/api/v1/health/live |
| Full health | https://rewardlyglobal.fly.dev/api/v1/health (database, redis, storage) |
| Dashboard | https://fly.io/apps/rewardlyglobal |
| Config | `backend/fly.toml` |
| Machines | 1 x `app` (FastAPI), 1 x `worker` (Celery), 1 x `beat` (Celery beat). Keep `beat` at exactly 1. |

Common commands (run from `backend/`):

```bash
fly status -a rewardlyglobal
fly logs -a rewardlyglobal
fly deploy -a rewardlyglobal --ha=false     # trial limit: 3 machines
fly secrets list -a rewardlyglobal
fly secrets set -a rewardlyglobal NAME='value'
fly ssh console -a rewardlyglobal           # shell on the app machine
```

## Backing services

| Service | Provider | Notes |
|---|---|---|
| Postgres | Supabase (project `gcoqinwluzedbxlgeuzt`) | `DATABASE_URL` secret, `postgresql+asyncpg://` prefix, password percent-encoded |
| Redis | Upstash (`premium-shrimp-252665`) | `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` secrets |
| Media storage | Supabase Storage (S3-compatible) | bucket `attentia-media`, `S3_*` secrets |

## Accounts and logins

- Admin login: the seeded admin user, with the password in the `SEED_ADMIN_PASSWORD` Fly secret.
- The seed runs on every deploy (`alembic upgrade head && python -m app.seed`) and is idempotent.

## Smoke test

```bash
curl https://rewardlyglobal.fly.dev/api/v1/health/live     # {"status":"ok"}
curl https://rewardlyglobal.fly.dev/api/v1/health          # database/redis/storage true
curl https://rewardly-2fp.pages.dev/api/v1/health/live     # same, through the Pages proxy
```

## Still to do

- Rotate the Supabase DB password, the Upstash token, the Supabase S3 key and `SEED_ADMIN_PASSWORD`. They were shared in chat.
- Set `FRONTEND_URL` and `CORS_ORIGINS` in `backend/fly.toml` to `https://rewardly-2fp.pages.dev`, then redeploy.
- Test a browser media upload (Supabase S3 CORS).
- Optional: connect the GitHub repo to Pages for auto-deploys.
