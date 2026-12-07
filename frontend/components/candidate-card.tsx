"use client";

import { useState, type MouseEvent } from "react";

import { ClimateStrip } from "@/components/climate-strip";
import { DestinationDetails } from "@/components/destination-details";
import type { BudgetScope, ClimateSummary } from "@/lib/types";
import type { RankedCandidate } from "@/lib/scoring";
import { formatDate, formatDateTime, formatPrice, formatRange } from "@/lib/format";

function formatDuration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest === 0 ? `${hours}h` : `${hours}h ${String(rest).padStart(2, "0")}m`;
}

function formatStops(stops: number): string {
  if (stops === 0) {
    return "direct";
  }
  return stops === 1 ? "1 stop" : `${stops} stops`;
}

function formatClimate(climate: ClimateSummary | null): { main: string; detail: string } {
  if (!climate || climate.daily_high_c === null) {
    return { main: "Climate unavailable", detail: "No historical sample" };
  }
  const wet =
    climate.wet_day_fraction === null
      ? "wet days unknown"
      : `${Math.round(climate.wet_day_fraction * 100)}% wet days`;
  return {
    main: `${Math.round(climate.daily_high_c)}° / ${
      climate.daily_low_c === null ? "?" : Math.round(climate.daily_low_c)
    }°C`,
    detail: `${wet} · ${climate.period}`,
  };
}

function ScoreBadge({ score, coverage }: { score: number | null; coverage: number }) {
  return (
    <div className="rounded-xl border border-emerald-400/20 bg-emerald-400/5 px-2.5 py-1.5 text-right">
      <p className="text-lg font-semibold leading-none text-emerald-300">
        {score === null ? "—" : Math.round(score)}
      </p>
      <p className="mt-1 text-[9px] uppercase tracking-wider text-stone-500">
        score · {Math.round(coverage * 100)}% data
      </p>
    </div>
  );
}

