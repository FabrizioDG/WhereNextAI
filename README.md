# WhereNext AI

Personal travel discovery and intelligence. Given your departure airports, flexible dates,
trip length, budget and interests, WhereNext suggests where to go next — and is explicit
about what is measured, estimated or still unknown.

**Status: P2 core complete, plus local accounts and search history.** Live discovery, historical
climate, deterministic ranking, shortlist fare/hotel confirmation, selectable budget scope,
known-cost comparison, MapLibre map, a persistent SQLite cache and a far-window Google Flights
fallback work end-to-end. Sign-in is required: every account has its own search history and an
administrator manages accounts. Destination detail pages, climate charts, daily living/meal costs
and deep research/chat remain (see [docs/PLAN.md](docs/PLAN.md)).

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
  - SerpApi Google Travel Explore discovery, bounded by month and duration bucket.
  - Party-total fares converted to per-person indicative fares.
  - Open-Meteo historical climate for the departure month across three sample years.
  - Deterministic weighted ranking; missing data excluded and weights renormalized.
  - Top 3 shortlist with Google Flights fare re-check; Google Hotels lodging estimates only
    when the search asks for them (UI checkbox, `include_hotels: true`, off by default — one
    SerpApi search per shortlisted destination).
  - **Destination targeting**: optional continent and country; empty means worldwide.
    Non-European targets use date-specific Google Flights lookups on a global curated list,
    because Explore is cheapest-first and Europe-heavy.
  - **Flight alternatives**: the card shows the cheapest direct option (or fewest-stops
    alternative) next to the cheapest overall itinerary used for the budget.
  - **Independent controls**: "Hotel estimates" decides whether lodging is searched at all;
    "Budget covers" decides whether the budget compares the flight alone or flight + one
    lodging unit. Hotel filters (minimum rating 3.5/4.0/4.5, free cancellation, hotels only by
    default) appear only when lodging estimates are on.
  - Far-window fallback: if the dates are beyond Explore's six-month window, bounded Google
    Flights lookups on a curated 17-airport list produce date-specific candidates (labelled
    "Flights fallback", narrower coverage).
  - Per-person known costs with scope-aware verdicts (`within`/`over`/`unknown`), freshness
    and completeness labels.
  - MapLibre map and a comparison table.
- **Local weight sliders**: changing weights re-ranks candidates in the browser without any
  API call.
- **Accounts and sessions**: email/password sign-in with scrypt password hashes, HttpOnly
  session cookies, an admin bootstrap on first start, and an admin page to create accounts,
  promote/demote admins, disable access, reset passwords and delete users. Members edit their
  own display name and password.
- **Search history**: every search is saved per user with its full result snapshot. The
  History page lists, paginates and deletes entries; "Reopen" restores the original form and
  results without new provider calls or refreshed prices.
- **Persistent SQLite cache**: climate 180 days, Explore/Flights 1h, Hotels 6h. Repeated
  searches and backend restarts reuse provider responses instead of paying again.
- **Transparency**: score coverage, filter counts, provider calls, SerpApi monthly usage,
  timestamps, limitations and "what this does not tell you".

Not implemented yet: destination detail pages with monthly climate charts, daily
living/meal costs (future Tavily research), a complete trip budget, deep research and chat.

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
GEOAPIFY_API_KEY=
DATABASE_URL=sqlite:///./data/wherenext.db
```

A cold live search makes **5 SerpApi calls** by default: 2 Explore (one month × two duration
buckets) + 3 Flights. Turning on "Hotel estimates" adds up to 3 Hotels searches (8 total), so
lodging is only paid for when it is wanted. Expect ~36 Open-Meteo requests for 12 destinations
× 3 years. It takes a few seconds on a cold cache and near-zero provider calls on a repeat.
The SerpApi monthly counter is stored in `data/usage/serpapi.json`; the cache, accounts and
search history live in `data/wherenext.db`.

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
| `SERPAPI_KEY` | Explore, Flights, Hotels | empty |
| `SERPAPI_MONTHLY_CAP` | Self-imposed monthly search cap | `250` |
| `HOTEL_ESTIMATES_ENABLED` | Operator kill-switch for Google Hotels estimates | `true` |
| `TAVILY_API_KEY` | Deep research search/extract (P3) | empty |
| `DEEPSEEK_API_KEY` | LLM extraction, synthesis, chat (P3) | empty |
| `DEEPSEEK_BASE_URL` | OpenAI-compatible base URL | `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | Current model ID | `deepseek-flash` |
| `GEOAPIFY_API_KEY` | Optional geocoding (P2b/P3) | empty |
| `DATABASE_URL` | SQLite cache/database | `sqlite:///./data/wherenext.db` |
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
climate, cost, score, component scores, coverage, shortlist flag, budget verdict, warnings)
and `meta` (shortlist IDs, budget scope, hotel capability, provider calls by provider, SerpApi
monthly usage, filter counts, warnings).

Validation: dates ordered, min nights fit in the window, departure not in the past, max
flight time positive, at least one positive weight.

## Ranking and costs

Default weights: budget 35%, climate 25%, interests 20%, logistics 10%, context 10%.

| Component | Source |
|---|---|
| Climate | historical high/low and wet-day fraction vs a comfort heuristic (ideal daily high 24 °C) |
| Interests | overlap between requested interests and curated airport profiles |
| Logistics | flight duration relative to the max, plus stops |
| Budget | **unknown until total costs exist (P2b)** |
| Context | **unknown until research evidence exists (P3)** |

