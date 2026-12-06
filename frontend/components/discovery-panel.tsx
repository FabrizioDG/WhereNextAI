"use client";

import dynamic from "next/dynamic";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import { CandidateCard } from "@/components/candidate-card";
import { ShortlistTable } from "@/components/shortlist-table";
import { DEFAULT_WEIGHTS, WeightControls } from "@/components/weight-controls";
import { searchDestinations } from "@/lib/api";
import { rankCandidates } from "@/lib/scoring";
import type {
  BudgetScope,
  SearchDefaults,
  SearchRequest,
  SearchResponse,
  WeightConfig,
} from "@/lib/types";

const DestinationMap = dynamic(
  () => import("@/components/destination-map").then((module) => module.DestinationMap),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[320px] items-center justify-center text-xs text-stone-600">
        Loading map…
      </div>
    ),
  },
);

const FILTER_LABELS: Record<string, string> = {
  max_flight_duration: "over the max flight time",
  outside_date_window: "outside the date window",
  outside_duration: "outside the trip length",
  over_budget_flights: "over the flight budget",
  over_candidate_limit: "beyond the candidate limit",
};

const PROVIDER_LABELS: Record<string, string> = {
  serpapi_google_travel_explore: "SerpApi",
  open_meteo_historical: "Open-Meteo",
  fixture: "fixture",
};

function Field({
  label,
  hint,
  className,
  children,
}: {
  label: string;
  hint?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={`block ${className ?? ""}`}>
      <span className="text-xs font-medium uppercase tracking-wider text-stone-500">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-[11px] text-stone-600">{hint}</span> : null}
    </label>
  );
}

