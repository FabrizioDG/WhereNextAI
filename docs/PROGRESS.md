# Progress — WhereNext AI

_Last updated: 2026-12-06 (budget scopes and hotel filters)._

## Status at a glance

| Item | Value |
|---|---|
| Phase | P2 core complete, plus **P2a** diagnostics, the **far-window fallback** and **budget scopes** |
| End-to-end | search → discovery → hard filters → climate → scoring → shortlist costs → UI/map |
| Live mode | SerpApi Explore / Flights / Hotels + Open-Meteo (real calls, cached) |
| Fixture mode | 17-city synthetic dataset, no keys, no provider calls |
| Tests | **46 backend tests, all passing** |
| Checks | `ruff check` pass, `npm run typecheck` pass, `npm run lint` pass |
| SerpApi usage | **63 / 250** searches in 2026-12 (`data/usage/serpapi.json`) |
| Next | P2b UI (detail pages, climate charts), P3 research/chat |

## Latest changes — 2026-12-06

### Budget scopes and hotel filters

**What changed:**

- **`SearchRequest.budget_scope`** now selects what the per-person budget covers:
  - `flights`: hard-filter out round-trip flight fares above the budget; the shortlist
    confirms flights only and **does not fetch lodging** (3 calls instead of 6).
  - `flights_and_lodging` (default): flights above the budget are still filtered early; after
    shortlist enrichment, a candidate whose known flight + one lodging unit exceeds the
    budget is removed from the shortlist with an explicit warning.
- **`budget_verdict`** is now `within`, `over` or `unknown`, computed against the selected
  scope. For `flights` it compares the confirmed flight per person; for
  `flights_and_lodging` it compares flight + one lodging unit. Daily spending is never
  included, so `known` totals remain partial.
- **`HotelPreferences`** (only when the scope includes lodging):
  - `min_rating` accepts the Google Hotels thresholds **3.5 / 4.0 / 4.5**, mapped to
    SerpApi's `rating` values `7 / 8 / 9`;
  - `free_cancellation` maps to the documented `free_cancellation=true` filter;
  - `include_vacation_rentals` defaults to `false`, so results are hotels only; when enabled,
    the cheapest hotel or rental wins.
- **UI**: budget-scope selector ("Flights only" / "Flights + lodging"), conditional hotel
  fields (minimum rating, free cancellation, include rentals), scope-aware shortlist labels
  and budget badges. Switching scope to flights hides the hotel fields and skips lodging in
  the request.
- **`SearchMeta.budget_scope`** exposes the scope used by the response, so the client labels
  totals correctly ("Flight total" vs "Known total").
- **Filter diagnostics**: `over_budget_flights` is counted and shown; the no-results reason
  includes "over the €X flight budget".
- **Tests**: 46 passing, including flights-only shortlist (no hotel calls), over-budget
  removal, hotel rating/free-cancellation parameter mapping, rental exclusion and API
  validation of unsupported ratings.

**Measured live behavior (same Jan 10–31 window, cached discovery):**

| Scope | Result |
|---|---|
| `flights`, €100 pp | 8 candidates (4 over-budget flights filtered), shortlist 3, **0 hotel calls**, verdicts `within` |
| `flights_and_lodging`, €650 pp, rating 4.0+, free cancellation | 3 hotel calls (new filter params), shortlist 3, known totals Athens €129, Madrid €155, Faro €162.5, all `within` |

**Future — full trip budget (P3):** add a third scope that includes average daily living and
meal costs, researched per destination and travel month through Tavily web search, then
compare `flight + lodging + daily spending × nights`. This is deliberately **not implemented
yet**: until there is cited daily-spending evidence, the UI must not claim a complete trip
budget. The existing scopes and labels must stay honest about the missing component.

### Far-window fallback — dates beyond Explore's six months

**Problem.** The reported search (MXP/LIN/BGY, 14–28 Aug 2027, 10–14 nights, 2 travellers,
€900 pp) returned 0 candidates: Explore accepts only the current month + 5, so it was never
called. The airline schedule is not the limit — Google Flights returned 13 options for
MXP–MAD 14–28 Aug 2027 (€244 party total for 2 adults).

