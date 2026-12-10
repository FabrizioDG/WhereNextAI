# Deploying WhereNext AI on Render + Neon (free)

Verified against the Render and Neon documentation on 2026-12-07. Both platforms change their
free tiers; re-read the linked pages before relying on the numbers.

## Verdict

Yes — this is the cheapest sensible target for a personal project: **$0/month**, two free Render
web services and a free Neon Postgres database. Render's ephemeral filesystem stops mattering
because the only state that must survive (accounts, sessions, search history, the provider cache
and the researched destination reports) lives in Postgres, outside Render.

```
browser ──HTTPS──> wherenext-web (Next.js, Render free)
                        │  /api/* rewritten server-side (BACKEND_URL)
                        ▼
                   wherenext-api (FastAPI, Render free, no disk)
                        │  SQLAlchemy + psycopg 3, TLS
                        ▼
                   Neon Postgres (free, eu-central-1, scales to zero when idle)
```

Trade-off: both Render services and the Neon compute sleep when idle. The first visit after a
quiet period takes roughly 1–2 minutes (Render wake-up + Neon resume); after that the app is
fast. That is the price of $0.

## What the free tiers give you

| Resource | Free allowance | Enough for |
|---|---|---|
| Render web service (×2) | 512 MB, 0.1 CPU; 750 instance hours/month per workspace, shared | a few visits a day |
| Render sleeping | spins down after 15 min without traffic; ~1 min to wake | — |
| Render bandwidth | 5 GB/month included | text/JSON only, fine |
| Neon compute | 100 CU-hours/project/month (0.25 CU ≈ 400 h awake) | sleep-to-zero keeps this tiny |
| Neon storage | 1 GB/project (20 GB per account) | history + reports, kilobytes each |
| Neon egress | 5 GB/project/month | fine |
| Neon restore | 6-hour instant restore, 1 manual snapshot | portfolio-grade |
| DeepSeek / SerpApi / Tavily / Open-Meteo | unchanged, see the README | your own keys |

**The 750 hours are shared by all free services in the workspace.** Two services awake 24/7 would
need 1,440 hours and get suspended until the next month — that is why both services must be
allowed to sleep. Don't add an uptime pinger to keep them warm. With sleep, a handful of visits
per day consumes a few hours per month.

Neon suspends compute after 5 minutes of inactivity and resumes on the next connection
(~0.5–1 s), so the database costs almost nothing while you are not using the app.

## 1. Create the Neon database

1. Sign up at <https://console.neon.tech>; the Free plan is the default at signup.
2. **New project**: pick the region closest to the Render service — **AWS eu-central-1
   (Frankfurt)** if Render runs in Frankfurt. The default Postgres version is fine.
3. Open **Connect** and copy the **pooled** connection string (the toggle *Connection pooling*
   is on by default, the host contains `-pooler`):
   ```
   postgresql://user:password@ep-xxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```
   This is the value for `DATABASE_URL` on Render. The pooled endpoint is the right one for a web
   app: it survives app restarts and connection churn.
4. Keep the **direct** string too (same URL without `-pooler`). You need it for `pg_dump` and for
   Alembic, because those want a single continuous session.
5. Optional: run `psql "<direct-url>"` once to confirm access; nothing else has to be created —
   the app builds its tables on first start.

## 2. Deploy on Render

1. Push this repository to GitHub (private is fine).
2. **New → Blueprint**, pick the repository. Render reads [`render.yaml`](../render.yaml):
   `wherenext-api` (free, Python 3.12) and `wherenext-web` (free, Node 24, proxies `/api/*`).
3. When prompted for the `sync: false` variables, paste:
   - `DATABASE_URL`: the Neon **pooled** connection string from step 1.
   - `ADMIN_PASSWORD`: a real password (this is the first administrator).
   - `SERPAPI_KEY`, `TAVILY_API_KEY`, `DEEPSEEK_API_KEY`: your provider keys.
   The prompt happens only on first creation; later edits go to **Environment** on each service.
