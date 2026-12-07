# Provider contracts — verified 2026-12-06

Sources are official documentation, fetched on the verification date. Anything the docs do
not state is marked **NOT DOCUMENTED**; nothing here is inferred from memory or third-party
posts.

## SerpApi

Shared: `GET https://serpapi.com/search`, `api_key` query parameter required, `engine`
selects the endpoint. Cache is served only for identical parameters and expires after 1h;
cached searches are free and not counted against the monthly plan.

### Google Travel Explore (`engine=google_travel_explore`) — discovery step of the hybrid

Source: https://serpapi.com/google-travel-explore-api

Google picks the sample dates inside a month (measured: 27 of 45 starts on a Thursday, 13–16
nights for the "2 weeks" bucket), so a narrower window can filter every destination out —
measured 2026-12-07: 17 candidates, 0 inside 2026-04-06 → 2026-04-20. The app therefore uses
Explore for *which* destinations exist and keeps its samples when they fit; otherwise it
re-prices the same destinations with Google Flights on the requested dates.

- Required: `departure_id` (IATA or kgmid; multiple comma-separated).
- Dates: `outbound_date`, `return_date` (`YYYY-MM-DD`, return required for round trip);
  `month` (1–12, `0` = any month in the next 6 months); `travel_duration` buckets
  (`1` weekend, `2` one week, `3` two weeks).
- Party: `adults`, `children`, `infants_in_seat`, `infants_on_lap`.
- Filters: `travel_class`, `stops`, `max_price`, `max_duration` (minutes), `bags`,
  airline include/exclude, `interest`.
- Localization: `gl`, `hl`, `currency` (default USD).
- Documented sample response: `destinations[]` with `destination_id`, `name`, `country`,
  `gps_coordinates{latitude,longitude}`, `destination_airport{code}`, `start_date`,
  `flight_price`, `flight_duration`, `number_of_stops`, `airline`, `airline_code`.
- **Gaps**: no `end_date`, `link`, pagination token or total price in the documented
  (explicitly truncated) sample; arbitrary date windows and exact N-night duration are not
  documented; whether `flight_price` is per person and round-trip is not documented.

**Measured live behavior (2026-12-06, app key):**

- `outbound_date` + `return_date` with no `month` → `200` but **zero destinations**
  (`error: Empty results for departure_id`).
- `month` + `outbound_date` → `400`: "`month` cannot be set if `outbound_date` is specified."
- `month=1`, `travel_duration=2`, two adults, `departure_id=MXP,LIN,BGY` → **67
  destinations**, each with `start_date`, `end_date`, `link`, `flight_price`,
  `flight_duration`, `number_of_stops`, `airline`, `gps_coordinates`,
  `destination_airport.code`. `serpapi_pagination` is absent.
- **Price basis**: on 35 identical itineraries, two-adult prices were exactly double
  one-adult prices (e.g. Barcelona 64 vs 32, Berlin 76 vs 38). `flight_price` is therefore
  the **total for the requested party**, not per person. The app divides by party size and
  labels the result as an indicative per-person fare.
- Explore only covers the current month plus five; month/duration buckets are the only
  supported way to express dates. Measured 2026-12-06: `month=6` and later return `400`
  "`month` must be within the next 6 months: December (12) to May (5)"; the app uses the
  current month + 5.
- **Region behavior**: a request from MXP with no region parameter returned 67 destinations
  concentrated in Europe/North Africa. Explore has an `arrival_area_id` parameter (kgmid), but
  the app has no reliable kgmid lookup, so it filters results by country/continent and uses
  bounded Flights lookups on a curated global list for non-European targets.

### Google Flights (`engine=google_flights`)

Source: https://serpapi.com/google-flights-api

- `type=1` round trip requires `outbound_date` and `return_date`; return legs typically need
  a second call with `departure_token`.
- Filters: `stops`, airlines, `bags`, `max_price`, `max_duration`, time windows,
  `sort_by`, `show_hidden`, `deep_search`.
- Response: `best_flights[]` / `other_flights[]` with `flights[]` legs
  (`departure_airport{id,time}`, `arrival_airport{id,time}`, `duration` in minutes,
  `airline`, `flight_number`), `layovers[]`, `total_duration`, `price`,
  `booking_token`; plus `price_insights`.
- **Gaps**: no documented pagination; `departure_token` follow-up response schema not
  documented; whether `price` is round-trip/per-person is not documented.
- **Measured live behavior (2026-12-06)**: `type=1`, 2 adults, MXP→ATH 2027-01-18/25
  returned one outbound leg, `price 308`, `departure_token` present and no `booking_token`.
  The same query for 1 adult returned `price 154`, i.e. **party total**. A second call with
  `departure_token` returned only `other_flights` (one return leg, ATH→MXP) with the same
  `price 308` and a `booking_token`. One Flights call is enough to confirm the round-trip
  fare; the return call is only needed to pick a return flight.