export function CandidateCard({
  entry,
  mode,
  budgetScope,
}: {
  entry: RankedCandidate;
  mode: "fixture" | "live";
  budgetScope: BudgetScope;
}) {
  const { candidate, score, coverage } = entry;
  const { destination, flight, climate, warnings, component_scores, cost, report } = candidate;
  const climateView = formatClimate(climate);
  const [detailsOpen, setDetailsOpen] = useState(false);

  // Nested links and buttons keep their own behaviour; anywhere else opens the breakdown.
  function openDetails(event: MouseEvent<HTMLElement>) {
    if ((event.target as HTMLElement).closest("a, button")) {
      return;
    }
    setDetailsOpen(true);
  }

  return (
    <article
      onClick={openDetails}
      className="flex h-full cursor-pointer flex-col rounded-2xl border border-stone-800 bg-stone-900/40 p-5 transition-colors hover:border-stone-700"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate text-lg font-semibold tracking-tight">{destination.name}</h3>
          <p className="mt-0.5 text-sm text-stone-500">
            {destination.country} · <span className="font-mono text-xs">{destination.airport}</span>
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          {candidate.shortlisted ? (
            <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[9px] font-medium uppercase tracking-wider text-emerald-300">
              Shortlist
            </span>
          ) : null}
          {candidate.provisional ? (
            <span
              title="Research for this destination is missing or partial: its costs and interests may be incomplete."
              className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 text-[9px] font-medium uppercase tracking-wider text-amber-300"
            >
              Provisional
            </span>
          ) : null}
          <ScoreBadge score={score} coverage={coverage} />
        </div>
      </div>

      <ul className="mt-3 flex flex-wrap gap-1.5">
        {destination.interests.slice(0, 3).map((interest) => (
          <li
            key={interest}
            className="rounded-full bg-stone-800/70 px-2.5 py-1 text-[11px] text-stone-400"
          >
            {interest}
          </li>
        ))}
        {destination.interests.length === 0 ? (
          <li className="text-[11px] text-stone-600">No interest profile</li>
        ) : null}
      </ul>

      <div className="mt-4 grid grid-cols-2 gap-2">
        <div className="rounded-lg bg-stone-950/60 p-2.5">
          <p className="text-[9px] uppercase tracking-wider text-stone-600">Climate</p>
          <p className="mt-1 text-sm text-stone-200">{climateView.main}</p>
          <p className="mt-0.5 text-[10px] leading-snug text-stone-500">{climateView.detail}</p>
          {candidate.monthly_climate && candidate.monthly_climate.length === 12 ? (
            <ClimateStrip
              months={candidate.monthly_climate}
              travelMonth={flight ? Number(flight.departure_date.slice(5, 7)) : null}
            />
          ) : null}
          <a
            href="https://open-meteo.com/"
            target="_blank"
            rel="noreferrer"
            className="mt-0.5 inline-block text-[9px] text-stone-600 underline underline-offset-2 hover:text-stone-400"
          >
            Weather data by Open-Meteo.com
          </a>
        </div>
        <div className="rounded-lg bg-stone-950/60 p-2.5">
          <p className="text-[9px] uppercase tracking-wider text-stone-600">Flight</p>
          <p className="mt-1 text-sm text-stone-200">
            {flight ? `${formatDuration(flight.duration_minutes)} · ${formatStops(flight.stops)}` : "Unavailable"}
          </p>
          <p className="mt-0.5 text-[10px] leading-snug text-stone-500">
            {flight
              ? `${formatDate(flight.departure_date)} – ${formatDate(flight.return_date)}`
              : "No itinerary data"}
          </p>
        </div>
      </div>

      {candidate.alternative_flight ? (
        <div className="mt-2 rounded-lg border border-stone-800 bg-stone-950/50 px-3 py-2 text-[10px] leading-relaxed text-stone-400">
          <span className="font-medium text-stone-300">
            {candidate.alternative_flight.stops === 0 ? "Direct option" : "Fewer-stops option"}:
          </span>{" "}
          {formatPrice(candidate.alternative_flight.price)} pp ·{" "}
          {formatDuration(candidate.alternative_flight.duration_minutes)} ·{" "}
          {formatStops(candidate.alternative_flight.stops)}
        </div>
      ) : null}

      {cost ? (
        <div className="mt-3 rounded-lg border border-emerald-400/20 bg-emerald-400/5 p-3">
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-[9px] uppercase tracking-wider text-emerald-300/80">
              {budgetScope === "flights"
                ? "Flight cost / person"
                : budgetScope === "full"
                  ? "Full-trip estimate / person"
                  : "Known total / person"}
            </span>
            <span className="text-base font-semibold text-emerald-300">
              {budgetScope === "flights"
                ? formatPrice(cost.total_min)
                : formatRange(cost.total_min, cost.total_max)}
            </span>
          </div>
          <p className="mt-1 text-[10px] leading-relaxed text-stone-500">
            flight {formatPrice(cost.flight)}
            {cost.lodging_min !== null
              ? ` + ${cost.nights ?? "?"} nights lodging ${formatRange(
                  cost.lodging_min,
                  cost.lodging_max,
                )} pp${
                  cost.lodging_source === "research"
                    ? " (research)"
                    : cost.lodging_source === "fixture"
                      ? " (fixture)"
                      : ""
                }${budgetScope === "flights" ? " (not in budget)" : ""}`
              : budgetScope === "flights"
                ? " · lodging not included"
                : " + lodging unavailable"}
            {budgetScope === "full" && cost.daily_spending_min !== null
              ? ` + ${formatRange(
                  cost.daily_spending_min,
                  cost.daily_spending_max,
                )}/day pp`
              : ""}
          </p>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-[10px] text-stone-600">
              {budgetScope === "flights"
                ? "daily spending also excluded"
                : budgetScope === "full"
                  ? "range, not a quote · taxes and bags may be missing"
                  : "daily spending, taxes, bags excluded"}
            </span>
            {candidate.budget_verdict === "over" ? (
              <span className="rounded-full border border-red-400/30 bg-red-400/10 px-2 py-0.5 text-[9px] text-red-300">
                {budgetScope === "flights"
                  ? "Over flight budget"
                  : budgetScope === "full"
                    ? "Over full-trip budget"
                    : "Over known budget"}
              </span>
            ) : candidate.budget_verdict === "within" ? (
              <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[9px] text-emerald-300">
                {budgetScope === "flights"
                  ? "Within flight budget"
                  : budgetScope === "full"
                    ? "Within full-trip budget"
                    : "Within known budget"}
              </span>
            ) : budgetScope === "full" && cost.total_min !== null ? (
              <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 text-[9px] text-amber-300">
                Could exceed the cap
              </span>
            ) : (
              <span className="rounded-full border border-stone-700 px-2 py-0.5 text-[9px] text-stone-500">
                Budget unknown
              </span>
            )}
          </div>
          {budgetScope === "full" && cost.daily_spending_basis ? (
            <p className="mt-1 text-[9px] leading-relaxed text-stone-600">
              {cost.daily_spending_basis}
            </p>
          ) : null}
          {budgetScope === "full" && cost.daily_spending_sources.length > 0 ? (
            <p className="mt-1 flex flex-wrap items-center gap-x-2 text-[9px] text-stone-600">
              <span>
                research · confidence {cost.research_confidence ?? "—"} ·{" "}
                {cost.daily_spending_sources.length} source
                {cost.daily_spending_sources.length === 1 ? "" : "s"}
              </span>
              <a
                href={cost.daily_spending_sources[0].url}
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2 hover:text-stone-400"
              >
                cost source ↗
              </a>
            </p>
          ) : null}
          <p className="mt-1 text-[9px] text-stone-600">
            flight checked {formatDateTime(flight?.fetched_at)} · lodging checked{" "}
            {formatDateTime(cost.lodging_fetched_at)}
            {cost.daily_spending_fetched_at
              ? ` · daily researched ${formatDateTime(cost.daily_spending_fetched_at)}`
              : ""}
          </p>
        </div>
      ) : null}

      {cost || report ? (
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            setDetailsOpen(true);
          }}
          className="mt-2 self-start rounded-md border border-stone-700 px-2 py-1 text-[10px] text-stone-300 transition hover:border-emerald-400/40 hover:text-emerald-200 focus:outline-none focus:ring-2 focus:ring-emerald-400/40"
        >
          {budgetScope === "full" && cost?.daily_spending_detail
            ? "Why this daily range? →"
            : report
              ? "Destination details →"
              : "Cost breakdown →"}
        </button>
      ) : null}

      <div className="mt-auto pt-4">
        <div className="flex items-end justify-between gap-3 border-t border-stone-800 pt-3">
          <div>
            <p className="text-[10px] uppercase tracking-wider text-stone-600">
              {mode === "live" ? "Fare per person" : "Fixture fare"}
            </p>
            <p className="text-[10px] text-stone-600">
              {flight?.price_basis === "round_trip_per_person"
                ? "Round trip · per person"
                : "Basis unknown"}
            </p>
            <p className="mt-0.5 text-[10px] text-stone-600">
              {flight?.provider === "serpapi_google_flights"
                ? "Google Flights · re-checked"
                : flight?.provider === "fixture"
                  ? "Fixture estimate"
                  : "Explore sample"}
            </p>
            {flight?.source_url ? (
              <a
                href={flight.source_url}
                target="_blank"
                rel="noreferrer"
                className="mt-1 inline-block text-[10px] text-stone-500 underline underline-offset-2 hover:text-stone-300"
              >
                {flight.provider === "serpapi_google_flights" ? "Flights source ↗" : "Explore itinerary ↗"}
              </a>
            ) : null}
          </div>
          <p className="text-xl font-semibold text-emerald-300">
            {flight?.price === null || flight?.price === undefined
              ? "Unavailable"
              : formatPrice(flight.price)}
          </p>
        </div>

        {component_scores ? (
          <div className="mt-2 flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] uppercase tracking-wider text-stone-600">
            {Object.entries(component_scores).map(([name, value]) => (
              <span key={name}>
                {name} {Math.round(value)}
              </span>
            ))}
          </div>
        ) : null}

        {warnings.map((warning) => (
          <p key={warning} className="mt-2 text-[11px] leading-relaxed text-amber-300/80">
            {warning}
          </p>
        ))}
      </div>

      {detailsOpen && (cost || report) ? (
        <DestinationDetails
          candidate={candidate}
          budgetScope={budgetScope}
          onClose={() => setDetailsOpen(false)}
        />
      ) : null}
    </article>
  );
}