export function DiscoveryPanel({ defaults }: { defaults: SearchDefaults }) {
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [weights, setWeights] = useState<WeightConfig>(DEFAULT_WEIGHTS);
  const [budgetScope, setBudgetScope] = useState<BudgetScope>(defaults.budget_scope);

  const ranked = useMemo(
    () => (response ? rankCandidates(response.candidates, weights) : []),
    [response, weights],
  );
  const shortlisted = useMemo(
    () => ranked.filter((entry) => entry.candidate.shortlisted),
    [ranked],
  );

  const mapPoints = useMemo(
    () =>
      ranked.map(({ candidate, score }) => ({
        id: candidate.destination.stable_id,
        name: candidate.destination.name,
        country: candidate.destination.country,
        lat: candidate.destination.lat,
        lon: candidate.destination.lon,
        price: candidate.flight?.price ?? null,
        score,
      })),
    [ranked],
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const minRating = String(formData.get("hotel_min_rating") ?? "");
    const payload: SearchRequest = {
      origin_airports: String(formData.get("origins") ?? "")
        .split(",")
        .map((code) => code.trim())
        .filter(Boolean),
      earliest_departure: String(formData.get("earliest_departure") ?? ""),
      latest_return: String(formData.get("latest_return") ?? ""),
      duration_min: Number(formData.get("duration_min")),
      duration_max: Number(formData.get("duration_max")),
      travelers: Number(formData.get("travelers")),
      budget_per_person_eur: Number(formData.get("budget")),
      budget_scope: budgetScope,
      hotel_preferences: {
        min_rating: minRating ? (Number(minRating) as 3.5 | 4.0 | 4.5) : null,
        free_cancellation: formData.get("hotel_free_cancellation") === "on",
        include_vacation_rentals: formData.get("hotel_include_rentals") === "on",
      },
      max_flight_hours: Number(formData.get("max_flight_hours")),
      interests: String(formData.get("interests") ?? "")
        .split(",")
        .map((interest) => interest.trim())
        .filter(Boolean),
      climate_preferences: [],
      weight_config: weights,
    };

    setPending(true);
    setError(null);
    try {
      setResponse(await searchDestinations(payload));
    } catch (err) {
      setResponse(null);
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setPending(false);
    }
  }

  const isLive = response?.mode === "live";
  const sampleFlight = ranked[0]?.candidate.flight ?? null;
  const providerSummary = response
    ? Object.entries(response.meta.provider_calls_by_provider)
        .filter(([, calls]) => calls > 0)
        .map(([provider, calls]) => `${PROVIDER_LABELS[provider] ?? provider} ${calls}`)
        .join(" · ")
    : "";

  return (
    <section className="mx-auto max-w-6xl px-6">
      <form
        onSubmit={handleSubmit}
        className="rounded-2xl border border-stone-800 bg-stone-900/50 p-5 shadow-2xl shadow-black/20 sm:p-6"
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field
            label="Departure airports"
            hint="IATA codes, comma separated"
            className="lg:col-span-2"
          >
            <input
              name="origins"
              defaultValue={defaults.origins}
              required
              autoComplete="off"
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Earliest departure" hint="Live discovery covers about the next 6 months">
            <input
              type="date"
              name="earliest_departure"
              defaultValue={defaults.earliest_departure}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Latest return">
            <input
              type="date"
              name="latest_return"
              defaultValue={defaults.latest_return}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Min nights">
            <input
              type="number"
              name="duration_min"
              defaultValue={defaults.duration_min}
              min={1}
              max={60}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Max nights">
            <input
              type="number"
              name="duration_max"
              defaultValue={defaults.duration_max}
              min={1}
              max={60}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Travellers">
            <input
              type="number"
              name="travelers"
              defaultValue={defaults.travelers}
              min={1}
              max={20}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Budget / person (EUR)">
            <input
              type="number"
              name="budget"
              defaultValue={defaults.budget}
              min={50}
              step={50}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Max flight hours">
            <input
              type="number"
              name="max_flight_hours"
              defaultValue={defaults.max_flight_hours}
              min={0.5}
              max={24}
              step={0.5}
              required
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          <Field label="Budget covers" hint="What the cap is compared with">
            <select
              name="budget_scope"
              value={budgetScope}
              onChange={(event) => setBudgetScope(event.target.value as BudgetScope)}
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            >
              <option value="flights_and_lodging">Flights + lodging</option>
              <option value="flights">Flights only</option>
            </select>
          </Field>
          <Field label="Interests" hint="Comma separated" className="lg:col-span-2">
            <input
              name="interests"
              defaultValue={defaults.interests}
              autoComplete="off"
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </Field>
          {budgetScope === "flights_and_lodging" ? (
            <>
              <Field label="Hotel min rating" hint="Only Google Hotels-supported thresholds">
                <select
                  name="hotel_min_rating"
                  defaultValue=""
                  className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
                >
                  <option value="">Any rating</option>
                  <option value="3.5">3.5+</option>
                  <option value="4">4.0+</option>
                  <option value="4.5">4.5+</option>
                </select>
              </Field>
              <div className="sm:col-span-2 lg:col-span-3">
                <span className="text-xs font-medium uppercase tracking-wider text-stone-500">
                  Hotel requirements
                </span>
                <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-2">
                  <label className="flex items-center gap-2 text-xs text-stone-400">
                    <input
                      type="checkbox"
                      name="hotel_free_cancellation"
                      className="h-3.5 w-3.5 accent-emerald-400"
                    />
                    Free cancellation
                  </label>
                  <label className="flex items-center gap-2 text-xs text-stone-400">
                    <input
                      type="checkbox"
                      name="hotel_include_rentals"
                      className="h-3.5 w-3.5 accent-emerald-400"
                    />
                    Include vacation rentals
                  </label>
                  <span className="text-[10px] text-stone-600">
                    Hotels only by default; these filters are sent to Google Hotels.
                  </span>
                </div>
              </div>
            </>
          ) : null}
        </div>

        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs leading-relaxed text-stone-600">
            {isLive
              ? "Live mode: SerpApi Explore + Open-Meteo, bounded per run. Fares are indicative, not quotes."
              : response
                ? "Fixture mode: no provider calls, synthetic fares."
                : "Live or fixture mode is set by DATA_MODE on the server. Live mode can take ~20 seconds."}
          </p>
          <button
            type="submit"
            disabled={pending}
            className="inline-flex items-center justify-center rounded-lg bg-emerald-400 px-5 py-2.5 text-sm font-semibold text-stone-950 transition hover:bg-emerald-300 focus:outline-none focus:ring-2 focus:ring-emerald-400/50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {pending ? "Searching…" : "Discover destinations"}
          </button>
        </div>
      </form>

      {error ? (
        <div
          role="alert"
          className="mt-6 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300"
        >
          {error}
        </div>
      ) : null}

      {!response && !error && !pending ? (
        <p className="mt-6 text-sm text-stone-600">
          Run a search to discover candidates. Fixture mode needs no keys; live mode uses your
          SerpApi and Open-Meteo access.
        </p>
      ) : null}

      {response ? (
        <div className="mt-10">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <h2 className="text-xl font-semibold tracking-tight">
                Destinations <span className="text-stone-500">({ranked.length})</span>
              </h2>
              {shortlisted.length > 0 ? (
                <span className="text-xs text-stone-500">
                  {shortlisted.length} shortlisted
                </span>
              ) : null}
              <span
                className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                  isLive
                    ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                    : "border-amber-400/30 bg-amber-400/10 text-amber-300"
                }`}
              >
                {isLive ? "Live data" : "Fixture data"}
              </span>
              {response.meta.discovery_mode === "flights_curated" ? (
                <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-[11px] font-medium text-amber-300">
                  Flights fallback
                </span>
              ) : null}
            </div>
            <p className="text-xs text-stone-500">
              {sampleFlight
                ? `Sample itinerary ${sampleFlight.departure_date} → ${sampleFlight.return_date}`
                : "No itineraries yet"}
            </p>
          </div>

          {ranked.length === 0 ? (
            <div className="mt-4 rounded-xl border border-amber-400/20 bg-amber-400/5 px-4 py-5 text-sm leading-relaxed">
              <p className="font-medium text-amber-200">No destinations returned</p>
              <p className="mt-1 text-stone-400">
                {response.meta.no_results_reason ??
                  "No destinations match these constraints. Widen the date window, flight time or trip length."}
              </p>
            </div>
          ) : (
            <>
              <div className="mt-5 overflow-hidden rounded-2xl border border-stone-800 bg-stone-900/40">
                <div className="h-[340px]">
                  <DestinationMap points={mapPoints} />
                </div>
                <p className="border-t border-stone-800 px-4 py-2 text-[10px] text-stone-600">
                  Basemap: MapLibre demo tiles (Natural Earth). Markers show ranked candidates,
                  not booking availability.
                </p>
              </div>

              {shortlisted.length > 0 ? (
                <ShortlistTable
                  entries={shortlisted}
                  budgetScope={response.meta.budget_scope}
                />
              ) : null}

              <div className="mt-6 grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
                <WeightControls weights={weights} onChange={setWeights} />
                <div className="grid gap-4 sm:grid-cols-2">
                  {ranked.map((entry) => (
                    <CandidateCard
                      key={entry.candidate.destination.stable_id}
                      entry={entry}
                      mode={response.mode}
                      budgetScope={response.meta.budget_scope}
                    />
                  ))}
                </div>
              </div>
            </>
          )}
          <div className="mt-6 rounded-xl border border-stone-800 bg-stone-900/40 p-4 text-xs leading-relaxed text-stone-500">
            <p className="font-medium uppercase tracking-wider text-stone-400">
              What this does not tell you
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-4">
              {response.meta.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
              {Object.entries(response.meta.filtered)
                .filter(([, count]) => count > 0)
                .map(([reason, count]) => (
                  <li key={reason}>
                    {count} filtered out: {FILTER_LABELS[reason] ?? reason}
                  </li>
                ))}
              <li>
                {isLive ? (
                  response.meta.provider_calls > 0 ? (
                    <>
                      {response.meta.provider_calls} provider calls
                      {providerSummary ? ` (${providerSummary})` : ""}.
                    </>
                  ) : (
                    <>No new provider calls: results served from the persistent SQLite cache.</>
                  )
                ) : (
                  <>Fixture mode: no provider calls.</>
                )}
                {response.meta.serpapi_monthly_used !== null
                  ? ` SerpApi searches this month: ${response.meta.serpapi_monthly_used}.`
                  : ""}
              </li>
            </ul>
          </div>
        </div>
      ) : null}
    </section>
  );
}
