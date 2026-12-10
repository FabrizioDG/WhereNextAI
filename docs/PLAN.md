# WhereNext AI — Implementation Plan

## Goal

A personal travel discovery and intelligence app: given origin airports, flexible dates,
duration, budget and preferences, surface 10–30 candidate destinations, enrich them with
flight/climate/cost data, let the user shortlist and compare, and run cited deep research on
demand. It is not a booking platform and it does not sell tours.

Success = a fresh clone runs in fixture mode with no keys, and live mode works with the
user's own keys, while the UI always separates measured data, estimates and unknowns.

**Status (2026-12-07): P0–P2, P2b (full-trip researched costs + climate preferences/series),
P2c (accounts, admin, search history), P2d (reduced: Alembic + dirty-evidence cases) and P2e
(destination research, budget/interests ranking, sourced popup) are implemented and verified.
The next milestone is P3 (LangGraph deep research, SSE progress, bounded contextual chat); the
broader evaluation suite from P4 (20–50 reproducible cases) is still open, and the dirty-evidence
cases are covered as pytest tests rather than a separate harness.**

## Milestones

| Phase | Scope | Exit criteria |
|---|---|---|
| **P0** ✅ | Provider contract spike, repo scaffold, fixture dataset, Pydantic schemas, README, one UI→API round trip | Fixture search returns schema-valid candidates in the browser; backend tests, lint, typecheck and build pass |
| **P1** ✅ | SerpApi discover + Google Flights pricing, Open-Meteo climate, deterministic ranking, result cards, MapLibre map, local weight sliders (hybrid discovery since 2026-12-07) | Live search works with the user's keys; filters and scoring are deterministic and tested; all missing data labelled |
| **P2** ✅ | Flights/hotel confirmation for the shortlist, known-cost comparison, SQLite cache; the destination detail page is delivered as the card popup in P2e | Per-person round-trip costs are consistent and clearly marked complete/partial/unknown |
| **P2b** ✅ | Full-trip cost research (Tavily + DeepSeek + ECB rates), stored and reused; 12-month climate series and preference-aware scoring | Estimates are ranges with sources and confidence; fixture mode works without keys; budget full scope with honest verdicts |
| **P2c** ✅ | Local accounts, cookie sessions, admin user management, per-user search history with stored snapshots | Login required; admin CRUD; history reopen without provider calls and without leaking other users' entries |
| **P2d** ✅ | Reduced 2026-12-07: Alembic baseline (0001/0002) and the dirty-evidence cases (events outside the travel window, unsourced prices, invalid citation indexes, prompt injection, stale reports) covered by tests. Multi-room occupancy and the country-level cost prior dropped. | Migrations applied on fresh and existing DBs; dirty-evidence cases pass |
| **P2e** ✅ | Per-destination Tavily research persisted in SQLite, LLM mapping of free-text interests onto that evidence, budget in the initial ranking, destination popup enriched with sourced activities/events/food | Every hard-filtered candidate carries sourced budget/interests or an explicit unknown; repeat searches make no provider calls |
| **P3** | LangGraph + Tavily deep research with SSE progress, citations and events; bounded contextual chat | Research report cites stored evidence; invalid citations are rejected; chat cannot spend freely |
| **P4** | Evaluation suite (20–50 fixture cases), traces, failure handling, reproducible demo, deployment docs | Measured results published; known gaps documented; portfolio MVP complete |
| **P5** (optional) | Watchlist, scheduled price snapshots, Telegram alerts, PostgreSQL | Only after P0–P4 are stable |

## P1 scope (implemented)

1. **Live discovery** is hybrid, cheapest step first: Google Travel Explore names the
   destinations for the requested month/duration bucket (1–4 searches), and when fewer than
   three of its sample itineraries fall inside the requested dates, Google Flights prices the
   requested dates on those same destinations (one lookup each, inside the 14-call run cap).
   The curated 46-airport list is only used when Explore names nothing. P1 originally shipped
   Flights-only on that list; Explore returned the breadth but chose its own sample dates.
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
7. **Cost guards**: SerpApi monthly cap reconciled with the provider account, per-run call limit, TTL caches, provider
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
5. **Persistent SQLite cache** for climate summaries (180 days), discovery fares (1h), Flights
   (1h) and Hotels (6h); repeated searches and restarts reuse stored provider responses.
6. **Budget guard allocation**: shortlist size is reduced when the remaining per-run call
   budget cannot cover one/two calls per destination (a hotel search is reserved only when
   `include_hotels` is true and the server allows it).
