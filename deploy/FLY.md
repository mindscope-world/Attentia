# Deploying: Fly.io (API) + Cloudflare Pages (frontend)

Fly has no permanent free tier for new accounts (trial credit, then pay-as-you-go; expect roughly $10–25/mo
for this stack). Cloudflare Pages is free.

## 1. Backend on Fly (run from `backend/`)
```bash
fly auth login
fly launch --no-deploy --copy-config          # uses backend/fly.toml; answer "no" to Postgres/Redis prompts

# Datastores
fly mpg create                                # Fly Managed Postgres (or: fly postgres create)
fly mpg attach <cluster> -a rewardlyglobal      # sets DATABASE_URL (must be postgresql+asyncpg://… — fix via secret if needed)
#  Redis: create a free Upstash Redis (fly redis create, or upstash.com) and use its URL below.
#  Object storage: Cloudflare R2 (S3 API, 10 GB free) replaces SeaweedFS.

fly secrets set \
  JWT_SECRET="$(openssl rand -hex 32)" \
  ADDRESS_DERIVATION_SECRET="$(openssl rand -hex 32)" \
  SEED_ADMIN_PASSWORD="<min 12 chars>" \
  REDIS_URL="rediss://…" CELERY_BROKER_URL="rediss://…/1" CELERY_RESULT_BACKEND="rediss://…/2" \
  S3_ENDPOINT_URL="https://<account>.r2.cloudflarestorage.com" \
  S3_PUBLIC_ENDPOINT_URL="https://<public-r2-domain>" \
  S3_ACCESS_KEY="…" S3_SECRET_KEY="…" \
  PAYMENTO_API_KEY="…" PAYMENTO_SECRET_KEY="…" YOUTUBE_API_KEY="…"

fly deploy
fly scale count app=1 worker=1 beat=1         # beat MUST stay at exactly 1
```

## 2. Frontend on Cloudflare Pages
- Connect the GitHub repo; build command `npm run build`, output directory `dist`.
- Pages → Settings → Variables: `API_ORIGIN=https://rewardlyglobal.fly.dev`
- `functions/api/[[path]].ts` proxies `/api/*` to Fly. Then update `FRONTEND_URL` / `CORS_ORIGINS` in
  `backend/fly.toml` to the real Pages domain and redeploy.
- SPA fallback: Pages serves `index.html` for unknown paths automatically when no 404.html exists.