4. Wait for both deploys. The backend runs `pip install -r requirements.txt` and then
   `uvicorn app.main:app --host 0.0.0.0 --port $PORT`; on boot it creates the missing tables in
   Neon and the bootstrap admin from `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
5. Open the frontend URL (`wherenext-web.onrender.com`, possibly with a suffix), sign in, and
   immediately change the password under **Account**. Create member accounts under **Users**.
   The default bootstrap email `admin@wherenext.local` is a valid login handle: accounts are
   local to the app, there is no email delivery.

## 3. Verify

- `https://<frontend>/api/health` → `{"status":"ok","mode":"live",...}` (public, goes through the
  Next.js proxy).
- Run one search: the form returns at once and a live progress card lists discovery, climate and
  each researched destination. The stream goes through the same Next proxy
  (`/api/search/jobs/*`), which streams `text/event-stream` and keeps it alive with a heartbeat.
  Reloading the tab reattaches to the run; the result is in **History** as soon as it finishes.
- The usage strip matches the SerpApi/Tavily dashboards (it reads their account endpoints), and
  it still shows the same numbers after a **Restart** (`usage_counters` in Neon).
- **Services → wherenext-api → Restart**, then reload **History**: the search must still be
  listed. This proves the data is in Neon and not on Render's ephemeral disk.
- Restart Neon's compute in the Neon console and reload; `pool_pre_ping` reconnects the app
  instead of failing on a stale connection.
- Optional: set `DATA_MODE=fixture` (and remove provider keys) to demo the UI without spending.

## 4. Why this works with the code as it is

- `DATABASE_URL` accepts the libpq strings Neon gives you. `resolve_database_url` normalizes
  `postgres://` / `postgresql://` to `postgresql+psycopg://`, so psycopg 3 is used without
  editing the URL.
- `psycopg[binary]` is in `backend/requirements.txt`; SQLite remains the local default and needs
  no configuration.
- `pool_pre_ping=True` on the engine discards connections that Neon closed while the app slept.
- For the psycopg driver the app disables automatic prepared statements
  (`prepare_threshold=None`), because Neon's pooler is PgBouncer in transaction mode.
- The app creates missing tables (`Base.metadata.create_all`) on every boot, so a fresh Neon
  database needs no manual schema step.
- Everything persisted is portable SQL: users, sessions, search history, provider cache,
  `destination_reports`, `search_jobs` and the `usage_counters`.
- Long searches are proxied through Next, and that proxy aborts after 30 s by default. A cold
  live search (destination research for every candidate) takes longer, which used to show a
  false 500 in the browser while the backend finished and saved the run;
  `experimental.proxyTimeout` in [`next.config.ts`](../frontend/next.config.ts) now allows
  300 s. Render's own limit is far higher (HTTP responses up to 100 minutes), so the proxy was
  the constraint.

## 5. Where the provider usage lives

Provider usage now survives restarts. SerpApi and Tavily numbers come from the providers' own
account endpoints (`GET /account.json`, `GET /usage`), cached for a minute, so they match the
dashboards and cannot reset with a deploy. The same values are written to the `usage_counters`
table in Neon, together with the Open-Meteo daily request count (Open-Meteo has no usage
endpoint), so the per-run budget guard also reads a value that survives a deploy. If a provider
call fails, `/api/usage` falls back to the stored counter, which can be stale until the provider
answers again.

Search history, accounts, the climate/flight cache and the researched destination reports are all
in Neon and survive restarts.

The Alembic history is kept current on the deployed database (`alembic upgrade head`, currently
0004). The app still calls `create_all` on boot, so a fresh database needs no manual step; the
migration matters when the schema changes on a populated one.

## 6. Operations

- **Cold starts.** Expect ~1–2 minutes on the first visit after idle (Render wakes both services,
  then Neon resumes). Subsequent requests are normal.
- **Deploys.** Render deploys are zero-downtime for diskless services; each push to the watched
  branch deploys both services (the frontend rebuild is the slower one, ~1–2 min).
- **Migrations.** Tables are created automatically on boot. Alembic is only for changing an
  existing schema; free Render services have no Shell, so run it from your machine with the Neon
  **direct** URL:
  ```bash
  cd backend
  DATABASE_URL="postgresql://...direct..." alembic upgrade head
  ```