**Measured provider limits (direct probes):**

| Probe | Result |
|---|---|
| Explore `month=6` (June 2027) | `400` "`month` must be within the next 6 months: December (12) to May (5)" |
| Explore `month=8` / `month=10` | same `400` |
| Google Flights MXP–MAD 14–28 Aug 2027 | `200`, 13 options, €244 party total for 2 adults |
| Google Flights 14–28 Oct 2027 | `200`, 11 options |
| Google Flights 14–28 Nov 2027 / Dec 2027 / Aug 2028 | `200` with "hasn't returned any results" |

Skyscanner's API is partner-only (approved key), and Kiwi Tequila closed to new partners, so
neither is a drop-in option. Google Flights was already integrated for fare confirmation.

**What changed:**

- **Far-window fallback** ([`backend/app/services/far_window.py`](../backend/app/services/far_window.py)):
  when Explore reports `out_of_horizon`, discovery runs one Google Flights lookup per curated
  destination (fixture metadata, 17 airports), ordered by interest overlap, 4 concurrent
  lookups, using the requested departure and one representative stay length (midpoint,
  clamped to the window).
- **Budgeting**: fallback runs use `MAX_FAR_WINDOW_REQUESTS=14` (11 lookups + 3 hotel
  estimates); normal runs keep `MAX_TRAVEL_PROVIDER_REQUESTS=10`. Flight confirmation is
  skipped for fallback candidates because the fares are already date-specific.
- **Transparency**: `SearchMeta.discovery_mode` (`explore` | `flights_curated` | `fixture`),
  a "Flights fallback" badge next to the Live/Fixture badge, and warnings that state the
  narrower coverage and the single sample stay length.
- **Off-by-one horizon fixed**: Explore accepts the current month + 5, not + 6; regression
  test added.
- **Docs**: `README.md`, `docs/PROVIDERS.md` (measured horizons) and `.env.example` (new call
  budgets) updated; this file was reorganized as the consolidated progress log.

**Measured live behavior:**

| Search | Result |
|---|---|
| Aug 14–28 2027, 10–14 nights, 2 travellers (the reported search) | **8 candidates, 3 shortlisted** (Porto, Lisbon, Palermo), 11 Flights + 3 Hotels calls; 76 s cold before concurrency |
| Same search, warm SQLite cache | 0 calls, same 8 candidates and costs, 0.1 s |
| Sep 10–30 2027, cold | 5 candidates, 3 shortlisted, 11 Flights + 3 Hotels + 15 Open-Meteo calls, 29 s |
| Known totals (Aug sample dates 14–26) | Lisbon €219.5 pp (flight €165.5 + 12 nights lodging), Porto €343, Palermo €375.5 |

**Known limitations (far-window):**

- The fallback checks **11 of the 17 curated airports**, not the 10–30 destinations a full
  Explore search can return; it stops with an explicit warning.
- **One sample stay length** per destination; other dates in the window can price differently.
- Google Flights fares are party totals converted per person, still indicative; the ~330-day
  horizon is airline-driven and varies by carrier.
- No automated test for real provider latency; the concurrency gain was measured live
  (76 s → 29 s cold for 11 lookups).

### P2a — explicit no-results diagnostics

**Problem.** The same Aug 2027 search returned 0 candidates with a generic UI message; the
real cause (outside Explore's horizon) was buried in the caveats list.

**What changed:**

- **`SearchMeta.no_results_reason`**: a specific, user-facing explanation whenever no candidate
  can be returned.
- **Reasons covered**: window beyond the horizon (names the horizon month), trip length between
  the 2–5 / 5–8 / 12–16 night buckets, empty provider result, hard-filter exclusions with
  per-filter counts, and the fixture-only reason.
- **UI** ([`frontend/components/discovery-panel.tsx`](../frontend/components/discovery-panel.tsx)):
  the empty state shows the specific reason; the date field hints that live discovery covers
  about the next six months.
- **Test isolation** ([`backend/tests/conftest.py`](../backend/tests/conftest.py)): forces
  `DATA_MODE=fixture`, so the suite no longer depends on the developer's `.env` (with the
  local live `.env` three tests failed before this change).

