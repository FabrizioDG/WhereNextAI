# WhereNext AI

Personal travel discovery and intelligence. Given your departure airports, flexible dates,
trip length, budget and interests, WhereNext suggests where to go next — and is explicit
about what is measured, estimated or still unknown.

**Status: P2 core and P2b complete.** Live discovery, historical climate, deterministic
ranking, shortlist fare/hotel confirmation, selectable budget scope, full-trip cost research
(Tavily + DeepSeek + ECB rates), 12-month climate with preferences, MapLibre map, a persistent
SQLite cache and a far-window Google Flights fallback work end-to-end. Sign-in is required:
every account has its own search history and an administrator manages accounts. Destination
detail pages, occupancy handling, Alembic migrations and the evaluation suite remain (see
[docs/PLAN.md](docs/PLAN.md)).

![WhereNext AI live results with map, shortlist comparison and ranked cards](docs/screenshot-p2-live.png)

Fixture mode, no keys required:

![WhereNext AI fixture results](docs/screenshot-p0.png)

Continent/country targeting, example Japan (curated Flights fallback):

![WhereNext AI results filtered to Japan](docs/screenshot-asia-live.png)

## What works today

- **Search form**: origins, earliest departure / latest return, min–max nights, travellers,
  budget per person, max flight hours, interests.
- **Fixture mode**: 17-city synthetic dataset, no API calls, clearly labelled.
- **Live mode**:
  - Hybrid discovery: Google Travel Explore names the destinations (1–4 searches), then
    Google Flights prices your exact dates on those destinations only when fewer than three
    Explore sample itineraries fall inside your window. Europe comes from Explore's own finds
    (it is Europe-heavy); the rest of the world comes from the curated 46-airport list.
  - Party-total fares converted to per-person fares.
  - Open-Meteo historical climate for the departure month across three sample years.
  - Deterministic weighted ranking; missing data excluded and weights renormalized.
  - Top 3 shortlist; Google Hotels lodging estimates only when the search asks for them (UI
    checkbox, `include_hotels: true`, off by default — one SerpApi search per shortlisted
    destination). Discovery already priced the fares, so the shortlist spends nothing on
    Flights.
  - **Destination targeting**: optional continent and country; empty means worldwide. The
    curated list is filtered by scope before the lookups, so a narrow scope costs fewer searches.
  - **Flight alternatives**: the card shows the cheapest direct option (or fewest-stops
    alternative) next to the cheapest overall itinerary used for the budget.
  - **Independent controls**: "Hotel estimates" decides whether lodging is searched at all;
    "Budget covers" decides whether the budget compares the flight alone or flight + one
    lodging unit. Hotel filters (minimum rating 3.5/4.0/4.5, free cancellation, hotels only by
    default) appear only when lodging estimates are on.
  - Dates: Explore samples keep the dates Google chose (they are real itineraries); the
    Flights fallback prices exactly your dates and is labelled "Date-specific fares".
  - Per-person known costs with scope-aware verdicts (`within`/`over`/`unknown`), freshness
    and completeness labels.
  - MapLibre map and a comparison table.
- **Local weight sliders**: changing weights re-ranks candidates in the browser without any
  API call.
- **Destination research (P2e, in progress)**: every candidate that passes the hard filters
  gets two Tavily searches (activities/events/food; local costs) and one DeepSeek extraction
  returning daily and nightly ranges, a fit score per *free-text* interest, and up to five
  sourced highlights with event dates. Each report is stored in `destination_reports`
  (destination + travel year + month + prompt version, 90 days; partial reports 30) and
  attached to the candidate, so a repeat search costs no Tavily credits. The researched cost
  range feeds the budget weight and the interest fit feeds the interests weight in the initial
  ranking; the popup on every researched card shows the per-interest evidence, the dated
  activity/event/food highlights with their source links, and the report freshness. Snippet text
  is treated as untrusted data (never as instructions), only http(s) sources are stored and
  rendered, and implausible prices are rejected even when a snippet states them. Prices without
  a supporting snippet, events outside the travel window and unsourced highlights are dropped.
- **Climate preferences and 12-month climatology**: a preference selector (mild / warm and
  dry / hot / cool and dry) is blended into the climate score, and shortlisted cards show a
  12-month comfort strip with the best months and the travel month highlighted. Both use the
  existing Open-Meteo historical cache and add one archive request per shortlisted destination.
