# Flight data providers — alternatives to SerpApi

_Research date: 2026-12-07. Prices and quotas change: re-verify the linked pages before
switching. Third-party figures are labelled as such; nothing here is inferred from memory._

**Update 2026-12-07 (later the same day):** discovery is now hybrid and both jobs are still
Google Flights/Explore: Explore names the destinations for a month and duration bucket (1–4
searches), and Google Flights prices the requested dates on those destinations only when too
few Explore samples fall inside the window (up to 10 lookups). A SerpApi replacement would have
to cover both the "anywhere for a month" list and the route/date lookup.

## What the app actually needs

Two different jobs, currently both served by SerpApi:

1. **Flexible discovery** — "from MXP/LIN/BGY, in March, 3–7 nights, where can I go?" This is
   Google Travel Explore (2 calls per cold search).
2. **Exact-date fare confirmation** — "round trip MXP→ATH on these dates" for the top 3
   shortlisted destinations (3 calls per cold search, 1 each).

Hotel estimates are a third job, now a per-search choice in the UI (`include_hotels`, default
off) behind an operator kill-switch (`HOTEL_ESTIMATES_ENABLED`, see `docs/PROGRESS.md`). A
replacement for job 2 alone saves 3 of the 5 SerpApi searches per cold search; only replacing
job 1 as well would remove the SerpApi dependency, and no self-serve API below offers
Explore's "anywhere" search.

## Summary

| Provider | What it gives | Access and cost | "Anywhere" discovery | Fit for WhereNext |
|---|---|---|---|---|
| **SerpApi** (current) | Google Travel Explore, Google Flights, Google Hotels | 250 free searches/month, then $25/month per 1,000 | **Yes** (Explore) | Works; quota is the constraint |
| **SearchApi.io** | Google Flights, Flights Calendar, Flights Deals, Hotels | 100 free searches (one-time), then $40/month per 10,000 | Partial (`flights_deals` from one airport) | Closest drop-in for job 2 at higher volume |
| **FlightAPI.io** | Aggregated fares from 700+ OTAs/agents | Free plan 100 requests / 30 days; a price search costs 2 credits | No | Cheap low-volume confirmation, no discovery |
| **Amadeus Self-Service** | GDS airline content (Flight Offers Search v2) | Free test environment (limited, cached data); production pay-per-call, price on the portal | No | Legitimate commercial path; test data is **not** live fares |
| **Duffel** | Airline/GDS content + booking (Orders) | No upfront; $3 per order, 1500:1 free search:book ratio, $0.005 per excess search | No | Booking-oriented; overkill for a no-booking app |
| **Travelpayouts / Aviasales Data API** | Cached fares users already searched (up to 7 days old), price calendars | Affiliate token required; free with the affiliate programme | Approximate (`prices/latest` by origin) | "Price snapshot" only, never quotes; affiliate terms |
| **Kiwi.com Tequila** | Virtual interlining search | **Closed to self-serve since 2024-05-30**; B2B partners only | Was yes | Not available |
| **Skyscanner Travel API** | Metasearch fares | Partner application, not self-serve | No | Not available to a personal project |
| **Apify / RapidAPI Google Flights scrapers** | Google Flights and Explore screenshots as JSON | Pay per run/credits | Yes (scraped Explore) | Unofficial scraping; against the project's no-scraping rule |

## Details

### SearchApi.io

- Same class of product as SerpApi: Google results as JSON, with `google_flights`,
  `google_flights_calendar` (a date × price grid in one call) and `google_flights_deals`
  (deals from one airport).
- Cost claimed from its pricing page: **100 free searches, then $40/month for 10,000**
  ($4 per 1,000) — about 6× cheaper per search than SerpApi's Starter.
- For this app: `flights_calendar` is interesting because one call can price a whole date
  window, which is exactly what the far-window fallback does today with one call per
  destination. `flights_deals` is not a full Explore replacement (origin + fixed filters,
  not the month/duration bucket semantics).
- Sources: https://www.searchapi.io/pricing , https://www.searchapi.io/docs/google-flights-calendar-api

### FlightAPI.io

- Aggregates fares from 700+ OTAs; a price search costs 2 credits, free plan 100 requests per
  30 days (i.e. ~50 price searches), then paid plans.
- No discovery endpoint; you must name origin, destination and dates.
- Fares are indicative and party-total style, similar caveats to Google Flights data.
- Source: https://www.flightapi.io/documentation/flight-price-api/

### Amadeus Self-Service

- `GET /v2/shopping/flight-offers` (Flight Offers Search) against airline/GDS inventory.
- **Test environment**: free, rate-limited (10 TPS), limited **cached** data — fine for
  development, no good for a live "today's fare" product.
- **Production**: pay per call beyond a free quota; pricing is shown in the portal.
  A 90 % discount on search calls applies when bookings are created through Amadeus.
- No Explore-style discovery; results are per route and date, and low-cost carriers are only
  partially covered.
- Sources: https://developers.amadeus.com/pricing ,
  https://developers.amadeus.com/self-service/category/flights

### Duffel

- Airline content via API with real bookability (`Orders`). Pricing per the pricing page:
  $3 per confirmed order, 1 % managed content, $2 per paid ancillary, free search allowance up
  to a 1500:1 search-to-book ratio, $0.005 per excess search.
- Attractive only if the product sold flights; WhereNext explicitly does not book.
- Source: https://duffel.com/pricing

### Travelpayouts / Aviasales Data API

- Cached prices that Aviasales users found recently (up to ~7 days), plus price calendars and
  "latest prices from an origin". Free with an affiliate token; prices are historical, not
  live quotes, and the API returns RUB in some endpoints, so a conversion layer would be
  needed.
- Useful for a cheap "where is it cheap from here" signal, not for confirmed fare checks.
- Sources: https://support.travelpayouts.com/hc/en-us/articles/203956163-Aviasales-Data-API ,
  https://www.travelpayouts.com/

### Not viable

- **Kiwi.com Tequila**: self-serve registration closed on 2024-05-30; B2B partners only.
- **Skyscanner Travel API**: partner application and commercial agreement required.
- **Google Flights**: no public API; everything above either scrapes it (SerpApi,
  SearchApi, Apify actors) or comes from distributors (Amadeus, Duffel).
- **Apify / RapidAPI scrapers**: functionally closest to Explore, but unofficial scraping,
  against the project rule "no scraping workarounds for blocked APIs".

## Recommendation for now

1. **Keep SerpApi for discovery.** Explore remains the only self-serve "anywhere" search in
   the current stack; replacing it would mean losing the core feature.
2. **Leave hotel estimates off in the search form** (the UI toggle defaults to off): that
   already cuts a cold search from 8 to 5 SerpApi calls.
3. If flight confirmation volume grows, the cheapest compatible swap is **SearchApi.io**
   (same Google Flights semantics, ~$4/1k searches, calendar endpoint) or **FlightAPI.io**
   (100 free requests / 30 days) behind the existing `SerpApiFlightsProvider` protocol.
4. Treat **Amadeus** as the commercial option if the app ever needs authoritative GDS fares;
   budget for production billing, because test data is synthetic.
5. Do not adopt cached-fare APIs as live quotes; if used, label them as price snapshots.

Adding a second flight provider means a new adapter, key, price-basis mapping and currency
handling; keep the `FlightsProvider` protocol (`confirm`/`confirm_options`) so the shortlist
flow does not change.