**Live checks at the time:** Aug 2027 → 0 candidates with reason "covers only about the next
six months (through May 2027)"; Feb 2027 → 10 candidates, 3 shortlisted, 0 new calls
(cache).

## Current code map

- `backend/app/api/routes.py` — `/api/health`, `/api/search`.
- `backend/app/models/schemas.py` — `SearchRequest`, `Candidate`, `FlightOffer`,
  `CostEstimate`, `ClimateSummary`, `SearchMeta`, `SearchResponse`.
- `backend/app/providers/` — `serpapi.py` (Explore), `serpapi_flights.py`,
  `serpapi_hotels.py`, `openmeteo.py`, `fixtures.py`, `cache.py`, `http.py`.
- `backend/app/services/` — `discovery.py` (orchestration, hard filters),
  `far_window.py` (fallback), `climate.py`, `costs.py`, `scoring.py`, `usage.py`.
- `backend/app/db.py` — SQLite cache (`cache_entries`, WAL, `create_all`).
- `frontend/` — Next.js 16 UI: `components/discovery-panel.tsx` (form, results, warnings),
  `components/candidate-card.tsx`, `components/shortlist-table.tsx`,
  `components/destination-map.tsx`, `lib/scoring.ts` (local weight re-rank).
- `fixtures/destinations.json` — 17-destination synthetic dataset, also the metadata source
  for the far-window curated list.
- `backend/tests/` — API, providers, cache, costs, scoring, filtering and far-window tests.

## Milestone history

### P2 — shortlist, costs, SQLite cache (2026-12-06)

- **SQLite persistence** (`backend/app/db.py`): `cache_entries` table with provider, JSON
  payload, expiry and creation timestamps; WAL mode; relative `DATABASE_URL` resolved against
  the project root. `create_all` on startup for now; Alembic is still pending.
- **Persistent cache TTLs**: Open-Meteo climate 180 days, Explore 1h, Flights 1h, Hotels 6h.
  Shared by all live providers and survives backend restarts.
- **Flights confirmation** (`providers/serpapi_flights.py`): Google Flights round-trip fare for
  the sample dates, one call per destination, party-total converted per person.
- **Hotel estimates** (`providers/serpapi_hotels.py`): cheapest hotel for the requested
  occupancy, `total_rate` for the stay, freshness and source recorded; vacation rentals are a
  fallback only when no hotel quote exists.
- **Cost service** (`services/costs.py`): shortlist top 3, per-person flight + lodging, known
  total, completeness `partial`, nightly rate, rooms/occupancy assumptions.
- **Budget verdict**: `over` only when known costs already exceed the budget; otherwise
  `unknown` because daily spending is missing. Never reported as verified within budget.
- **UI**: shortlist table with flight, lodging, known total, freshness and budget verdict;
  shortlisted cards show the cost breakdown and data timestamps.

Measured live behavior:

| Observation | Result |
|---|---|
| SQLite cache after one live search | 20 rows: 12 climate + 8 SerpApi (2 Explore, 3 Flights, 3 Hotels) |
| Backend restart + identical search | **0 provider calls**, identical shortlist and costs |
| Live P2 search (Jan 10–31, 2 travellers) | 12 candidates, 3 shortlisted, 8 SerpApi calls + 36 Open-Meteo calls, ~6 s cold |
| Shortlist costs | Athens €129 pp (flight €48 + 7 nights €82), Madrid €94, Faro €145, daily spending excluded |
| Flights price basis | 2 adults €308 vs 1 adult €154 on the same itinerary → party total |
| Flights return selection | second call with `departure_token` returned the return leg and the same €308 price |
| Hotels | 20 properties for Athens, rate_per_night €41 and total_rate €287 for 7 nights for 2 guests; one unit per party |
| SerpApi usage counter | 12 searches in 2026-12 after P2 verification (cap 250) |

Checks at the time: ruff pass, **30 tests passed**, typecheck/lint/build pass, headless-Chrome
smoke (12 cards, 3 shortlist rows, map, slider). Screenshot:
[`docs/screenshot-p2-live.png`](screenshot-p2-live.png).

