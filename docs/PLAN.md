# WhereNext AI — Implementation Plan

## Goal

A personal travel discovery and intelligence app: given origin airports, flexible dates,
duration, budget and preferences, surface 10–30 candidate destinations, enrich them with
flight/climate/cost data, let the user shortlist and compare, and run cited deep research on
demand. It is not a booking platform and it does not sell tours.

Success = a fresh clone runs in fixture mode with no keys, and live mode works with the
user's own keys, while the UI always separates measured data, estimates and unknowns.

**Status (2026-12-07): P0, P1 and the P2 core are implemented and verified live, including
selectable budget scopes, hotel filters, destination targeting and flight alternatives.
P2c adds local accounts, admin sign-in management and per-user search history. P2 detail
pages/charts and the Tavily-based daily spending scope remain.**

## Milestones

| Phase | Scope | Exit criteria |
|---|---|---|
| **P0** ✅ | Provider contract spike, repo scaffold, fixture dataset, Pydantic schemas, README, one UI→API round trip | Fixture search returns schema-valid candidates in the browser; backend tests, lint, typecheck and build pass |
| **P1** ✅ | SerpApi Explore discovery + Open-Meteo climate, deterministic ranking, result cards, MapLibre map, local weight sliders | Live search works with the user's keys; filters and scoring are deterministic and tested; all missing data labelled |
| **P2** 🔶 | Flights/hotel confirmation for the shortlist, known-cost comparison, SQLite cache; destination detail page/charts still open | Per-person round-trip costs are consistent and clearly marked complete/partial/unknown |
| **P2c** ✅ | Local accounts, cookie sessions, admin user management, per-user search history with stored snapshots | Login required; admin CRUD; history reopen without provider calls and without leaking other users' entries |
| **P3** | LangGraph + Tavily deep research with SSE progress, citations and events; bounded contextual chat | Research report cites stored evidence; invalid citations are rejected; chat cannot spend freely |
| **P4** | Evaluation suite (20–50 fixture cases), traces, failure handling, reproducible demo, deployment docs | Measured results published; known gaps documented; portfolio MVP complete |
| **P5** (optional) | Watchlist, scheduled price snapshots, Telegram alerts, PostgreSQL | Only after P0–P4 are stable |

## P1 scope (implemented)

1. **Live discovery** through SerpApi Google Travel Explore, using month and travel-duration
   buckets because exact-date Explore queries are empty and month+dates is rejected.
2. **Per-person fares**: measured live behavior shows `flight_price` is the total for the
   requested party; the adapter divides by party size and labels the basis.
3. **Climate enrichment** through Open-Meteo historical archive: three sample years for the
   departure month, wet-day fraction at 1 mm, wind, sample count and period.
4. **Deterministic scoring**: climate comfort, interest overlap, logistics; budget and
   context stay unknown until P2/P3. Weights are renormalized over available components and
   coverage is exposed.
5. **Local weight sliders**: the browser recomputes scores from component scores; no API
   calls when weights change.
6. **Map and cards**: MapLibre with demo-tile attribution; cards show climate, flight, fare,
   coverage, component scores and source links.
7. **Cost guards**: SerpApi monthly file-backed cap, per-run call limit, TTL caches, provider
   call counts in the response.
8. **Tests**: 21 backend tests including live-provider parsing with mocked HTTP, scoring
   renormalization, duration/date filters, usage counter; browser smoke in fixture and live
   modes.

## P2 scope (implemented core)

1. **Shortlist** the top three candidates and re-check the round-trip fare with Google Flights
   on the sample dates. The first Flights response already carries the round-trip party total
   (measured: same price before and after the return-leg selection call), so one call per
   destination is enough.
2. **Google Hotels** estimate per shortlisted destination, for the requested occupancy and
   the sample dates, using `total_rate`; hotels only by default, with optional rating
   (3.5/4.0/4.5), free cancellation and vacation-rental inclusion. Lodging is fetched only
   when the search asks for it (`include_hotels`, UI checkbox, default off) and the operator
   allows it (`HOTEL_ESTIMATES_ENABLED`, a kill-switch defaulting to true).
3. **Two independent controls**: `include_hotels` decides whether lodging is searched at all;
   `budget_scope` decides what the cap is compared with (`flights` = confirmed flight only,
   `flights_and_lodging` = flight + one lodging unit). Flights above the budget are filtered
   at discovery; over-budget totals are removed from the shortlist.