7. **Destination targeting**: optional continent/country; the curated global list is filtered
   by scope before the lookups, so a narrow scope costs fewer searches.
8. **Flight alternatives**: cheapest overall plus cheapest direct/fewest-stops itinerary.
9. **Tests**: 56 backend tests including SQLite cache reuse across provider instances,
   Flights/Hotels parsing, hotel toggles, budget scopes, hotel filters, destination targeting,
   cost arithmetic and shortlist integration.

### P2 remaining (after the 2026-12-07 cut)

1. Destination detail content: delivered as the enriched card popup in P2e, not as a separate
   page.
2. Occupancy edge cases (multiple rooms, children) and taxes-included hotel rates: dropped; the
   estimate keeps the documented one-unit assumption.
3. Expand the global curated list or find a provider that supports region discovery without
   relying on a finite airport list.
4. Alembic baseline: moved into P2d and required before the P2e table exists.

## Architecture decisions

- **Next.js proxy**: the browser calls `/api/*`; `next.config.ts` rewrites it to
  `BACKEND_URL` (default `http://127.0.0.1:8000`). No CORS setup needed in the browser and
  no public backend URL is baked into client code. CORS is still enabled for direct calls.
- **Fixture mode is a first-class mode**, not a fallback: `DATA_MODE=fixture` by default;
  responses carry `mode` and a fixture warning. Live mode is implemented for discovery and
  climate; missing keys or exhausted quota fail with a clear `503`.
- **Provider adapters behind a small Protocol** (`DiscoveryProvider`): fixture and SerpApi
  implementations; a separate climate provider. Each adapter has its own TTL cache.
