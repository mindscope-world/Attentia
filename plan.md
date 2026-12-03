# Attentia — Development Plan & Status

Attention-rewards marketing platform: advertisers fund campaigns, verified participants watch sponsored content, rate it, and earn micro-rewards.

_Last reviewed: 2026-11-27, against commit `50d91b7` (PR #5 merged)._

## Legend

| Marker | Meaning |
|---|---|
| 🟢 | **Done**: works as described in the proposal |
| 🟧 | **Partial**: built on one side only (usually the backend API exists but the dashboard still uses mock data), or a development stand-in for the real thing |
| 🟣 | **To do**: not started |

## Where the codebase stands

There are now two halves:

- **Backend (done at the API level).** FastAPI + PostgreSQL + Redis + Celery + S3-compatible storage, all in Docker Compose. Modules: users/auth, packages, campaigns, assets (uploads, FFmpeg, YouTube), verification, rewards (ledger), payments (deposits and withdrawals) and analytics. 40 integration tests pass against real Postgres, Redis and S3.
- **Frontend (participant dashboard now API-backed).** Login, registration, tasks, balances, history, deposits, withdrawals, packages and profile all come from the API. `DashboardContext` no longer holds mock state; the server verifies tasks and credits rewards. The one exception is the referral programme, which has no backend and shows labelled preview data (`src/data/referrals.ts`).

The participant dashboard is wired to the API (see the latest progress table). The admin dashboard (`/admin`) now exists and is fully API-backed. The advertiser dashboard (`/advertiser`) now exists too.

## Progress since the last review (2026-11-27)

| Change | Detail |
|---|---|
| **Advertiser dashboard** at `/advertiser` | Overview (live campaigns, verified views, completion, rating, spend, cost per view, budget remaining), Campaigns (create, edit, publish, pause, resume, delete drafts, per-campaign Insights with answer breakdown and recent feedback), Creatives (add YouTube videos, upload images). Open to advertisers and admins; linked from the user dashboard header. Image creatives now display in the participant task window. |
| **Fixes found while building it** | Advertisers could not create a campaign without explicitly sending `is_demo: false` (the default was `true`, which is admin-only); it now defaults to real for non-admins. Added `DELETE /campaigns/{id}` so owners can delete unpublished drafts that have no views. |

### Earlier in this review

| Change | Detail |
|---|---|
| **Participant dashboard wired to the API** | Tasks come from `/campaigns/feed`. Opening a task starts an interaction, `YouTubeAdPlayer` events are batched to `/interactions/{id}/events` every ~2.5 s, and submit goes through `/interactions/{id}/submit`; the server's verdict (verified or the rejection reason) is shown. Balances, ledger statement, 7-day trend, deposits (real per-deposit address, package from the API, dev simulate button only when the API runs in development), withdrawals (package fee and minimum), packages and profile all read from the API. |
| **Rules aligned on the server** | Any ad of 30 s or more needs exactly 29 s of real viewing (shorter ads need `min_watch_pct` of their length); campaign defaults are now `display_seconds` 30 and `min_watch_pct` 0.97. The dashboard shows the server's required time. |
| **Demo content seeded on the server** | 16 YouTube demo ads, all flagged `is_demo` and labelled "Demo" in the dashboard: 8 real commercials across Technology, Financial Services, Consumer Goods, Telecommunications, E-commerce, Education, Automotive and Travel, plus the 8 Blender open movies the dashboard used to hardcode. The six old video-less fictional campaigns are paused. |
| **Bug fixes found while wiring** | The feed marked an *abandoned* task as completed today (no reward, no way to resume); it now only counts verified or rejected attempts. Added `POST /users/me/password` (the Settings form faked success). `/health` also reports `environment`. |

| Commit | Change |
|---|---|
| `2806e6d` | Ads always start unmuted (muted only if the browser refuses sound autoplay) |
| `a46f939` | **Admin dashboard** at `/admin`: Overview, Users (search, role, KYC, ban with reason, balance credit/debit), Funds (withdrawal approve/reject, deposits) and Ads (add, hide, preview, delete). New `/admin` API, `users.banned_at`/`ban_reason` migration, 5 tests. Seed now honours `SEED_ADMIN_PASSWORD` (passed through Compose, applied to an existing admin). |
| `90a2e28` | **Ad discovery and link library**: `ad_links` table keeps every ad link ever seen; "Fetch 20 new ads" searches the YouTube Data API (needs `YOUTUBE_API_KEY`) and queues candidates; approve, pause or decline (decline removes the ad but keeps the link so it is never fetched again). 6 tests. |

## Progress before that (2026-11-06 to 2026-11-07)

| Commit / PR | Change |
|---|---|
| `641200f` | FastAPI backend, Docker deployment, API-backed auth (replaced the hardcoded login) |
| `edf0218` | Video ads served as embedded YouTube videos (`YouTubeAdPlayer`) |
| `97ed54f` | Security fix: removed the hardcoded seed admin password flagged by GitGuardian. Dev admin password is now generated or set via `SEED_ADMIN_PASSWORD`. |
| `cbbc404` | Seed reuses existing users matched by email or username (fixes the failing `migrate` step) |
| `7c8f5f0` | Ads autoplay (muted fallback), can't be paused, unlock the review at 29s and are cut at 30s. All 8 task cards have a matching YouTube video. |
| `b9a7894` (PR #3) | A 1–5 star rating is required before submitting a task |

---

## 1. Foundations

- 🟢 Project scaffold (React 19, Vite, Tailwind v4, TypeScript)
- 🟢 Marketing landing page: hero, how it works, packages, ad-interaction demo, dashboard preview, security, FAQ, CTA, footer, legal modal
- 🟢 Light/dark theme toggle
- 🟢 Shared domain types (`src/types.ts`) and typed API client (`src/lib/api.ts`)
- 🟧 Frontend framework. The proposal says React / Next.js; the project is React + Vite + React Router, with no SSR.
- 🟢 Backend API (Python / FastAPI, `/api/v1`)
- 🟢 PostgreSQL schema with Alembic migrations (users, packages, subscriptions, campaigns, assets, interactions, ledger, deposits, withdrawals)
- 🟢 Redis caching and Celery workers, with beat jobs for deposit scanning, deposit expiry and campaign status sync
- 🟢 S3-compatible object storage (SeaweedFS locally) with presigned uploads and downloads
- 🟢 FFmpeg pipeline: probe, thumbnails, image conversion to WebP
- 🟢 Docker Compose deployment: postgres, redis, objectstore, migrate, api, worker, beat, web (nginx)
- 🟢 Modular separation: users, campaigns, assets, verification, rewards, payments, analytics
- 🟧 **Secrets and configuration.** Production refuses to start with weak JWT, address-derivation or S3 secrets. Local dev still uses default passwords in `docker-compose.yml` and `deploy/seaweedfs-s3.json`.

## 2. Participant Dashboard (§4.1)

- 🟢 **Registration and authentication.** Register and log in through the API, JWT stored client-side and validated against `/users/me` on load. No OAuth yet.
- 🟧 **Identity verification (KYC).** Users have a `kyc_status` that admins can change through the API, and withdrawals require `verified`. There is no document upload or verification provider.
- 🟢 **Participation package selection.** The dashboard lists packages from the API and buys one through a per-deposit address. (The landing page's pricing cards are still static copy.)
- 🟢 **Daily task quota.** Enforced by the server per package and shown from the feed (resets each UTC day).
- 🟢 **Sponsored content discovery.** The dashboard lists the live campaign feed from `/campaigns/feed`, filterable by industry, with a visible demo label on demonstration content.
- 🟢 **Video ad player.** Embedded YouTube player: autoplays (muted when the browser blocks sound), can't be paused or scrubbed, pauses while the tab is hidden, unlocks the review after 29s of real viewing and is cut at 30s.
- 🟢 **Rating and feedback UI.** A 1–5 star rating is mandatory. Non-video tasks also ask a comprehension question.
- 🟢 **Free-text qualitative feedback.** The dashboard shows a feedback box when a campaign sets `requires_feedback` (10 character minimum, enforced by the server).
- 🟢 **Reward balance tracking.** Balances come from the ledger via the API.
- 🟢 **Deposit and withdrawal management.** The dashboard uses the real API flow (see §9 and §10). Deposits are still confirmed by the development simulator, not a real chain.
- 🟢 **Task completion and transaction history.** The Activities tab is built from the ledger and rejected interactions. Referral rows exist in the type but no real data yet.
- 🟧 **Account and security settings.** Display name and password change use the API. Payout addresses are saved on the device only. 2FA is a read-only flag shown as "coming soon" (no TOTP).
- 🟢 Notification toasts for completed actions

## 3. Advertising Campaign Engine (§4.2)

- 🟢 Campaign model: name, brand, category, objective, schedule, daily limit, reward rate, budget, watch rules, rating prompt, question, options, demo flag
- 🟢 Campaign create, update and status API (advertisers and admins)
- 🟢 Creative uploads: direct upload, presigned upload, reprocessing, and YouTube registration with optional Data API metadata
- 🟧 **Audience targeting.** A `targeting` field is stored; the feed does not filter on it yet.
- 🟢 Campaign activation and expiry (scheduled status sync job)
- 🟢 Campaign performance tracking (advertiser analytics endpoint)
- 🟢 Advertiser dashboard UI: add creatives, configure campaigns and budgets, publish or pause, monitor engagement
- 🟣 Advertiser billing: budgets are allocated per campaign but nothing charges or funds them yet
- 🟣 Campaign review: an advertiser can publish their own campaign immediately; there is no admin approval step
- 🟣 Advertiser sign-up: new accounts register as participants and an admin must change the role

## 4. Attention Verification Engine (§4.3)

- 🟢 **Minimum watch duration.** The server rejects submissions without enough elapsed and watched time (29 s for ads of 30 s or more). The dashboard sends playback events and unlocks the review from the server's requirement.
- 🟢 Playback-event tracking on the server: play, pause, progress, seek, hidden and visible, with watched time accrued only from real forward playback
- 🟢 **Mandatory rating and question.** Enforced by the server (rating 1–5, valid option, correct answer when set) and used by the dashboard for every task, including video ads.
- 🟢 Duplicate prevention and per-campaign daily limits (server)
- 🟢 Suspicious-playback detection: seeks ahead and impossible progress are counted, and more than 3 rejects the interaction
- 🟢 User and session verification (JWT on every interaction call; interactions belong to their user)
- 🟢 **Server-side verification before rewards are credited.** Rewards are credited only by the API; the dashboard just displays the result.

## 5. Administrative Dashboard (§4.4)

The admin dashboard lives at `/admin` (admins only, linked from the user dashboard header) and talks to the API.

- 🟢 User management: search, filter by role or banned status, change role, ban with a recorded reason, unban (a banned user's token stops working immediately)
- 🟢 KYC review (set `kyc_status` per user)
- 🟢 Funds: ledger-based credit or debit of a user's balance (cannot overdraw), deposits list
- 🟢 Withdrawal monitoring and approval (approve with payout hash, reject with reason)
- 🟢 Ad management: add from a YouTube URL, hide or show, preview, delete (extra confirmation when the ad has recorded views)
- 🟢 Ad discovery: fetch 20 new candidate ads, approve, pause or decline; permanent link library of every ad link seen
- 🟧 Package management (create and edit via API; no UI)
- 🟧 Reward rate configuration (reward and budget are set when an ad is added or approved; no edit UI for existing campaigns)
- 🟣 Fraud and suspicious-activity monitoring view (the overview shows a suspicious-events count only)
- 🟢 Platform analytics overview
- 🟣 User support management
- 🟣 System configuration and audit log UI (ban reasons and balance-adjustment notes are stored; other admin actions are not logged)
- 🟢 Role-based permissions (participant, advertiser, admin) on the API

## 6. Demo Advertising Content (§5)

- 🟢 **Dashboard ad library.** The dashboard serves the API feed. The seed provides 16 YouTube demo ads (8 real commercials across the proposal's industries, plus the 8 Blender open movies), inside the 10–20 target.
- 🟢 **Backend demo campaigns.** Seeded on the server with video creatives. The six older fictional-brand campaigns without video are paused by the seed.
- 🟢 Demo vs. production flag on campaigns (`is_demo`)
- 🟢 A visible "Demo" label on task cards and "Demonstration content" in the task window
- 🟣 Dummy MP4 creatives (H.264/AAC, 360p–720p, 16:9, 15–60 s) with thumbnails
- 🟢 Creatives can be swapped through the API without schema changes

## 7. Participant Engagement Workflow (§6)

| Step | Status |
|---|---|
| 1. Registration | 🟢 Through the API |
| 2. Identity verification | 🟧 Status field and admin API; no provider |
| 3. Package selection | 🟧 Real API flow in the dashboard; deposits confirmed by the development simulator |
| 4. Content discovery | 🟢 Dashboard serves the API feed |
| 5. Ad engagement | 🟢 Autoplaying, unpausable 30s YouTube ads |
| 6. Rating and evaluation | 🟢 Mandatory star rating (free-text feedback 🟧) |
| 7. Task verification | 🟢 Server-verified; dashboard wired |
| 8. Reward allocation and notification | 🟢 Ledger credit on the server; dashboard shows the result and a toast |

## 8. Reward and Participation Model (§7)

- 🟢 Per-campaign reward rate (the dashboard shows each task's own reward)
- 🟢 Reward calculation checks budget, quota, verification and platform fee before crediting
- 🟢 Append-only ledger with sub-accounts (deposits, rewards, pending withdrawal, withdrawn, fees, packages); balances are sums of entries
- 🟧 **Non-guaranteed reward messaging.** Neutral wording is in place; legal and compliance review still needed.

## 9. Deposits and Blockchain Integration (§8)

- 🟢 Networks: TRC-20, ERC-20 and Polygon. (Confirm the exact assets in the UI: USDT TRC-20, USDT ERC-20, USDC Polygon.)
- 🟢 Unique deposit address per deposit (deterministic derivation; no private keys stored)
- 🟢 Confirmation counting (12 by default, configurable) with pending, confirmed, underpaid and expired states
- 🟢 Package activation when a deposit confirms
- 🟢 Scheduled scanning of pending deposits and expiry of stale ones
- 🟧 **Blockchain monitoring.** The `ChainMonitor` seam exists, but the only implementation is the development simulator (`/deposits/{id}/simulate`). No RPC provider yet.
- 🟧 **Address validation.** Payout addresses are validated per network. Token-contract validation needs the real monitor.
- 🟣 Automated reconciliation against the chain
- 🟣 Production custody: HD-wallet xpub derivation or a custody provider
- 🟣 Blockchain explorer links in deposit history

## 10. Wallet and Withdrawals (§9)

- 🟢 Ledger separates deposits, rewards, pending amounts and withdrawn funds
- 🟢 Withdrawal requests check KYC, active package, minimum amount, balance and network address, and charge the per-package fee
- 🟢 Admin approval or rejection, with the reserved amount reversed on rejection
- 🟢 **Dashboard.** Balances and the withdrawal flow use the API (package fee and minimum shown from the active package).
- 🟧 **Payout wallet whitelist.** UI only; the server doesn't enforce it.
- 🟣 Real on-chain payout dispatch (approval currently records a transaction hash supplied by the admin)

## 11. Analytics and Reporting (§10)

- 🟢 **Participant analytics.** The Overview tab's 7-day trend comes from `/analytics/me`.
- 🟧 **Advertiser analytics.** API covers verified views, completion, average rating, feedback and budget use. No UI.
- 🟢 **Admin analytics.** Shown on the admin Overview tab.

## 12. Security and Platform Integrity (§12)

- 🟢 Authentication and sessions (bcrypt passwords, JWT); hardcoded client credentials removed
- 🟢 Hardcoded seed admin password removed from the code. It remains in git history (commits `f672624`, `641200f`), so any environment that used it must have it changed.
- 🟧 KYC integration (status field and withdrawal gate; no provider)
- 🟢 Server-side task validation, duplicate prevention and suspicious-playback detection
- 🟣 Rate limiting
- 🟧 Secure payment verification (confirmation counting done; real chain monitoring to do)
- 🟢 Financial audit trail through the append-only ledger
- 🟣 Admin action audit logs
- 🟢 Role-based permissions on the API
- 🟣 Encryption of sensitive data at rest
- 🟣 Real two-factor authentication (TOTP)

## Out-of-proposal items in the codebase

- 🟢 **Referral and network system** (Network tab, 3 levels, commissions). Frontend mock only. Decide whether it stays: multi-level commissions on top of paid entry packages can raise regulatory concerns alongside the "no guaranteed returns" positioning.
- 🟧 **`@google/genai` dependency and AI Studio metadata.** Still present and unused. Remove them or define what they're for.

## Known inconsistencies to resolve

- Campaigns created before this change keep their stored defaults (`display_seconds` 15, `min_watch_pct` 0.9). Ads of 30 s or more are unaffected because the server now requires a flat 29 s; shorter ads and image creatives still use the stored values.
- The referral programme shows preview data only and has no backend. Its "Network bonuses" figure is not part of the real balance.
- The type check (`npm run lint`) cannot catch React or context type errors because `@types/react` is not installed. Add `@types/react` and `@types/react-dom`, then fix what it finds.
- Payout addresses are stored per device (localStorage). The server does not enforce a whitelist.

---

## Suggested next milestones

1. ✅ **Wire the participant dashboard to the API.** Done; verified end to end (real player events, server verification, ledger credit).
2. ✅ **Align ad rules and demo content on the server.** Done (29 s rule, 30 s defaults, 16 seeded demo ads).
3. ✅ **Admin dashboard v1.** Done (see §5). Still to do: package editor, campaign editor, audit log.
4. ✅ **Advertiser dashboard.** Done (see §3). Still to do: billing/funding of budgets, an admin approval step, advertiser sign-up.
5. **Real blockchain deposits.** RPC-backed `ChainMonitor` and production address derivation, starting on testnets; reconciliation and explorer links.
6. **Security hardening.** Rate limiting, TOTP 2FA, admin audit logs, server-enforced payout whitelist, dev secrets moved to `.env`.
7. **KYC provider integration** and withdrawal policy enforcement.
8. **Housekeeping.** Decide on the referral system and remove the unused `@google/genai` dependency.