4. **Comparison table** and shortlist cards with flight/lodging/known total, freshness and a
   scope-aware `within`/`over`/`unknown` budget verdict. Daily living spending stays outside
   both scopes, so no total is presented as a complete trip budget.
5. **Persistent SQLite cache** for climate summaries (180 days), Explore (1h), Flights (1h)
   and Hotels (6h); repeated searches and restarts reuse stored provider responses.
6. **Budget guard allocation**: shortlist size is reduced when the remaining per-run call
   budget cannot cover one/two calls per destination (a hotel search is reserved only when
   `include_hotels` is true and the server allows it).
7. **Destination targeting**: optional continent/country; non-European targets use bounded
   Google Flights lookups on a global curated list because Explore is Europe-heavy.
8. **Flight alternatives**: cheapest overall plus cheapest direct/fewest-stops itinerary.
9. **Tests**: 56 backend tests including SQLite cache reuse across provider instances,
   Flights/Hotels parsing, hotel toggles, budget scopes, hotel filters, destination targeting,
   cost arithmetic and shortlist integration.

### P2 remaining

1. Destination detail pages with climate charts (monthly series, not just the departure
   month) and full cost breakdown.
2. **Future budget scope (P3)**: research average daily living/meal costs per destination and
   travel month through Tavily, then compare flight + lodging + daily spending × nights.
   Only after cited evidence exists can the app claim a complete trip budget.
3. Occupancy edge cases (multiple rooms, children) and taxes-included hotel rates.
4. Expand the global curated list or find a provider that supports region discovery without
   relying on a finite airport list.
5. Alembic migrations instead of `create_all` when the schema evolves beyond the cache table.

## Architecture decisions

- **Next.js proxy**: the browser calls `/api/*`; `next.config.ts` rewrites it to
  `BACKEND_URL` (default `http://127.0.0.1:8000`). No CORS setup needed in the browser and
  no public backend URL is baked into client code. CORS is still enabled for direct calls.
- **Fixture mode is a first-class mode**, not a fallback: `DATA_MODE=fixture` by default;
  responses carry `mode` and a fixture warning. Live mode is implemented for discovery and
  climate; missing keys or exhausted quota fail with a clear `503`.
- **Provider adapters behind a small Protocol** (`DiscoveryProvider`): fixture and SerpApi
  implementations; a separate climate provider. Each adapter has its own TTL cache.
- **Explore is called by month and duration bucket**, not by exact dates: live probes showed
  exact-date Explore searches return empty and `month`+dates is rejected. Returned sample
  itineraries are filtered to the requested window and trip length.
- **Party-total fares are converted per person** using the quoted party size; the basis and
  limitations are attached to every offer.
- **Secrets** come from the project-root `.env` via pydantic-settings and are `SecretStr`.
  `.env` is gitignored; `.env.example` holds placeholders.
- **SQLite is the persistence layer**: a `cache_entries` table stores JSON provider responses
  with per-provider TTLs, so climate and fares survive restarts. Schema is created with
  SQLAlchemy `create_all` for now; Alembic is the next step before the schema grows.
- **No paid infrastructure.** Free tiers only; SerpApi monthly cap is configured (250).

## Provider strategy

Verified contracts and measured live behavior are in [PROVIDERS.md](PROVIDERS.md).

- **Discovery** uses Google Travel Explore month/duration buckets. It cannot express exact
  user dates, so live results are sample itineraries filtered to the requested window. This
  is honest but coverage is partial; exact-date confirmation is P2 with Google Flights.
- **Price basis is now measured, not assumed**: `flight_price` scales with the party size
  (double for two adults on 35 identical itineraries), so the adapter divides by party size.
  Taxes, fees, bags and availability remain unverified.
- **Climate** uses Open-Meteo historical archive, three sample years for the departure month;
  the UI labels it historical, not forecast.
- **Research, hotels and LLM** remain P2/P3; the Tavily, DeepSeek and Geoapify keys were
  smoke-tested with one minimal call each so integration can start safely.

## Cost and reliability guardrails

- `DATA_MODE=fixture|live`; no silent substitution.
- Per-run engineering limits: 10 travel-provider calls, 12 Tavily calls, 3 deep-research
  destinations, 5 LLM calls (all configurable).
- Cache/deduplicate identical provider requests, use timeouts and bounded retries.
- LLM only for ambiguity, semantic fit, query planning, synthesis and chat tool selection;
  arithmetic, dates, filters, scoring and quotas stay deterministic.
- No background paid searches.

## Main risks

