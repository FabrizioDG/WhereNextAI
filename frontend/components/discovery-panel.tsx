"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";

import { CandidateCard } from "@/components/candidate-card";
import { SearchProgress } from "@/components/search-progress";
import { ShortlistTable } from "@/components/shortlist-table";
import { DEFAULT_WEIGHTS, WeightControls } from "@/components/weight-controls";
import {
  getHealth,
  getSearchJob,
  searchJobEventsUrl,
  startSearchJob,
} from "@/lib/api";
import { CONTINENTS, countriesForContinent, type Continent } from "@/lib/countries";
import { formatDateTime } from "@/lib/format";
import { rankCandidates } from "@/lib/scoring";
import type {
  BudgetScope,
  SearchDefaults,
  SearchProgressEvent,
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
  outside_destination_scope: "outside the selected continent/country",
  over_candidate_limit: "beyond the candidate limit",
};

const PROVIDER_LABELS: Record<string, string> = {
  serpapi_google_flights: "SerpApi",
  serpapi_google_travel_explore: "SerpApi",
  open_meteo_historical: "Open-Meteo",
  fixture: "fixture",
  tavily_search: "Tavily",
  deepseek_chat: "DeepSeek",
};

const CLIMATE_OPTIONS: { value: string; label: string; tokens: string[] }[] = [
  { value: "", label: "No preference", tokens: [] },
  { value: "mild", label: "Mild (around 21 °C)", tokens: ["mild"] },
  { value: "warm_dry", label: "Warm and dry", tokens: ["warm", "dry"] },
  { value: "hot", label: "Hot (around 32 °C)", tokens: ["hot"] },
  { value: "cool_dry", label: "Cool and dry", tokens: ["cool", "dry"] },
];

function climateKey(tokens: string[]): string {
  const key = [...tokens].sort().join(",");
  return (
    CLIMATE_OPTIONS.find((option) => [...option.tokens].sort().join(",") === key)?.value ?? ""
  );
}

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