### P1 — live discovery, climate, ranking, map (2026-12-06)

- **Live SerpApi Explore adapter** (`backend/app/providers/serpapi.py`): origin airports,
  month buckets, travel-duration buckets, party size, EUR, call cap, 1h response cache,
  dedupe by destination, per-person conversion of the party-total fare.
- **Live Open-Meteo climate adapter** (`openmeteo.py`): three sample years for the departure
  month, daily max/min, wet-day fraction (≥1 mm), wind, 30-day cache, 8-way concurrency.
- **Deterministic scoring** (`services/scoring.py`): climate comfort, interest overlap and
  logistics; missing components excluded and weights renormalized; coverage exposed per
  candidate. Budget waits for P2, context for P3.
- **Usage guard**: file-backed monthly SerpApi counter (`data/usage/serpapi.json`) capped by
  `SERPAPI_MONTHLY_CAP`; per-run provider call limit; provider-call counts and SerpApi
  monthly usage returned in `meta`.
- **UI**: live/fixture badge, ranked cards with climate and flight data, MapLibre map with
  markers and attribution, local weight sliders recomputing scores without API calls, data
  coverage per card, caveats panel with filter counts and provider usage.
- **MapLibre worker workaround**: worker copied to `public/` by a postinstall script because
  Turbopack cannot bundle it; `setWorkerUrl` points at it.

Measured live behavior:

| Observation | Result |
|---|---|
| Explore exact dates (`outbound_date` + `return_date`, no `month`) | `200` but **empty results** |
| Explore `month` + exact dates | `400`: "`month` cannot be set if `outbound_date` is specified" |
| Explore month mode (MXP/LIN/BGY, Jan, 1 week, 2 adults) | **67 destinations**, `start_date`, `end_date`, `link`, `flight_price`, `flight_duration`, `number_of_stops` |
| Pagination | absent (`serpapi_pagination: None`) |
| Price basis | **party total**: on 35 identical itineraries, 2-adult prices were exactly double 1-adult prices |
| Explore horizon | current month + 5 (refined later; was recorded as "next 6 months") |
| Live search (Jan 10–31, 3–7 nights, 2 travellers) | 12 candidates after filters, 2 SerpApi calls, 36 Open-Meteo calls, ~17 s cold, cached afterwards |
| Tavily smoke | `200`, 1 result with `published_date`; key valid |
| DeepSeek smoke (`deepseek-flash`) | `200`, 42 tokens, model served as `deepseek-flash`; key valid |
| Geoapify smoke | `200`, Lisbon coordinates + `timezone: Europe/Lisbon`; key valid |

Checks at the time: ruff pass, **21 tests passed**, typecheck/lint/build pass, headless-Chrome
smoke in fixture and live modes (weight slider changed the top score 73 → 66). Screenshots:
[`docs/screenshot-p0.png`](screenshot-p0.png) (fixture),
[`docs/screenshot-p1-live.png`](screenshot-p1-live.png) (live).

### P0 — scaffold (2026-12-06)

- Monorepo scaffold (`frontend/`, `backend/`, `fixtures/`, `docs/`).
- Pydantic schemas, fixture dataset (17 destinations), FastAPI `/api/health` and
  `/api/search`, hard filters, fixture provider, explicit missing-data labels.
- Next.js UI with form, fixture banner, cards and caveats.
- `.env.example`, `.env` gitignored, secrets server-side only.
- Provider contract verification in `docs/PROVIDERS.md`.

Checks at the time: ruff pass, **8 tests passed**, typecheck/lint/build pass, browser smoke
(16 cards, `POST /api/search` 200).

## Verification (current)

| Check | Command | Result |
|---|---|---|
| Backend lint | `cd backend && ruff check --no-cache .` | Pass |
| Backend tests | `pytest` with `-p no:cacheprovider -p no:tmpdir -k "not usage_counter"` | **38 passed** (1 deselected) |
| Frontend types | `cd frontend && npm run typecheck` | Pass |
| Frontend lint | `cd frontend && npm run lint` | Pass |
| Page compiles | `GET http://127.0.0.1:3000` | `200`, form and hint render |
| Search via frontend proxy | `POST http://127.0.0.1:3000/api/search` | Aug 2027: 8 candidates, `flights_curated` |
| Aug 2027 search | `POST /api/search` | 8 candidates, 3 shortlisted, 11 Flights + 3 Hotels calls |
| Warm repeat | same search | 0 calls, identical results |