- **Horizon is airline-driven (~330 days)**: MXP→MAD 14–28 Aug 2027 returned 13 options
  (€244 party total) and Oct 2027 returned 11 options, while Nov 14 2027, Dec 2027 and
  Aug 2028 returned `200` with "Google Flights hasn't returned any results". This is what
  makes the far-window fallback possible where Explore stops (current month + 5).

### Google Hotels (`engine=google_hotels`)

Source: https://serpapi.com/google-hotels-api

- Required: `q` (free text) unless `property_token`; `check_in_date`, `check_out_date`.
- `adults` (default **2**), `children`, `children_ages`; `currency`; filters for price,
  rating, class, amenities, free cancellation, property type.
- Pagination: `next_page_token`.
- Response: `properties[]` with `name`, `property_token`, `rate_per_night{lowest,
  extracted_lowest, before_taxes_fees, extracted_before_taxes_fees}`,
  `total_rate{...}`, `prices[]`, ratings, amenities; `search_information.total_results`.
- **Gaps**: tax inclusion and per-room/per-stay semantics are not documented beyond field
  names; `hotel_class` for `properties[]` not documented.
- **Measured live behavior (2026-12-06)**: Athens, 2 adults, 7 nights returned 20
  properties. The first result (a vacation rental) had `rate_per_night.extracted_lowest = 41`
  and `total_rate.extracted_lowest = 287` for the stay, with `prices[0].num_guests = 2`.
  Properties include hotels and vacation rentals; the adapter prefers hotels and uses
  `total_rate` for the requested occupancy.

### Quotas (official)

Free 250 searches/month; Starter $25/month for 1,000; cached/errored searches are not
counted. The app caps itself at 250 successful uncached searches/month.

## Open-Meteo

Sources: https://open-meteo.com/en/docs/historical-weather-api and
https://open-meteo.com/en/docs

- Historical endpoint: `GET https://archive-api.open-meteo.com/v1/archive` (different host
  from forecast). Required: `latitude`, `longitude`, `start_date`, `end_date`, and at least
  one data block such as `daily=`.
- Forecast endpoint: `GET https://api.open-meteo.com/v1/forecast`, `forecast_days` 0–16
  (default 7), optional `past_days`.
- Daily variables: `temperature_2m_max`, `temperature_2m_min`, `temperature_2m_mean`,
  `precipitation_sum`, `precipitation_hours`, `wind_speed_10m_max`, `wind_gusts_10m_max`,
  `relative_humidity_2m_mean`, `sunshine_duration` (seconds), `weather_code`.
- `timezone=auto` or an explicit IANA zone; daily aggregates follow it.
- Historical archive starts 1940; end date cannot be in the future.
- Free tier is non-commercial: 600 calls/min, 5,000/hour, 10,000/day, 300,000/month.
  Requests longer than two weeks or with more than ten variables count as multiple calls.
- **Measured live behavior**: archive requests for the departure month in three separate
  years worked with `timezone=auto`; 12 destinations × 3 years = 36 calls returned complete
  daily arrays (temperature, precipitation, wind).
- Attribution: CC BY 4.0; display "Weather data by Open-Meteo.com" linked to
  https://open-meteo.com/ next to the data.

## Tavily

Sources: https://docs.tavily.com/

- Base `https://api.tavily.com`; `POST /search`, `POST /extract`; auth
  `Authorization: Bearer tvly-...`.
- Search: only `query` is required; `search_depth` (`basic` default, `advanced`, `fast`,
  `ultra-fast`), `max_results` 0–20 (default 10), `topic`, `include_domains`,
  `exclude_domains`, `include_raw_content`, `include_answer`, `include_published_date`,
  `time_range` / `start_date` / `end_date`, `country`, `language`, `max_age_hours`.
- Search response: `results[]` with `title`, `url`, `content`, `score`, optional
  `raw_content` / `published_date`; optional `answer`; `usage.credits`.
- Extract: `urls` (1–20), optional `query`, `extract_depth`, `format`, `timeout`;
  response `results[]` (`url`, `raw_content`, `published_date`) and `failed_results[]`.
- Credits: free 1,000/month; search basic/fast/ultra-fast = 1 credit, advanced = 2; extract
  basic = 1 credit per 5 successful URLs. Rate limits from 100 RPM (free) to 1,500 RPM.
- `days` is no longer in the schema; use date-window fields.
- **Measured live behavior**: one basic search with `max_results=1` and
  `include_published_date=true` returned `200`, one result with `title`, `url`, `content`,
  `score`, `published_date`; the key is valid. `usage.credits` was absent unless
  `include_usage` is requested.