export function DiscoveryPanel({
  defaults,
  initialRequest = null,
  initialResponse = null,
  initialSnapshot = null,
}: {
  defaults: SearchDefaults;
  initialRequest?: SearchRequest | null;
  initialResponse?: SearchResponse | null;
  initialSnapshot?: { id: number; created_at: string } | null;
}) {
  const [response, setResponse] = useState<SearchResponse | null>(initialResponse);
  const [snapshot, setSnapshot] = useState<{ id: number; created_at: string } | null>(
    initialSnapshot,
  );
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [weights, setWeights] = useState<WeightConfig>(
    initialRequest?.weight_config ?? DEFAULT_WEIGHTS,
  );
  const [budgetScope, setBudgetScope] = useState<BudgetScope>(
    initialRequest?.budget_scope ?? defaults.budget_scope,
  );
  const [includeHotels, setIncludeHotels] = useState(
    initialRequest?.include_hotels ?? false,
  );
  const [hotelsEnabled, setHotelsEnabled] = useState<boolean | null>(null);
  const [continent, setContinent] = useState<Continent | "">(
    (initialRequest?.continent as Continent | null | undefined) ?? "",
  );
  const [country, setCountry] = useState(initialRequest?.country ?? "");
  const [climatePreference, setClimatePreference] = useState(
    climateKey(initialRequest?.climate_preferences ?? []),
  );
  const [progressEvents, setProgressEvents] = useState<SearchProgressEvent[]>([]);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [connection, setConnection] = useState<"starting" | "streaming" | "reconnecting">(
    "starting",
  );
  const streamRef = useRef<EventSource | null>(null);
  const tickRef = useRef<number | null>(null);
  const startedAtRef = useRef(0);
  const finishedRef = useRef(false);

  const JOB_STORAGE_KEY = "wherenext:search-job";

  function stopStream() {
    streamRef.current?.close();
    streamRef.current = null;
    if (tickRef.current !== null) {
      window.clearInterval(tickRef.current);
      tickRef.current = null;
    }
  }

  function finishWith(result: SearchResponse) {
    if (finishedRef.current) {
      return;
    }
    finishedRef.current = true;
    stopStream();
    sessionStorage.removeItem(JOB_STORAGE_KEY);
    setResponse(result);
    setSnapshot(null);
    setPending(false);
    // A fresh result must not keep the history id in the URL, or a refresh would show the
    // old snapshot again.
    if (window.location.search.includes("history=")) {
      window.history.replaceState(null, "", "/");
    }
    // Provider counters changed even if the stream broke on the way here.
    window.dispatchEvent(new Event("wherenext:usage-changed"));
  }

  function failWith(message: string) {
    if (finishedRef.current) {
      return;
    }
    finishedRef.current = true;
    stopStream();
    sessionStorage.removeItem(JOB_STORAGE_KEY);
    setError(message);
    setPending(false);
    window.dispatchEvent(new Event("wherenext:usage-changed"));
  }

  async function verifyJob(jobId: string) {
    try {
      const state = await getSearchJob(jobId);
      if (finishedRef.current) {
        return;
      }
      if (state.status === "done" && state.result) {
        finishWith(state.result);
        return;
      }
      if (state.status === "failed") {
        failWith(state.error ?? "The search failed.");
      }
    } catch {
      // Keep waiting: EventSource reconnects on its own and the poll above is a safety net.
    }
  }

  function attachStream(jobId: string) {
    stopStream();
    finishedRef.current = false;
    startedAtRef.current = Date.now();
    setProgressEvents([]);
    setElapsedSeconds(0);
    setConnection("streaming");
    const source = new EventSource(searchJobEventsUrl(jobId));
    streamRef.current = source;
    tickRef.current = window.setInterval(() => {
      setElapsedSeconds(Math.round((Date.now() - startedAtRef.current) / 1000));
    }, 1000);

    source.addEventListener("progress", (raw) => {
      const event = JSON.parse((raw as MessageEvent<string>).data) as SearchProgressEvent;
      setProgressEvents((current) => [...current, event]);
    });
    source.addEventListener("done", (raw) => {
      const payload = JSON.parse((raw as MessageEvent<string>).data) as {
        result: SearchResponse;
      };
      finishWith(payload.result);
    });
    source.addEventListener("error", (raw) => {
      const data = (raw as MessageEvent<string>).data;
      if (data) {
        // A server-sent "error" event carries the job's own failure message.
        const payload = JSON.parse(data) as { message?: string };
        failWith(payload.message ?? "The search failed.");
        return;
      }
      // Transport hiccup: EventSource retries by itself; confirm against the API once.
      setConnection("reconnecting");
      void verifyJob(jobId);
    });
  }

  // The run continues on the server; a reload reattaches to its stream instead of losing it.
  useEffect(() => {
    if (initialResponse) {
      return;
    }
    const saved = sessionStorage.getItem(JOB_STORAGE_KEY);
    if (!saved) {
      return;
    }
    let cancelled = false;
    getSearchJob(saved)
      .then((state) => {
        if (cancelled) {
          return;
        }
        if (state.status === "done" && state.result) {
          finishWith(state.result);
        } else if (state.status === "failed") {
          failWith(state.error ?? "The search failed.");
        } else {
          setPending(true);
          attachStream(saved);
        }
      })
      .catch(() => sessionStorage.removeItem(JOB_STORAGE_KEY));
    return () => {
      cancelled = true;
    };
    // Runs once: the handlers close over the initial props by design.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => stopStream, []);

  // The server decides whether hotel estimates are enabled; a disabled server must not
  // offer a lodging budget scope that it would never fulfil.
  useEffect(() => {
    let active = true;
    getHealth()
      .then((health) => {
        if (!active) {
          return;
        }
        setHotelsEnabled(health.hotels_enabled);
        if (!health.hotels_enabled) {
          setIncludeHotels(false);
        }
      })
      .catch(() => {
        if (active) {
          setHotelsEnabled(null);
        }
      });
    return () => {
      active = false;
    };
  }, []);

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
    const climateTokens =
      CLIMATE_OPTIONS.find((option) => option.value === climatePreference)?.tokens ?? [];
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
      include_hotels: includeHotels,
      hotel_preferences: {
        min_rating: minRating ? (Number(minRating) as 3.5 | 4.0 | 4.5) : null,
        free_cancellation: formData.get("hotel_free_cancellation") === "on",
        include_vacation_rentals: formData.get("hotel_include_rentals") === "on",
      },
      max_flight_hours: Number(formData.get("max_flight_hours")),
      continent: continent || null,
      country: country || null,
      interests: String(formData.get("interests") ?? "")
        .split(",")
        .map((interest) => interest.trim())
        .filter(Boolean),
      climate_preferences: climateTokens,
      weight_config: weights,
    };

    setPending(true);
    setError(null);
    setResponse(null);
    setProgressEvents([]);
    setElapsedSeconds(0);
    setConnection("starting");
    finishedRef.current = false;
    try {
      // The endpoint returns a job id at once; progress arrives over SSE, so a slow search
      // never looks like a failed request and the browser is not stuck on one long call.
      const started = await startSearchJob(payload);
      sessionStorage.setItem(JOB_STORAGE_KEY, started.id);
      attachStream(started.id);
    } catch (err) {
      setPending(false);
      setError(err instanceof Error ? err.message : "Search failed");
      window.dispatchEvent(new Event("wherenext:usage-changed"));
    }
  }

  const isLive = response?.mode === "live";
  const sampleFlight = ranked[0]?.candidate.flight ?? null;
  const countryOptions = countriesForContinent(continent);
  const providerSummary = response
    ? Object.entries(response.meta.provider_calls_by_provider)
        .filter(([, calls]) => calls > 0)
        .map(([provider, calls]) => `${PROVIDER_LABELS[provider] ?? provider} ${calls}`)
        .join(" · ")
    : "";

  return (
    <section className="mx-auto max-w-6xl px-6">
      {snapshot ? (
        <div className="mb-5 rounded-xl border border-sky-400/25 bg-sky-400/5 px-4 py-3">
          <p className="text-sm font-medium text-sky-200">
            Reopened stored search from {formatDateTime(snapshot.created_at)}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-stone-400">
            These are the exact results you saved: fares, weather and scores are not
            refreshed, and reopening costs no provider calls. The form keeps the original
            dates, so run the search again for current prices.
          </p>
          <Link
            href="/"
            className="mt-2 inline-block text-xs font-medium text-sky-300 underline-offset-2 hover:underline"
          >
            Start a new search
          </Link>
        </div>
      ) : null}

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
          <Field
            label="SerpApi hotel quotes"
            hint={
              hotelsEnabled === false
                ? "Disabled on this server (HOTEL_ESTIMATES_ENABLED=false)."
                : "Optional quote. Without it, lodging is estimated from research when the budget includes it."
            }
          >
            <label className="mt-1.5 flex items-center gap-2 rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-300">
              <input
                type="checkbox"
                checked={includeHotels}
                onChange={(event) => setIncludeHotels(event.target.checked)}
                disabled={hotelsEnabled === false}
                className="h-3.5 w-3.5 accent-emerald-400"
              />
              Search hotel prices for the shortlist
            </label>
          </Field>
          <Field
            label="Budget covers"
            hint={
              budgetScope === "full"
                ? "Adds up to 2 Tavily searches + LLM extractions per shortlisted destination, cached 90 days."
                : budgetScope === "flights_and_lodging" && !includeHotels
                  ? "Lodging will be a research estimate; daily spending excluded."
                  : "What the cap is compared with"
            }
          >
            <select
              name="budget_scope"
              value={budgetScope}
              onChange={(event) => setBudgetScope(event.target.value as BudgetScope)}
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            >
              <option value="flights">Flights only</option>
              <option value="flights_and_lodging">Flights + lodging</option>
              <option value="full">Full trip (incl. daily spending)</option>
            </select>
          </Field>
          <Field
            label="Climate preference"
            hint="Blended into the climate score; no extra provider calls."
          >
            <select
              name="climate_preference"
              value={climatePreference}
              onChange={(event) => setClimatePreference(event.target.value)}
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            >
              {CLIMATE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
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
          <Field label="Continent" hint="Empty = search everywhere">
            <select
              name="continent"
              value={continent}
              onChange={(event) => {
                setContinent(event.target.value as Continent | "");
                setCountry("");
              }}
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            >
              <option value="">Anywhere</option>
              {CONTINENTS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Country" hint="Optional; narrows the continent">
            <select
              name="country"
              value={country}
              onChange={(event) => setCountry(event.target.value)}
              className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            >
              <option value="">Any country</option>
              {countryOptions.map((option) => (
                <option key={option.code} value={option.name}>
                  {option.name}
                </option>
              ))}
            </select>
          </Field>
          {includeHotels ? (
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
              ? `Live mode: SerpApi Google Flights + Open-Meteo, bounded per run. Fares are date-specific, not quotes.${
                  budgetScope === "full"
                    ? " Full-trip estimates add up to 6 Tavily searches + 5 LLM calls, cached 90 days."
                    : ""
                }`
              : response
                ? "Fixture mode: no provider calls, synthetic fares and cost ranges."
                : "Live or fixture mode is set by DATA_MODE on the server. A cold live search researches every candidate and can take a minute or more; repeat searches reuse the cache."}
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
          <p>{error}</p>
          <p className="mt-1 text-xs text-red-200/70">
            A run that already started keeps going on the server and is saved to History when
            it finishes.
          </p>
        </div>
      ) : null}

      {pending ? (
        <SearchProgress
          events={progressEvents}
          elapsedSeconds={elapsedSeconds}
          connection={connection}
        />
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
              {snapshot ? (
                <span className="rounded-full border border-sky-400/30 bg-sky-400/10 px-2.5 py-1 text-[11px] font-medium text-sky-300">
                  Stored snapshot
                </span>
              ) : null}
              {response.meta.discovery_mode === "flights_curated" ? (
                <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-[11px] font-medium text-amber-300">
                  Date-specific fares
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
                {response.meta.llm_calls > 0
                  ? ` Cost research: ${response.meta.tavily_calls} Tavily, ${response.meta.llm_calls} LLM calls (${response.meta.llm_tokens} tokens).`
                  : ""}
              </li>
            </ul>
          </div>
        </div>
      ) : null}
    </section>
  );
}