- **Copy your local SQLite data (one-off).** Stop the local backend, then from `backend/`:
  ```bash
  python -m scripts.copy_to_postgres
  ```
  It asks for the Neon connection string (hidden input; the *direct* endpoint is recommended, the
  pooled one also works), creates the schema, copies users, sessions, search history, provider
  cache and destination reports in foreign-key order, keeps rows already present on the target
  (safe to re-run), resets the id sequences and prints per-table counts. The local
  `data/wherenext.db` is only read. If the target already has a bootstrap admin, that account is
  kept and the local one with the same email is skipped.
- **Backups.** Use Neon: 6-hour instant restore and one manual snapshot on Free; `pg_dump` with
  the **direct** URL for a portable copy:
  ```bash
  pg_dump "postgresql://...direct..." --no-owner --format=custom > wherenext.dump
  ```
- **Changing providers.** Swap `DATABASE_URL` for another Postgres (Supabase, Railway, a local
  Postgres); nothing in the code is SQLite-specific except the optional WAL pragmas.
- **Secrets** are Render environment variables only. `.env*` is gitignored; `.env.example` lists
  every knob.

## 7. If you would rather pay ~$7.25 and skip Neon

The alternative keeps SQLite on a Render persistent disk: backend on `0.5c-512mb`, a 1 GB disk
mounted at `/var/data`, `DATA_DIR=/var/data`, no `DATABASE_URL`, no Neon. It removes the double
cold start and the Neon dependency, but adds $7.00 + $0.25/month, disables zero-downtime deploys
(Render stops the instance before swapping it) and requires a real SQLite backup routine: Render's
disk snapshots are not a safe restore path for a live database. For "little free use", Neon + free
Render is the better trade.

## 8. Troubleshooting

| Symptom | Likely cause |
|---|---|
| Backend deploy fails at `pip install` | `PYTHON_VERSION` must be fully qualified: keep `3.12.15`. |
| `ModuleNotFoundError: psycopg` | `psycopg[binary]` missing from `requirements.txt` (it is pinned there). |
| `connection failed: SSL required` / TLS errors | Keep `?sslmode=require` in `DATABASE_URL`. |
| `invalid connection option "channel_binding"` | Old libpq build: drop `&channel_binding=require` and keep `sslmode=require`. |
| `too many connections` / `remaining connection slots are reserved` | Use the pooled (`-pooler`) URL, not the direct one, for the web service. |
| 502 from the frontend on `/api/*` | Backend asleep or down, or `BACKEND_URL` blank at the frontend build; check the backend log and redeploy the frontend. |
| Login succeeds, then every request is 401 | You are mixing hosts: use the frontend URL only; `SESSION_COOKIE_SECURE=true` needs HTTPS (Render provides it). |
| Search returns 503 | `DATA_MODE=live` with a missing key, or the provider quota is exhausted. |
| Data gone after a deploy | `DATABASE_URL` fell back to SQLite: the variable is missing/typo'd on the backend service. |
| Free services suspended at month end | The 750 shared instance hours are used up (usually an uptime pinger, or the services never slept). |

## Sources

- [Render: Deploy for Free](https://render.com/docs/free) — ephemeral filesystem, no disks on
  Free, 15-minute spin-down, 750 instance hours/workspace, 5 GB bandwidth, no Shell on Free.
- [Render: Blueprint YAML](https://render.com/docs/blueprint-spec) — `plan: free`, `envVars`,
  `fromService`, `sync: false`.
- [Render: private network](https://render.com/docs/private-network) — free services can send but
  not receive private traffic; the Neon connection is public HTTPS/TLS, unaffected.
- [Render: environment variables](https://render.com/docs/environment-variables) —
  `RENDER_EXTERNAL_URL`, `PORT` (default 10000), available at build and runtime.
- [Neon: plans](https://neon.com/docs/introduction/plans) — Free: 100 CU-hours/project/month,
  1 GB storage, 5 GB egress, scale-to-zero after 5 min, 6 h instant restore, 1 snapshot.
- [Neon: connect from any app](https://neon.com/docs/connect/connect-from-any-app) — pooled vs
  direct connection strings, `sslmode=require`, port 5432.
- [Neon: connection pooling](https://neon.com/docs/connect/connection-pooling) — PgBouncer
  transaction mode, why migrations and `pg_dump` need the direct endpoint.