Test suite: 39 tests collected. The single `tmp_path` test
(`test_usage_counter_persists_and_respects_cap`) cannot run in this sandbox because newly
created temp directories are access-denied; its logic was executed manually and passed. On a
normal shell, plain `pytest -q` works.

**Not re-run this session:** production build and headless-Chrome smoke. Chrome and Edge abort
in this sandbox (`crashpad OpenProcess` / `ProcessSingleton` access denied), so the new empty
state and "Flights fallback" badge are typechecked and compiled, not visually verified. The
last successful build/smoke evidence is from P2.

## Known limitations (current)

- **Coverage**: Explore is limited to the current month + 5; the far-window fallback covers
  11 of the 17 curated airports with one sample stay length per destination. Both are labelled
  in the UI.
- **Fares**: indicative, not quotes. Explore prices are sample itineraries; Google Flights
  prices are party totals converted per person. Taxes, fees, bags and availability remain
  unverified.
- **Costs**: daily spending is missing, so completeness stays `partial` and the budget verdict
  can only be `over` or `unknown`.
- **Lodging**: one unit for the whole party, cheapest property (often a hostel or guest house);
  taxes/fees may be excluded.
- **Climate**: historical monthly average with a comfort heuristic (ideal daily high 24 °C);
  explicit climate preferences are not interpreted.
- **Interests**: scored only for the 17 curated airport profiles; other Explore destinations
  show lower coverage, not a zero score.
- **Map**: MapLibre demo tiles (Natural Earth) for development; a licensed basemap is a P4
  decision.
- **Persistence**: `create_all` instead of Alembic; no schema history yet.
- **Usage counter**: file-backed `data/usage/serpapi.json`, separate from the SQLite cache;
  conservative (counts every HTTP call).
- **Not implemented**: destination detail pages, climate charts, daily spending, deep research,
  contextual chat, PostgreSQL, P5 watchlist/alerts.

## Environment notes

- Python 3.12.15 lives under `.python/` with the venv in `.venv/` (both gitignored). A fresh
  clone needs Python 3.12+ or `uv`.
- The backend for this session runs on `127.0.0.1:8000` (started without `--reload`, because
  the sandbox does not deliver reload events reliably). Assistant-started background jobs can be
  stopped when a turn ends, and a stopped job wrapper can leave the uvicorn child alive; for a
  stable dev server, run `cd backend && uvicorn app.main:app --reload --port 8000` in your own
  terminal. If `:8000` is already in use, check `netstat -ano | findstr :8000` and stop the
  stale PID before starting a new one.
- The Next.js dev server runs on `127.0.0.1:3000`; `/api/*` is proxied to the backend.
- `.env` is live mode with valid keys; `.env.example` documents placeholders and the per-run
  call budgets (`MAX_TRAVEL_PROVIDER_REQUESTS=10`, `MAX_FAR_WINDOW_REQUESTS=14`).
- Sandbox limits observed this session: Next.js build/workers and headless Chrome/Edge are
  blocked; pytest cannot create `.pytest_cache` or `tmp_path`. These do not affect the app
  when run from a normal shell.
- SerpApi usage counter reads **60 / 250** for 2026-12 after this session's live checks and
  the two far-window runs.

## Next steps

1. **P2b UI**: destination detail pages with monthly climate charts; split the long
   `discovery-panel` into smaller components.
2. **Coverage**: extend the curated fallback list beyond the 17 fixture airports (or allow a
   second sample date); evaluate Amadeus if a commercial agreement is acceptable.
3. **Costs**: add a daily-spending estimate so totals can become complete and the budget can
   be enforced as a soft constraint.
4. **P3**: Tavily-based deep research with citations, SSE progress, bounded contextual chat.
5. **Quality**: run the production build and browser smoke in a normal shell; add the
   remaining fixture evaluation cases from `AGENTS.md` (target 20+, then 50).