1. **Explore coverage** does not match flexible-date/exact-duration requirements; sample
   itineraries are filtered, so some valid trips never appear. P2 confirms only the sample
   dates, not arbitrary dates.
2. **Fare uncertainty**: party-total basis is measured, but taxes, fees, bags and live
   availability are not. Shortlisted fares are re-checked but still not booking guarantees.
3. **Cost completeness**: daily spending is missing, so totals are known costs and budget
   cannot be confirmed; only a conservative "already over" verdict is available.
4. **Provider quotas** (SerpApi 250/month, Tavily 1,000 credits/month, Open-Meteo
   non-commercial) constrain demos; SQLite caching and fixture mode mitigate.
5. **Model drift**: DeepSeek retired `deepseek-chat`/`deepseek-reasoner`; the app reads
   `DEEPSEEK_MODEL` and defaults to the current `deepseek-flash`.
6. **Research quality**: web evidence can be stale, contradictory or malicious; citation
   validation and untrusted-content handling are mandatory in P3.

## P2c scope (implemented 2026-12-07)

1. **Local accounts** in SQLite: email, display name, active flag, admin flag, scrypt password
   hash (`hashlib.scrypt`, per-user salt), optional self-service profile/password edit.
2. **Sessions**: 256-bit random token, SHA-256 hash at rest, HttpOnly + SameSite=Lax cookie,
   7-day TTL, revoked on logout, admin reset and account disable. Every request re-reads the
   account, so disabling takes effect immediately.
3. **Admin**: first admin bootstrapped from `ADMIN_EMAIL`/`ADMIN_PASSWORD` only when no admin
   exists; list/create/edit/delete accounts; per-user search count; self-lockout and last-admin
   protections; generic login errors and an in-process failure throttle.
4. **Search history**: `POST /api/search` requires a session. The request and the full rendered
   response are stored per user (100-entry cap, oldest pruned). List, detail and delete are
   user-scoped; reopening renders the stored snapshot with a "not refreshed" banner and makes
   no provider calls.
5. **UI**: `/login`, `/account`, `/history`, `/admin/users`, plus a header, auth gate and
   snapshot banner on the main page.
6. **Deliberate deferrals**: no email/invitations, no password-reset email, no roles beyond
   admin/member, no CSRF token (same-origin JSON + SameSite=Lax), no per-user provider quotas
   yet. The monthly SerpApi cap remains global.

**Acceptance.** In fixture mode a fresh clone boots with the bootstrap admin; the admin creates
a member; each account sees only its own history; reopening a snapshot reproduces the stored
results; disabling an account blocks its open session; `ruff`, `pytest`, `typecheck` and `lint`
pass (the sandboxed `next build` remains blocked by `spawn EPERM`).

## Next slice (P2b proposal)

1. Destination detail pages with monthly climate series and Recharts charts.
2. Daily spending ranges with a documented source; then `complete` costs and a real budget
   filter/score.
3. Occupancy and multi-room handling; taxes-included hotel rates.
4. Alembic migration baseline for the SQLite schema.
5. Evaluation fixtures for price freshness, stale cache, missing hotel, over-budget and
   round-trip arithmetic.

## Deferred improvement — adaptive destination profiling (after P0–P4)

**Problem.** Non-European discovery currently relies on a fixed curated list of 46 airports.
That keeps provider calls bounded and predictable, but the coverage is arbitrary: countries
without a curated airport can never appear, and the list does not reflect what the user
actually wants to see.

**Idea.** Add an optional user profile and let the user pick preferred destinations/regions
(e.g. "Japan or South Korea", "nature and food", "avoid long layovers"). Use the LLM to
propose an adaptive set of countries/cities across the selected continents instead of reading
from a hard-coded list, then validate every proposal against the flight/hotel providers before
showing it. The profile could also learn from saved searches and shortlists over time.

**Why deferred.** It depends on the P3 LLM/research pipeline, needs explicit consent and a
privacy story for stored preferences, and risks inventing destinations or exploding provider
costs. It should be designed only after the P0–P4 core flow, evaluations and cost controls are
stable.

**Guardrails when this is picked up.**

- Preferences are explicit and editable; the user can always clear them.
- The LLM proposes candidates, but only provider-validated destinations with real fares are
  shown; no invented places or prices.
- Proposals are bounded (max N countries/cities per run) and cached; each candidate must pass
  the existing hard filters and budget scope.
- Store the minimum profile data needed, keep it local by default, and document retention.
- Evaluate adaptive selection against the curated list on coverage, cost and relevance; keep
  the fixed list as a fallback.