- **Discovery is hybrid**: Google Explore names the destinations for the month and duration
  bucket (its samples keep Google's own dates), and Google Flights prices the requested dates
  on those destinations only when too few samples fit the window. The fallback pool is Explore's
  European finds plus the curated 46 airports for the rest of the world, because Explore answers
  from a Milan origin mostly with European cities.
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

- **Discovery** prices the requested dates on a curated destination list: one Google Flights
  lookup per airport, 11 per run. Coverage is narrower than Google's own destination search;
  the curated list is the product's discovery universe.
- **Price basis is now measured, not assumed**: `flight_price` scales with the party size
  (double for two adults on 35 identical itineraries), so the adapter divides by party size.
  Taxes, fees, bags and availability remain unverified.
- **Climate** uses Open-Meteo historical archive, three sample years for the departure month;
  the UI labels it historical, not forecast.
- **Deep research, evidence extraction and contextual chat** remain P3; the Tavily/DeepSeek
  clients, per-run caps and persisted cost research are already in place to reuse.

## Cost and reliability guardrails

- `DATA_MODE=fixture|live`; no silent substitution.
- Per-run engineering limits: 14 travel-provider calls and 5 LLM calls (configurable). Tavily
  moves in P2e from the 12-call per-run cap to a monthly cap plus a per-run loop breaker; the
  "3 deep-research destinations" cap becomes "every candidate that passes the hard filters".
  AGENTS.md must be updated in the same change.
- Cache/deduplicate identical provider requests, use timeouts and bounded retries.
- LLM only for ambiguity, semantic fit, query planning, synthesis and chat tool selection;
  arithmetic, dates, filters, scoring and quotas stay deterministic.
- No background paid searches.

## Main risks

1. **Sample-date coverage** caps the cheap path: Explore returns destinations only when it can
   produce an itinerary for that month and duration bucket, and the fallback re-prices at most
   ten of the destinations it named. Raising `MAX_DISCOVERY_REQUESTS` widens it at one SerpApi
   search per destination.
2. **Fare uncertainty**: party-total basis is measured, but taxes, fees, bags and live
   availability are not. Shortlisted fares are re-checked but still not booking guarantees.
3. **Cost completeness**: full-trip totals combine a confirmed flight, one researched lodging
   unit and researched daily spending; ranges can be wide, taxes/bags/fees may be missing, and
   only the 3 shortlisted destinations are researched, so candidate ranking still excludes
   budget.
4. **Provider quotas** (SerpApi 250/month, Tavily 1,000 credits/month, Open-Meteo
   non-commercial) constrain demos; SQLite caching and fixture mode mitigate.
5. **Model drift**: DeepSeek retired `deepseek-chat`/`deepseek-reasoner`; the app reads
   `DEEPSEEK_MODEL` and defaults to the current `deepseek-flash`.
6. **Research quality**: web evidence can be stale, contradictory or malicious; citation
   validation and untrusted-content handling are mandatory in P3.
7. **Research coverage (P2e)**: a failed Tavily/LLM extraction leaves budget and interests
   unknown for that candidate while others are complete. The `provisional` flag keeps the
   comparison honest, but uniformity is only as good as the provider.
8. **Interest mapping is judgement (P2e)**: an LLM scoring free-text interests against
   snippets can over- or under-read thin evidence, and the score inherits snippet quality
   (blogs, listicles). Stored for 90 days, so a bad mapping outlives the search that caused it.
9. **Latency and quota up front (P2e)**: researching every candidate turns a 5–10 s search
   into 20–40 s cold, and the Tavily budget is spent on the run regardless of whether the user
   reads the results.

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

## P2b scope (implemented 2026-12-07)

1. **Full-trip cost research**: for each shortlisted destination, a deterministic cascade of
   Tavily basic searches (up to `COST_RESEARCH_MAX_SEARCHES`, default 2, retrying with a query
   targeted at whichever range is still missing) and one DeepSeek JSON extraction per attempt
   (thinking disabled, generous token ceiling) produce per-person daily spending and one
   lodging unit per night, with sources and confidence. Ranges are converted to EUR with ECB
   reference rates (Frankfurter, cached 24h). Results are stored in the `destination_costs`
   table keyed by destination + month + prompt version and reused for `COST_RESEARCH_TTL_DAYS`
   (90; partial results for 30 days), so Tavily is not paid for twice. Failures leave costs
   `partial`/`unknown`; numbers are never invented.
2. **`budget_scope: "full"`**: deterministic totals `flight + lodging + daily × nights`, range
   verdicts (`within` only when the maximum fits, `over` only when the minimum does not,
   `unknown` when the range straddles), card/table breakdown, sources and confidence. SerpApi
   hotel quotes remain optional; when they are off, lodging is a research estimate.
3. **Climate**: 12-month historical climatology for shortlisted destinations (one Open-Meteo
   archive request, cached 180 days), a comfort strip with the best months and travel month on
   the card, and deterministic preference tokens (mild/warm/hot/cool/dry) blended into the
   climate score.
4. **Fixture mode**: synthetic monthly climatology and cost ranges keep the full flow
   demoable without keys; fixture warnings state that values are synthetic.
5. **Caps**: max 3 researched destinations per search, Tavily and LLM calls counted in
   `SearchMeta` (`tavily_calls`, `llm_calls`, `llm_tokens`), provider failures degrade one card
   instead of failing the search.

**Acceptance.** Live full-trip search returns complete ranges with sources for researched
destinations and honest `unknown` otherwise; reopening history keeps the same estimates; a
second search reuses stored research with zero Tavily calls; fixture mode shows synthetic
complete ranges; `ruff`, `pytest`, `typecheck` and `lint` pass.

## P2d reduced scope (decided 2026-12-07)

Deliberately cut: multi-room occupancy/tax handling, the country-level cost prior that was
meant to let budget influence ranking, and the separate destination detail page (it becomes the
card popup in P2e).

Kept, because P2e depends on them:

1. **Alembic baseline** for `cache_entries`, `users`, `auth_sessions`, `search_history`,
   `destination_costs` and the new `destination_reports`. Adding a table on `create_all` is no
   longer acceptable.
2. **Evaluation fixtures for dirty research evidence** (events outside the travel window,
   unsourced prices, invalid citation indexes, prompt injection, stale reports), because P2e
   moves a large part of the ranking onto web evidence.

## P2e scope (proposed 2026-12-07, in progress)

**Status 2026-12-07: A1–A5 done; P2e complete.** A1: Alembic baseline (revisions 0001 and 0002,
idempotent so `upgrade head` is safe on databases created by `create_all`), the
`destination_reports` model and `DestinationReportStore`. A2: `services/destination_research.py`
replaces the old cost researcher — two Tavily searches plus one strict DeepSeek extraction per
destination, EUR conversion, citation validation, a persisted report per destination + travel
year + month, the per-run and monthly Tavily budgets, and the research phase running before
scoring for every candidate the budget covers. A3: the `budget` component (researched total for
the selected scope vs the cap, deterministic penalty when over) and the `interests` component
(researched fit per requested interest, curated tags as fallback) now drive the initial ranking;
candidates with missing or partial research are `provisional` and lose ties; the budget weight
slider is enabled. A4: the card popup (`destination-details.tsx`) shows per-interest evidence,
dated activity/event/food highlights with source links, report freshness and partial-report
warnings, for every researched card, not only the shortlist. A5: dirty-evidence coverage —
implausible prices, non-web source links, prompt injection, unparseable dates, window boundaries,
paraphrased interests and a failed research pass — all as pytest cases.

**Why.** The 35% budget weight never applied to the initial ranking (costs existed only for the
3 shortlisted destinations), and interests were matched against four curated tags per airport
rather than against what the destination actually offers. The owner has 1,000 free Tavily
searches per month and asked for the research to be stored so it is never paid twice.

1. **Coverage is uniform.** Research runs on every candidate that passes the hard filters
   (10–30), not a top-N: a component present for some candidates and missing for others makes
   renormalized scores non-comparable, and budget can only drive the choice if every candidate
   has a total. A destination whose research fails is marked `provisional` and cannot outrank a
   complete candidate at equal score.
2. **One research pass, one extraction.** A deterministic query plan per destination (activity
   and event evidence; food and local daily-cost evidence) feeds a single DeepSeek strict
   extraction that returns, with 1-based source indexes validated against the snippets: the
   existing daily and lodging ranges, a fit score 0–100 per requested interest, and up to five
   sourced highlights (activity/event/food) with dates. Interests are free text ("arte
   contemporanea e cibo di strada"), so the mapping is LLM judgement rather than token
   equality; the deterministic parts stay the aggregation (mean of the per-interest scores) and
   the rule that unsourced evidence yields an unknown, never a zero.
3. **Persistence.** New `destination_reports` table, same shape as `destination_costs`:
   `(stable_id, travel month, prompt version)` with snippets, highlights, per-interest fit,
   sources and `fetched_at`; TTL 90 days, complete rows reused, so repeating a search makes no
   Tavily or LLM call. Events carry their own date and are dropped when they fall outside the
   travel window.
4. **Budgets, not a free-for-all.** `TAVILY_MONTHLY_CAP=1000` on the persisted
   `usage_counters` row (SerpApi and Tavily are reconciled with the providers' own account
   endpoints), plus `TAVILY_SEARCHES_PER_RUN` (default 80) and
   `LLM_CALLS_PER_RUN` (default 40) as loop breakers. This replaces `MAX_TAVILY_CALLS=12`,
   `MAX_COST_RESEARCH_DESTINATIONS=3` and `COST_RESEARCH_MAX_SEARCHES=2`. Arithmetic to expect:
   30 candidates × 2 searches = 60 searches per cold search, i.e. about 16 cold searches per
   month; repeats cost nothing. DeepSeek: ~30 extractions per cold search at roughly 4–6k input
   tokens each, counted in `llm_tokens`. Tavily search/extract credit costs are re-verified
   against the public plan before the defaults are fixed.
5. **Scoring (A3).** `budget` is deterministic from the researched total for the selected scope:
   100 when the whole range fits, `100 × budget / total_min` when it is over, linear between the
   two ends when the range straddles the cap; null when a mandatory cost is unknown. `interests`
   uses the researched fit (each requested interest counts, so evidence for one of three is a
   partial match) and falls back to the curated profile, labelled by `interests_source`.
   Candidates with missing or partial research are `provisional` and lose ties. The `budget` and
   `interests` sliders are enabled; `context` stays off.
6. **Popup (A4).** The card popup gains sourced highlights (activities, events overlapping the
   travel dates, food), each linked and dated, next to the cost breakdown: a per-interest fit
   with its rationale, the dated highlights with source links, the report freshness and a
   partial-report warning, on every researched card, not only the shortlist. Bounded inline
   (≤5 highlights plus sources) so history snapshots stay small; the full snippet list stays in
   `destination_reports`.
7. **Orchestration** changes from discovery → climate → score → shortlist(research) to
   discovery → climate → research (all candidates) → score → shortlist confirmation. Cold
   latency grows to roughly 20–40 s at concurrency 4–6; the two-phase SSE variant is deferred.
8. **Fixture mode** gains a synthetic report so the popup and the budget component are demoable
   without keys, clearly labelled as synthetic.

**Out of scope here:** LangGraph synthesis, the cited prose report and contextual chat stay in
P3; P2e stores evidence and structured extraction, it does not write reports.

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