- **Usage strip**: a thin bar under the header shows this month's SerpApi searches, Tavily
  credits and today's Open-Meteo requests against configurable self-imposed caps, plus the
  **DeepSeek account balance** from the official `GET /user/balance` endpoint (account-wide,
  includes other tools; the API does not expose total spend). It refreshes after each search.
- **Accounts and sessions**: email/password sign-in with scrypt password hashes, HttpOnly
  session cookies, an admin bootstrap on first start, and an admin page to create accounts,
  promote/demote admins, disable access, reset passwords and delete users. Members edit their
  own display name and password.
- **Search history**: every search is saved per user with its full result snapshot. The
  History page lists, paginates and deletes entries; "Reopen" restores the original form and
  results without new provider calls or refreshed prices.
- **Background searches with live progress**: `POST /api/search/jobs` returns an id immediately
  and runs the search in the background; the UI streams it over SSE
  (`GET /api/search/jobs/{id}/events`) and shows one card per stage (discovery, climate, one
  event per researched destination with cached/failed flags, shortlist, ranking) plus elapsed
  time. `GET /api/search/jobs/{id}` is the polling/reload fallback, and the run survives a tab
  reload and lands in History when it finishes. The synchronous `POST /api/search` remains for
  scripts. Like the rest of the API, the job endpoints are per-user.
- **Persistent SQLite cache**: climate 180 days, Flights 1h, Hotels 6h. Repeated
  searches and backend restarts reuse provider responses instead of paying again.
- **Transparency**: score coverage, filter counts, provider calls, SerpApi monthly usage,
  timestamps, limitations and "what this does not tell you".

Not implemented yet: destination detail pages (the card popup is the current detail view),
occupancy/multi-room handling, the evaluation suite, deep research and chat.

## Quickstart (fixture mode)

