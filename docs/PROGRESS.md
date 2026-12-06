# Progress

## 2026-12-06 — P2 core complete (shortlist, costs, SQLite cache)

### Done

- **SQLite persistence** (`backend/app/db.py`): `cache_entries` table with provider, JSON
  payload, expiry and creation timestamps; WAL mode; relative `DATABASE_URL` resolved against
  the project root. `create_all` on startup for now; Alembic is a P2b task.
- **Persistent cache TTLs**: Open-Meteo climate 180 days, Explore 1h, Flights 1h, Hotels 6h.
  The same cache is shared by all live providers and survives backend restarts.
- **Flights confirmation** (`providers/serpapi_flights.py`): Google Flights round-trip fare
  for the sample dates, one call per destination, party-total converted per person.
- **Hotel estimates** (`providers/serpapi_hotels.py`): cheapest hotel for the requested
  occupancy, `total_rate` for the stay, freshness and source recorded; vacation rentals are
  a fallback only when no hotel quote exists.
- **Cost service** (`services/costs.py`): shortlist top 3, per-person flight + lodging,
  known total, completeness `partial`, nightly rate, rooms/occupancy assumptions.
- **Budget verdict**: `over` only when known costs already exceed the budget; otherwise
  `unknown` because daily spending is missing. Never reported as verified within budget.
- **UI**: shortlist table with flight, lodging, known total, freshness and budget verdict;
  shortlisted cards show the cost breakdown and data timestamps.
- **Tests**: 30 backend tests, including SQLite cache reuse across provider instances,
  Flights/Hotels parsing with mocked HTTP, cost arithmetic and shortlist integration.

### Measured live behavior (2026-12-06)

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

### Checks run

| Check | Command | Result |
|---|---|---|
| Backend lint | `ruff check --no-cache .` | Pass |
| Backend tests | `pytest -q` | **30 passed** |
| Frontend types | `npm run typecheck` | Pass |
| Frontend lint | `npm run lint` | Pass |
| Production build | `npm run build` | Pass (`/` dynamic) |
| Browser live smoke | headless Chrome | 12 cards, 3 shortlist rows, map, local slider, no console errors |
| Browser fixture smoke | headless Chrome | 16 cards, no shortlist/costs, no console errors |

Screenshot: [`docs/screenshot-p2-live.png`](screenshot-p2-live.png).

### Known limitations (P2 core)

- **No destination detail pages or climate charts yet** (P2b).
- **Daily spending missing**, so completeness stays `partial` and budget cannot be confirmed;
  only "over known budget" is meaningful.
- Shortlist is capped at **3**, not 5, to keep the per-run call budget at 2 Explore + 3
  Flights + 3 Hotels = 8 calls, inside the default 10.
- Occupancy assumes one lodging unit for the whole party; multiple rooms/children and
  taxes-included rates are not handled.
- Flight confirmation uses the sample dates returned by Explore, not arbitrary user dates.
- SerpApi monthly usage is still a JSON file; cache and usage are separate stores.
- `create_all` instead of Alembic; no schema history yet.

## 2026-12-06 — P1 complete (live discovery, climate, ranking, map)

### Done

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
- **Docs**: provider contracts and measured live behavior updated.

### Measured live behavior (2026-12-06)

| Observation | Result |
|---|---|
| Explore exact dates (`outbound_date` + `return_date`, no `month`) | `200` but **empty results** |
| Explore `month` + exact dates | `400`: "`month` cannot be set if `outbound_date` is specified" |
| Explore month mode (MXP/LIN/BGY, Jan, 1 week, 2 adults) | **67 destinations**, `start_date`, `end_date`, `link`, `flight_price`, `flight_duration`, `number_of_stops` |
| Pagination | absent (`serpapi_pagination: None`) |
| Price basis | **party total**: on 35 identical itineraries, 2-adult prices were exactly double 1-adult prices |
| Explore horizon | next 6 months only |
| Live search (Jan 10–31, 3–7 nights, 2 travellers) | 12 candidates after filters, 2 SerpApi calls, 36 Open-Meteo calls, ~17 s cold, cached afterwards |
| Tavily smoke | `200`, 1 result with `published_date`; key valid |
| DeepSeek smoke (`deepseek-flash`) | `200`, 42 tokens, model served as `deepseek-flash`; key valid |
| Geoapify smoke | `200`, Lisbon coordinates + `timezone: Europe/Lisbon`; key valid |