Missing components are excluded and remaining weights renormalized; coverage is shown per
card. The shortlist uses the top 3 by score before cost confirmation.

### Destination scope

`continent` and `country` are optional; both empty searches anywhere. Country names are
canonicalised against an ISO country/continent table. For non-European choices the app uses
bounded Google Flights lookups on a curated global list (46 airports), because Explore is
cheapest-first and returns mostly nearby European destinations from a Milan origin. Europe
keeps the Explore flow. A country without a curated airport returns an explicit no-results
reason rather than a generic empty page.

The card may also show an **alternative flight**: the cheapest direct itinerary if the
provider returned one, otherwise the cheapest option with the fewest stops. The budget still
uses the cheapest overall itinerary; the alternative is extra information, not a separate
quote.

### Budget scope

`budget_scope` decides what the per-person cap is compared with:

| Scope | Budget check | Lodging fetched? |
|---|---|---|
| `flights_and_lodging` (default) | confirmed round-trip flight + one lodging unit ÷ travellers | yes, with optional rating/free-cancellation filters |
| `flights` | confirmed round-trip flight only | no (shortlist costs flight only) |

Flights above the budget are filtered at discovery in both scopes. In
`flights_and_lodging`, a shortlisted candidate whose known total exceeds the budget is
removed from the shortlist with a warning. Verdicts are `within`, `over` or `unknown`:

```
flights:             known total = flight per person
flights_and_lodging: known total = flight + (one accommodation unit ÷ travellers)
```

Daily spending is **not** included. `within` means within the selected scope, not within the
full trip cost; the UI labels it accordingly. A future third scope will add daily
living/meal costs researched with Tavily and only then claim a complete trip budget.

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
  models/            SQLAlchemy ORM (users, sessions, history) + Pydantic data contracts
  providers/         fixture + SerpApi Explore/Flights/Hotels + Open-Meteo, HTTP/TTL helpers
  services/          discovery, filters, scoring, shortlist costs, usage, auth, history
backend/tests/       pytest API, provider, auth, history, cache, cost, scoring and filtering tests
fixtures/            synthetic destination dataset
docs/                plan, progress, verified provider contracts
```

The browser calls the Next.js server, which rewrites `/api/*` to FastAPI. SQLite is created
automatically at `data/wherenext.db` (relative paths resolve from the project root).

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

Current results: **76 backend tests collected, 75 passing** (one pre-existing sandbox-blocked
`tmp_path` case), `ruff`, `typecheck` and `lint` pass. `next build` compiles but its worker spawn
is blocked by the current sandbox (`spawn EPERM`), so the production build and headless-browser
smoke from earlier milestones were not re-run for this change. The auth, history, search and
admin flows were smoke-tested against a live uvicorn process in fixture mode. Details in
[docs/PROGRESS.md](docs/PROGRESS.md).

## Provider and cost limits

- **SerpApi**: free 250 searches/month. Every HTTP call is counted in
  `data/usage/serpapi.json` and the app stops at `SERPAPI_MONTHLY_CAP`. Identical requests
  are served from SQLite for 1h (Explore/Flights) or 6h (Hotels).
- **Open-Meteo**: free non-commercial tier, 10,000 weighted calls/day; historical summaries
  cached 180 days.
- **Tavily**: 1,000 credits/month; not used yet (key verified with one call).
- **DeepSeek**: paid per token; not used yet (key verified with 42 tokens).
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
- **Fares are indicative** sample itineraries, not confirmed quotes; shortlisted fares are
  re-checked on the sample dates but availability, taxes and bags remain unverified.
- **Destination coverage**: Europe uses Explore; other continents/countries use a curated
  46-airport global list with date-specific Flights lookups, so coverage is narrower and a
  country without a curated airport returns no results.
- **Flight alternatives** come from the same Flights response and are not separately checked;
  the budget still uses the cheapest overall itinerary.
- **Budget scope is partial by design**: `flights` checks the confirmed flight only;
  `flights_and_lodging` checks flight + one lodging unit, and only when hotel estimates are
  requested (otherwise totals stay unknown). Daily living/meal spending is missing, so no
  total is a complete trip budget and "within" refers only to the selected scope.
- **Shortlist is 3**, not 5, to stay inside the 10-call per-run budget; there is no separate
  destination page or climate chart yet.
- **Hotel filters** are limited to what Google Hotels exposes: rating thresholds 3.5/4.0/4.5,
  free cancellation and hotels-only vs rentals. Room capacity and taxes are not verified.
- **Climate is a historical monthly average** for the departure month using a comfort
  heuristic; climate preferences are not interpreted.
- **Interest coverage is partial**: only 17 curated airport profiles; other destinations show
  "No interest profile" and lower coverage.
- **Occupancy**: one lodging unit for the party; multiple rooms/children are not modelled.
- **Explore horizon**: live discovery covers the current month plus five; later windows use
  the bounded Google Flights fallback (11 curated lookups, one sample stay length) and are
  labelled "Flights fallback" with narrower coverage.
- **Map basemap** is MapLibre demo tiles (Natural Earth) for development; a production
  basemap is a P4 decision.
- **Schema**: SQLite tables are created with `create_all`; Alembic migrations are pending.
- UI is English, EUR, single locale for now.

## Disclaimer

WhereNext AI is an independent portfolio project. It is not affiliated with WeRoad or any
travel provider, does not sell travel, and does not guarantee prices, availability, safety or
entry requirements. Estimates are ranges, not verified totals.