Requirements: Python 3.12+ and Node.js 20.9+. [`uv`](https://docs.astral.sh/uv/) is
recommended but plain `venv`/`pip` works.

```bash
# 1. Backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
cd backend
uvicorn app.main:app --reload --port 8000
```

```bash
# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The Next.js server proxies `/api/*` to
`http://127.0.0.1:8000` (override with `BACKEND_URL` in `frontend/.env.local`).

On the first backend start, if no administrator exists, the app creates one from
`ADMIN_EMAIL` / `ADMIN_PASSWORD` (defaults: `admin@wherenext.local` / `wherenext-admin`, with a
startup warning). Sign in, use **Users** to create member accounts, and change the default
password in **Account** before sharing access.

## Deploy on Render (free)

A [`render.yaml`](render.yaml) Blueprint runs the FastAPI backend and the Next.js frontend as two
free Render web services; the database is a free [Neon](https://neon.tech) Postgres, so the
accounts, sessions, search history, provider cache and destination reports survive Render's
ephemeral filesystem. **$0/month** for personal use, at the price of a 1–2 minute cold start
after idle (both Render and Neon sleep). Steps, limits, backups and troubleshooting:
[docs/DEPLOY_RENDER.md](docs/DEPLOY_RENDER.md).

SQLite remains the local default; the same code runs on Postgres through `DATABASE_URL` (psycopg 3
is already in `backend/requirements.txt`, and `postgres://` URLs are normalized automatically).
Existing local data moves to Neon with `cd backend && python -m scripts.copy_to_postgres` (it
prompts for the connection string).

## Enabling live mode

1. Copy `.env.example` to `.env` in the project root and add your keys.
2. Set `DATA_MODE=live`.
3. Restart the backend.

```env
DATA_MODE=live
SERPAPI_KEY=...
SERPAPI_MONTHLY_CAP=250
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
TAVILY_API_KEY=
COST_RESEARCH_ENABLED=true
COST_RESEARCH_TTL_DAYS=90
TAVILY_SEARCHES_PER_RUN=80
LLM_CALLS_PER_RUN=40
GEOAPIFY_API_KEY=
DATABASE_URL=sqlite:///./data/wherenext.db
```

A cold live search makes **2–11 SerpApi calls**: 1–4 Explore searches first, then either three
Google Flights fare confirmations for the shortlist (when Explore samples already fit your
dates) or up to 10 Flights lookups on the destinations Explore named (when they do not). The
per-run cap is 14; turning on "Hotel estimates" adds up to 3 Hotels searches, so lodging is
only paid for when it is wanted. Expect ~36 Open-Meteo requests for 12 destinations × 3 years.
It takes a few seconds on a cold cache and near-zero provider calls on a repeat.
The SerpApi and Tavily counters are read from the providers' account endpoints (SerpApi
`/account.json`, Tavily `/usage`) and stored in the `usage_counters` table next to the cache,
accounts and search history in `data/wherenext.db` (Neon when deployed).

`DATA_MODE=fixture` is the safe default. Live mode is never a silent fallback: a missing key
or exhausted monthly cap returns a clear `503`.

## Open-Meteo usage and limits

Open-Meteo's free tier is non-commercial: **600 calls/min, 5,000/hour, 10,000/day and
300,000/month**, with attribution (CC BY 4.0). Requests longer than 2 weeks or with more than
10 variables count as multiple calls; the app's one-month, 4-variable requests weigh roughly
2–3 calls each.

For one cold live search the app fetches the departure month for each of the ~12 candidates
in 3 sample years: **12 × 3 = 36 HTTP requests**, roughly 72–108 weighted calls. That is well
inside the daily limit, and the summaries are cached in SQLite for **180 days**, so repeated
searches for the same destination/month/year tuple make **zero** Open-Meteo calls.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DATA_MODE` | `fixture` or `live` | `fixture` |
| `ADMIN_EMAIL` | Bootstrap administrator (created only when no admin exists) | `admin@wherenext.local` |
| `ADMIN_PASSWORD` | Bootstrap administrator password | `wherenext-admin` |
| `SESSION_TTL_DAYS` | Session lifetime in days | `7` |
| `SESSION_COOKIE_SECURE` | Require HTTPS for the session cookie | `false` |
| `HISTORY_MAX_PER_USER` | Stored searches kept per user (oldest pruned) | `100` |
| `SERPAPI_KEY` | Google Flights discovery, shortlist re-check, Hotels | empty |
| `SERPAPI_MONTHLY_CAP` | Self-imposed monthly search cap | `250` |
| `HOTEL_ESTIMATES_ENABLED` | Operator kill-switch for Google Hotels estimates | `true` |
| `TAVILY_API_KEY` | Tavily destination research (activities, events, food, costs) | empty |
| `COST_RESEARCH_ENABLED` | Operator kill-switch for destination research | `true` |
| `COST_RESEARCH_TTL_DAYS` | Reuse a stored report for this many days (partial: 30) | `90` |
| `TAVILY_SEARCHES_PER_RUN` | Per-run research breaker (2 searches per destination) | `80` |
| `LLM_CALLS_PER_RUN` | Per-run extraction breaker (1 per destination) | `40` |
| `TAVILY_MONTHLY_CAP` | Self-imposed monthly Tavily ceiling (also the research budget) | `1000` |
| `OPEN_METEO_DAILY_REQUEST_CAP` | Approximate Open-Meteo request ceiling for the strip | `10000` |
| `DEEPSEEK_API_KEY` | LLM extraction, synthesis, chat (P3) | empty |
| `DEEPSEEK_BASE_URL` | OpenAI-compatible base URL | `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | Current model ID | `deepseek-flash` |
| `GEOAPIFY_API_KEY` | Optional geocoding (P2b/P3) | empty |
| `DATABASE_URL` | SQLite cache/database or a Postgres URL (default: `<DATA_DIR>/wherenext.db`) | `sqlite:///./data/wherenext.db` |
| `DATA_DIR` | Mutable runtime files: usage counters and the default SQLite location | `<repo>/data` |
| `BACKEND_URL` | Frontend proxy target (`frontend/.env.local`) | `http://127.0.0.1:8000` |

`DEEPSEEK_MODEL` defaults to `deepseek-flash`; the legacy `deepseek-chat` was retired on
2026-07-24.

## API

All endpoints except `GET /api/health` and `POST /api/auth/login` require the session cookie.

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/login` | `{email, password}` → user; sets the HttpOnly session cookie |
| `POST /api/auth/logout` | Revokes the current session |
| `GET /api/auth/me` | Current user (`401` when signed out) |
| `PATCH /api/auth/me` | Display name and/or password (current password required) |
| `GET /api/history` | Paginated summaries of the caller's saved searches |
| `GET /api/usage` | Provider counters against caps, plus the DeepSeek account balance |
| `GET /api/history/{id}` | Stored request + full response snapshot (`404` for other users) |
| `DELETE /api/history/{id}` | Delete one stored search |
| `GET /api/admin/users` | Admin: accounts with per-user search counts |
| `POST /api/admin/users` | Admin: create an account |
| `PATCH /api/admin/users/{id}` | Admin: name, password, admin flag, active flag |
| `DELETE /api/admin/users/{id}` | Admin: delete an account and its history |

`GET /api/health` → `{"status":"ok","mode":"fixture","version":"0.1.0","hotels_enabled":true}`

`POST /api/search` (authenticated) takes:

```json
{
  "origin_airports": ["MXP", "LIN"],
  "earliest_departure": "2027-01-10",
  "latest_return": "2027-01-31",
  "duration_min": 3,
  "duration_max": 7,
  "travelers": 2,
  "budget_per_person_eur": 650,
  "budget_scope": "flights_and_lodging",
  "include_hotels": true,
  "continent": null,
  "country": null,
  "hotel_preferences": {
    "min_rating": 4.0,
    "free_cancellation": false,
    "include_vacation_rentals": false
  },
  "max_flight_hours": 5,
  "interests": ["food", "culture"],
  "climate_preferences": [],
  "weight_config": { "budget": 0.35, "climate": 0.25, "interests": 0.2, "logistics": 0.1, "context": 0.1 }
}
```

Response: `mode`, `generated_at`, `candidates[]` (destination, flight, alternative flight,
climate, 12-month `monthly_climate`, cost, score, component scores, coverage, shortlist flag,
budget verdict, warnings) and `meta` (shortlist IDs, budget scope, hotel capability, provider
calls by provider, Tavily/LLM call and token counts, SerpApi monthly usage, filter counts,
warnings). For `budget_scope=full`, `cost` carries `daily_spending_min/max`, the basis and
sources, lodging ranges and source, `research_confidence`, range totals and `completeness`.

Validation: dates ordered, min nights fit in the window, departure not in the past, max
flight time positive, at least one positive weight.

## Ranking and costs

Default weights: budget 35%, climate 25%, interests 20%, logistics 10%, context 10%.

| Component | Source |
|---|---|
| Climate | historical high/low and wet-day fraction vs a comfort heuristic (ideal daily high 24 °C) |
| Interests | researched fit per requested interest (0–100 with citations); curated airport tags only when nothing was scored |
| Logistics | flight duration relative to the max, plus stops |
| Budget | researched total for the selected scope vs the cap: 100 when the whole range fits, `100 × budget / total_min` when it is over, linear in between |
| Context | **unknown until research evidence exists (P3)** |

Interests come from free text: each requested interest counts, so evidence for one of three is a
partial match (not a perfect one). Missing components are excluded and the remaining weights
renormalized; coverage is shown per card. Candidates whose research is missing or partial are
marked **Provisional** and lose ties against complete ones. The shortlist uses the top 3 by
score before cost confirmation.

### Destination scope

`continent` and `country` are optional; both empty searches anywhere. Country names are
canonicalised against an ISO country/continent table. Discovery runs on a curated global list
(46 airports) with one date-specific Google Flights lookup per destination, because Google
Flights cannot search without a destination. The list is filtered by scope before the lookups,
and a country without a curated airport returns an explicit no-results reason rather than a
generic empty page.

The card may also show an **alternative flight**: the cheapest direct itinerary if the
provider returned one, otherwise the cheapest option with the fewest stops. The budget still
uses the cheapest overall itinerary; the alternative is extra information, not a separate
quote.

### Budget scope

`budget_scope` decides what the per-person cap is compared with:

| Scope | Budget check | Lodging fetched? |
|---|---|---|
| `flights_and_lodging` (default) | confirmed round-trip flight + one lodging unit ÷ travellers | SerpApi when requested, otherwise a research estimate |
| `flights` | confirmed round-trip flight only | no (shortlist costs flight only) |
| `full` | flight + lodging + daily spending (researcher ranges) | SerpApi when requested, otherwise a research estimate |

Flights above the budget are filtered at discovery in every scope. A shortlisted candidate
whose estimated minimum exceeds the budget is removed with a warning. The full-trip verdict is
range-aware: `within` when the estimated maximum fits, `over` when the estimated minimum does
not, `unknown` when the range straddles the cap.

```
flights:             known total = flight per person
flights_and_lodging: known total = flight + (one accommodation unit ÷ travellers)
full:                estimated total = flight + lodging + (daily spending × nights)
```

`within` for `flights`/`flights_and_lodging` means within known costs only; the full-trip scope
is the one that compares the whole holiday estimate. Research is persisted per destination in the
`destination_reports` table (destination + travel year + month + prompt version) and reused for
`COST_RESEARCH_TTL_DAYS`; the response marks research reuse and failures as warnings. Estimates
are ranges with sources and confidence, never quotes, and taxes/bags may be missing. Every
candidate the per-run budget covers is researched before scoring, which is what lets the budget
weight and the researched interests shape the initial 10–30 candidate ranking; candidates beyond
that budget are labelled Provisional and scored without those components.

## Architecture

```
frontend/            Next.js 16 (App Router), TypeScript, Tailwind CSS 4, MapLibre GL
  app/               pages: discovery, login, account, history, admin users
  components/        auth provider/shell/header, search panel, cards, table, map
  lib/               typed API client, server-side snapshot fetch, scoring, formatting, types
  scripts/           postinstall copy of the MapLibre worker
backend/app/
  api/               FastAPI routes: search, auth, admin users, history
  db.py              SQLAlchemy engine, session dependency, cache table, SQLite cache backend
  models/            SQLAlchemy ORM (users, sessions, history, destination costs) + Pydantic contracts
  providers/         fixture, SerpApi, Open-Meteo, Tavily, DeepSeek, Frankfurter, HTTP/TTL helpers
  services/          discovery, filters, scoring, shortlist costs, cost research, climate, auth, history
backend/tests/       pytest API, provider, auth, history, cost, climate, cache, scoring tests
fixtures/            synthetic destinations, cost ranges and country tables
docs/                plan, progress, verified provider contracts
```

The browser calls the Next.js server, which rewrites `/api/*` to FastAPI. SQLite is created
automatically at `data/wherenext.db` (relative paths resolve from the project root); set
`DATABASE_URL` to a Postgres URL to use Postgres instead (psycopg 3 is installed).

Schema history lives in `backend/migrations` (Alembic). The app still creates missing tables on
startup, and the migrations are written to be safe on such a database:

```bash
cd backend
alembic upgrade head                                  # record/apply revisions
alembic revision --autogenerate -m "describe change"  # after changing a model
```

`alembic upgrade head` on an existing local database only records the current revision and
creates tables that are missing; it never drops data.

## Tests

```bash
# backend
cd backend
ruff check --no-cache .
pytest -q

# frontend
cd frontend
npm run typecheck
npm run lint
npm run build
```

Current results: **133 backend tests collected, 132 pass** (one pre-existing sandbox-blocked
`tmp_path` case errors), `ruff`, `typecheck` and `lint` pass. `next build` compiles but its
worker spawn is blocked by the current sandbox (`spawn EPERM`), so the production build and
headless-browser smoke from earlier milestones were not re-run for this change. Auth, history,
full-trip cost research and monthly climate were smoke-tested against a live uvicorn process
and live Tavily/DeepSeek/Open-Meteo calls. Details in [docs/PROGRESS.md](docs/PROGRESS.md).

## Provider and cost limits

- **SerpApi**: free 250 searches/month. Usage is reported by `serpapi.com/account.json` and
  persisted in `usage_counters`; the app stops at `SERPAPI_MONTHLY_CAP` (or the provider plan,
  whichever is lower). Identical requests are served from SQLite for 1h (Flights) or 6h
  (Hotels).
- **Open-Meteo**: free non-commercial tier, 10,000 weighted calls/day; historical summaries
  cached 180 days; the 12-month climatology adds one archive request per shortlisted
  destination, cached 180 days.
- **Tavily**: free 1,000 credits/month. Destination research uses two basic searches (1 credit
  each) per uncached destination for every candidate that passes the hard filters: about 60
  searches for 30 candidates, i.e. ~16 cold searches per month. `TAVILY_SEARCHES_PER_RUN` (80)
  is only a loop breaker; the monthly counter enforces `TAVILY_MONTHLY_CAP`, and a stored
  report costs no credits for 90 days.
- **DeepSeek**: paid per token (`deepseek-flash`). One extraction per researched destination
  (output ceiling 2,000 tokens, thinking disabled), capped by `LLM_CALLS_PER_RUN` (40) and by
  the remaining research budget. Tariffs are not converted into a displayed cost estimate yet.
- **Frankfurter (ECB)**: free, no key; one rate request per non-EUR currency per day, cached
  24h.
- **Geoapify**: 3,000 credits/day; optional, verified with one geocode call, not used yet.
- No background paid searches, no automatic bookings, no automatic plan upgrades.

Measured contracts and limits: [docs/PROVIDERS.md](docs/PROVIDERS.md).
Flight-provider alternatives to SerpApi, compared: [docs/FLIGHT_PROVIDER_OPTIONS.md](docs/FLIGHT_PROVIDER_OPTIONS.md).

## Known limitations

- **Accounts are local and single-role**: no email verification, invitations or
  "forgot password" (an admin resets passwords); the login throttle is in-process and resets on
  restart; no CSRF token (mutations are same-origin JSON with `SameSite=Lax` cookies). Set
  `SESSION_COOKIE_SECURE=true` when served over HTTPS.
- **Search history is a snapshot**: reopening does not refresh fares, weather or availability.
  Each entry stores the full response JSON (capped at `HISTORY_MAX_PER_USER` per user); deleting
  an account deletes its history.
- **Fares are date-specific** Google Flights results for one stay length inside the window,
  not quotes; availability, taxes and bags remain unverified, and other dates may price
  differently.
- **Destination coverage**: Europe is whatever Explore returns for the window (when it returns
  nothing, the curated list takes over); outside Europe the curated 46-airport list decides,
  because Explore answers from a Milan origin mostly with European cities.
- **Flight alternatives** come from the same Flights response and are not separately checked;
  the budget still uses the cheapest overall itinerary.
- **Full-trip estimates are researched ranges, not quotes**: daily spending and
  research lodging come from web snippets and an LLM extraction, can be wide or stale, and
  carry `low`/`medium`/`high` confidence plus sources. Exactly one lodging unit is assumed;
  taxes, fees, bags and incidentals may be missing. A failed or partial report leaves totals
  `partial`/`unknown` instead of guessing, and the candidate is marked Provisional with the
  budget/interests components missing (renormalized, not faked). Tavily usage is charged to the
  monthly counter before the call; DeepSeek has a per-run call cap plus the account balance in
  the usage strip. Research queries contain the destination, country and month, never personal
  data.
- **Usage is partly account-wide**: the official DeepSeek API exposes only
  `GET /user/balance`, not total spend; the dashboard total includes other tools (such as the
  coding harness). The strip shows that balance; DeepSeek token counts remain per-search
  diagnostics in the results, not a monthly counter. Open-Meteo quotas are weighted, while the
  strip counts HTTP requests and marks that figure approximate.
- **Provider counters**: SerpApi and Tavily report account usage themselves and the app caches
  those values for a minute; the `usage_counters` table persists them and the Open-Meteo request
  count, so a redeploy no longer resets the strip. If a provider usage call fails, the stored
  counter is shown and can be stale until the provider answers again; the provider quotas remain
  the hard stop.
- **Shortlist is 3**, not 5, to stay inside the per-run provider budget; there is no separate
  destination page yet (the 12-month climate strip lives on the cards).
- **Hotel filters** are limited to what Google Hotels exposes: rating thresholds 3.5/4.0/4.5,
  free cancellation and hotels-only vs rentals. Room capacity and taxes are not verified.
- **Climate**: monthly values are historical averages, not forecasts; the preference tokens are
  a small fixed vocabulary (mild/warm/hot/cool/dry) and unknown tokens are ignored.
- **Interest coverage is partial**: the score uses the researched per-interest fit when the
  snippets support it and falls back to the 17 curated airport profiles otherwise; a requested
  interest with no evidence counts as no match within a scored component.
- **Occupancy**: one lodging unit for the party; multiple rooms/children are not modelled.
- **Fallback breadth**: at most 10 of Explore's destinations are re-priced per run, chosen by
  interest overlap and rotated across continents; `MAX_DISCOVERY_REQUESTS` widens it at one
  extra SerpApi search per destination.
- **Map basemap** is MapLibre demo tiles (Natural Earth) for development; a production
  basemap is a P4 decision.
- **Schema**: SQLite tables are created with `create_all`; Alembic migrations are pending.
- UI is English, EUR, single locale for now.

## Disclaimer

WhereNext AI is an independent portfolio project. It is not affiliated with WeRoad or any
travel provider, does not sell travel, and does not guarantee prices, availability, safety or
entry requirements. Estimates are ranges, not verified totals.