### Checks run

| Check | Command | Result |
|---|---|---|
| Backend lint | `ruff check --no-cache .` | Pass |
| Backend tests | `pytest -q` | **21 passed** |
| Frontend types | `npm run typecheck` | Pass |
| Frontend lint | `npm run lint` | Pass |
| Production build | `npm run build` | Pass |
| Browser smoke, fixture (production build) | headless Chrome | 16 cards, map canvas, no console errors |
| Browser smoke, live (production build) | headless Chrome | 12 cards, Live badge, map, weight slider changed the top score 73 → 66, no console errors |

Screenshots: [`docs/screenshot-p0.png`](screenshot-p0.png) (fixture) and
[`docs/screenshot-p1-live.png`](screenshot-p1-live.png) (live).

### Known limitations (P1)

- **Explore returns sample itineraries**, not user-chosen dates. The app filters them to the
  requested window/trip length; exact-date confirmation is P2 (Flights).
- **Price is still indicative**: party total converted to per person, but taxes, fees, bags
  and actual availability are unverified. Budget is not enforced (P2).
- **Climate is a comfort heuristic** (ideal daily high 24 °C) and a historical average for
  the departure month; it is not a forecast and does not interpret climate preferences yet.
- **Interests are scored only for curated airport profiles** (17 cities); many Explore
  destinations have no profile and therefore lower coverage, not a zero score.
- **MapLibre demo tiles** (Natural Earth) are low-detail and for demos; a licensed basemap is
  a P4 decision. Attribution is shown.
- **Cold live search takes ~17 s** because of climate fan-out (36 requests for 12 candidates);
  cached responses are instant. In-memory cache resets on restart.
- **SerpApi usage** is tracked per month in `data/usage/serpapi.json`; cached searches are
  free, but this app counts every HTTP call it makes, so the counter is conservative.
- Explore empty month/bucket combinations are reported but still consume a call in the
  current implementation.
- No shortlist, comparison table, detail pages, hotel estimates, research or chat yet.

### Verified keys

The project `.env` was used for one-off live probes and searches: SerpApi (4 searches recorded
in the usage counter, plus exploratory probes for contract verification), Tavily (1 credit),
DeepSeek (~42 tokens), Geoapify (1 credit), Open-Meteo (free tier). No keys are logged or
committed.

## 2026-12-06 — P0 complete

### Done

- Monorepo scaffold (`frontend/`, `backend/`, `fixtures/`, `docs/`).
- Pydantic schemas, fixture dataset (17 destinations), FastAPI `/api/health` and
  `/api/search`, hard filters, fixture provider, explicit missing-data labels.
- Next.js UI with form, fixture banner, cards and caveats.
- `.env.example`, `.env` gitignored, secrets server-side only.
- Provider contract verification in `docs/PROVIDERS.md`.

### Checks run

| Check | Command | Result |
|---|---|---|
| Backend lint | `ruff check .` | Pass |
| Backend tests | `pytest -q` | **8 passed** (superseded by P1's 21) |
| Frontend types | `npm run typecheck` | Pass |
| Frontend lint | `npm run lint` | Pass |
| Production build | `npm run build` | Pass |
| Browser smoke | headless Chrome: load, submit, results | 16 cards, `POST /api/search` 200 |

### Environment notes

- Python 3.12.15 was installed under `.python/` with `uv`; the venv is `.venv/` (both
  gitignored). A fresh clone needs Python 3.12+ or `uv`.
- Running Next.js under the DSH `workspace-write` sandbox fails with `spawn EPERM` because
  Next forks its dev/build workers. This is a sandbox limitation; the project itself runs
  normally from a shell.