- **Measured live behavior (2026-12-07)**: one basic search with `max_results=6` for
  "travel costs Lisbon ... hotel double room price December" returned enough snippets for a
  cost extraction (daily 40–100 EUR, lodging 69–180 EUR/night, 3 sources). The app still allows
  a deterministic second query (`COST_RESEARCH_MAX_SEARCHES`) focused on whichever range is
  missing; results are cached in SQLite for 90 days (30 for partial).

## Frankfurter (ECB reference rates)

Sources: https://frankfurter.dev/

- Base `https://api.frankfurter.dev/v1`; `GET /latest?base=EUR&symbols=USD,GBP,TRY`.
  Free, no key, no attribution requirement in the API; rates come from the ECB.
- Response: `amount`, `base`, `date` (latest business day), `rates` keyed by ISO code.
- **Measured live behavior (2026-12-07)**: `date=2026-12-04`, EUR→USD `1.0801`,
  EUR→GBP `0.83413`, EUR→TRY `55.082`.
- Used only to convert researched cost ranges to EUR: one request per non-EUR currency per
  day, cached 24 hours. An unsupported/missing currency leaves that range unknown.

## GOV.UK Content API

Source: https://content-api.publishing.service.gov.uk/

- `GET https://www.gov.uk/api/content/{path}`; foreign travel advice example:
  `.../foreign-travel-advice/italy`. No auth, no search/filter; path lookup only.
- Travel advice `details` includes `alert_status`, `change_description`,
  `change_history[]` and `parts[]` (`slug`, `title`, `body` HTML).
- Max 10 requests/second per client; Open Government Licence v3.0. UK perspective — not
  Italian entry rules.

## DeepSeek

Sources: https://api-docs.deepseek.com/quick_start/pricing/ and
https://api-docs.deepseek.com/guides/tool_calls/

- Base URL `https://api.deepseek.com` (OpenAI-compatible), `Authorization: Bearer` key.
- **Current model IDs: `deepseek-flash` and `deepseek-v4-pro`.** The legacy
  `deepseek-chat` and `deepseek-reasoner` were retired on 2026-07-24. Default here:
  `deepseek-flash`, overridable with `DEEPSEEK_MODEL`.
- 1M-token context, 384K max output, thinking mode on by default, tool calling supported on
  both models.
- Pricing per 1M tokens (peak; off-peak is half): `deepseek-flash` input $0.30 cache-miss /
  $0.006 cache-hit, output $1.20; `deepseek-v4-pro` $1.32 / $0.044, output $3.96.
- **Measured live behavior**: one `chat/completions` call with `deepseek-flash` and
  `max_tokens=5` returned `200`, served model `deepseek-flash`, 42 total tokens (37 prompt /
  5 completion, including 5 reasoning tokens). The key and model ID work.
- **Cost extraction (2026-12-07)**: thinking mode is on by default and consumes the
  `max_tokens` budget before any content, so a small budget returned an empty answer. Cost
  extraction sets `{"thinking": {"type": "disabled"}}` alongside
  `response_format={"type":"json_object"}`; one call then returned valid JSON with ~2.6k total
  tokens. No temperature tuning is relied on (ignored in thinking mode).
- **Balance, not usage**: the only official billing endpoint is `GET /user/balance` (Bearer
  key). It returns `is_available` and `balance_infos[]` with `currency` (`USD`/`CNY`),
  `total_balance`, `granted_balance`, `topped_up_balance` as strings. There is no official
  usage/spend endpoint; the platform dashboard uses internal endpoints that the API key cannot
  call and that the app does not use.
- **Measured live behavior (2026-12-07)**: `GET /user/balance` returned USD 3.59 (topped-up
  3.59, granted 0, available true). The strip caches it for 5 minutes and labels it
  account-wide, because it includes the coding harness and other tools.

## Geoapify (optional)

Source: https://www.geoapify.com/

- Free tier 3,000 credits/day, attribution required. **Measured live behavior**: geocoding
  `"Lisbon, Portugal"` returned `200` with coordinates and `timezone.name =
  Europe/Lisbon`. This is a viable way to fill timezone/geocoding gaps later; not used in P1.

## Implementation implications

1. Google Flights needs a destination, so discovery is hybrid: Explore names the destinations
   for the month/bucket (cheap, broad, own sample dates), and Flights prices the requested
   dates on that same list only when too few samples fall inside the window.
2. `flight_price` is the party total (measured); convert to per person and never call it a
   verified total. Taxes, fees and bags remain unknown.
3. Long historical climate queries cost multiple Open-Meteo calls; sample the departure month
   across three years and cache instead of pulling decades.
4. DeepSeek model IDs are configuration, not constants. Tavily requires `time_range`/date
   fields instead of `days`. Geoapify can fill coordinates/time zones if needed.
