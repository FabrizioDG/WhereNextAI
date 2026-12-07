"use client";

import { useEffect } from "react";

import type { BudgetScope, Candidate, ReportHighlight } from "@/lib/types";
import { formatDate, formatDateTime, formatPrice, formatRange } from "@/lib/format";

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

const CONFIDENCE_NOTE: Record<string, string> = {
  high: "high: explicit recent prices from official or statistical sources",
  medium: "medium: travel-cost sites, not official statistics",
  low: "low: a single weak source",
};

const KIND_LABEL: Record<ReportHighlight["kind"], string> = {
  activity: "Activity",
  event: "Event",
  food: "Food",
};

function Row({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string | null;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-t border-stone-800 py-2 first:border-0">
      <dt className="text-xs text-stone-500">{label}</dt>
      <dd className="text-right">
        <span className="text-sm text-stone-200">{value}</span>
        {hint ? <span className="mt-0.5 block text-[10px] text-stone-600">{hint}</span> : null}
      </dd>
    </div>
  );
}

export function DestinationDetails({
  candidate,
  budgetScope,
  onClose,
}: {
  candidate: Candidate;
  budgetScope: BudgetScope;
  onClose: () => void;
}) {
  const { destination, flight, cost, report, warnings } = candidate;
  const nights = cost?.nights ?? null;
  const samples = cost?.lodging_samples ?? [];
  const dailyMin = cost?.daily_spending_min ?? null;
  const dailyMax = cost?.daily_spending_max ?? null;
  const scopeLabel =
    budgetScope === "flights"
      ? "Flight cost / person"
      : budgetScope === "full"
        ? "Full-trip estimate / person"
        : "Known total / person";

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="destination-details-title"
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/75 p-4 sm:p-8"
      onClick={(event) => {
        // The card below also listens for clicks; a backdrop click must only close.
        event.stopPropagation();
        onClose();
      }}
    >
      <div
        className="w-full max-w-2xl rounded-2xl border border-stone-700 bg-stone-900 p-5 shadow-2xl sm:p-6"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="destination-details-title" className="text-lg font-semibold tracking-tight">
              {destination.name} · costs and researched evidence
            </h2>
            <p className="mt-0.5 text-xs text-stone-500">
              {destination.country} · {destination.airport}
              {flight ? ` · sample itinerary ${flight.departure_date} → ${flight.return_date}` : ""}
            </p>
          </div>
          <button
            type="button"
            autoFocus
            onClick={onClose}
            aria-label="Close destination details"
            className="rounded-lg border border-stone-700 px-2.5 py-1 text-sm text-stone-400 transition hover:border-stone-500 hover:text-stone-200 focus:outline-none focus:ring-2 focus:ring-emerald-400/40"
          >
            ✕
          </button>
        </div>

        {cost ? (
          <div className="mt-4 rounded-xl border border-emerald-400/20 bg-emerald-400/5 px-4 py-3">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[10px] uppercase tracking-wider text-emerald-300/80">
                {scopeLabel}
              </span>
              <span className="text-2xl font-semibold text-emerald-300">
                {budgetScope === "flights"
                  ? formatPrice(cost.total_min)
                  : formatRange(cost.total_min, cost.total_max)}
              </span>
            </div>
            <p className="mt-1 text-[10px] text-stone-500">
              Range, not a quote: lodging is Google&apos;s lowest room or rate plan; taxes,
              checked bags and fees may be missing.
            </p>
          </div>
        ) : null}

        {cost ? (
          <dl className="mt-4">
            <Row
              label="Flight, round trip per person"
              value={formatPrice(cost.flight)}
              hint={
                flight?.provider === "serpapi_google_flights"
                  ? "Google Flights, re-checked for these dates"
                  : flight?.provider === "fixture"
                    ? "Fixture fare"
                    : "Explore sample fare, not confirmed"
              }
            />
            <Row
              label={`Lodging per person${nights ? ` (${nights} nights)` : ""}`}
              value={formatRange(cost.lodging_min, cost.lodging_max)}
              hint={
                cost.lodging_nightly_min !== null
                  ? `${formatRange(cost.lodging_nightly_min, cost.lodging_nightly_max)} per night · one unit ÷ travellers · ${
                      cost.lodging_source === "research"
                        ? "researched"
                        : cost.lodging_source === "fixture"
                          ? "fixture"
                          : "Google's lowest, taxes may be excluded"
                    }`
                  : "No accommodation estimate for these dates"
              }
            />
            {budgetScope === "full" ? (
              <Row
                label="Daily spending per person"
                value={
                  dailyMin === null
                    ? "Not researched"
                    : nights === null
                      ? `${formatRange(dailyMin, dailyMax)} / day`
                      : `${formatRange(dailyMin, dailyMax)} / day × ${nights} nights = ${formatRange(
                          dailyMin * nights,
                          dailyMax === null ? null : dailyMax * nights,
                        )}`
                }
                hint="Meals, local transport and attractions; lodging is counted separately"
              />
            ) : null}
            <Row
              label="Freshness"
              value={`flight ${formatDateTime(flight?.fetched_at)}`}
              hint={`lodging ${formatDateTime(cost.lodging_fetched_at)}${
                cost.daily_spending_fetched_at
                  ? ` · daily costs ${formatDateTime(cost.daily_spending_fetched_at)}`
                  : ""
              }`}
            />
          </dl>
        ) : null}

        {samples.length > 0 ? (
          <div className="mt-3 rounded-xl border border-stone-800 bg-stone-950/40 p-4">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-400">
                Hotel properties behind this estimate
              </h3>
              <span className="text-[10px] text-stone-500">
                {cost?.lodging_quotes_count && samples.length < cost.lodging_quotes_count
                  ? `${samples.length} of ${cost.lodging_quotes_count} matching`
                  : `${samples.length} matching`}
              </span>
            </div>
            <p className="mt-1 text-[10px] leading-relaxed text-stone-500">
              Per-night range = cheapest property → median of the matching set, one unit ÷{" "}
              {cost?.occupancy ?? 1} travellers. Each figure is Google&apos;s lowest for that
              property for {nights ?? "these"} nights: usually the cheapest room or rate plan,
              and taxes or fees may be excluded. Open a property to check the live rate.
            </p>
            <ul className="mt-2 max-h-64 divide-y divide-stone-800/80 overflow-y-auto pr-1">
              {samples.map((property, index) => {
                const link = property.google_hotels_url ?? property.source_url;
                return (
                  <li
                    key={`${property.name}-${index}`}
                    className="flex items-baseline justify-between gap-3 py-1.5"
                  >
                    <div className="min-w-0">
                      {link ? (
                        <a
                          href={link}
                          target="_blank"
                          rel="noreferrer"
                          title={
                            property.google_hotels_url
                              ? "Open this property on Google Hotels with these dates"
                              : undefined
                          }
                          className="text-xs text-sky-300 underline underline-offset-2 hover:text-sky-200"
                        >
                          {property.name} ↗
                        </a>
                      ) : (
                        <span className="text-xs text-stone-300">{property.name}</span>
                      )}
                      <span className="ml-1 text-[10px] text-stone-600">
                        {[
                          property.property_type,
                          property.rating === null ? null : `${property.rating.toFixed(1)}★`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                      {property.is_cheapest ? (
                        <span className="ml-1.5 rounded bg-emerald-400/10 px-1 py-0.5 text-[9px] uppercase tracking-wide text-emerald-300">
                          cheapest
                        </span>
                      ) : null}
                      {property.is_typical ? (
                        <span className="ml-1.5 rounded bg-sky-400/10 px-1 py-0.5 text-[9px] uppercase tracking-wide text-sky-300">
                          median
                        </span>
                      ) : null}
                    </div>
                    <div className="shrink-0 text-right">
                      <span className="text-xs text-stone-200">
                        {property.nightly === null
                          ? "—"
                          : `from ${formatPrice(property.nightly)}`}{" "}
                        / night
                      </span>
                      <span className="block text-[10px] text-stone-600">
                        {formatPrice(property.total)} total
                      </span>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        ) : cost?.lodging_property ? (
          <p className="mt-2 text-[10px] leading-relaxed text-stone-500">
            Cheapest matching property: {cost.lodging_property}
            {cost.lodging_property_type ? ` (${cost.lodging_property_type})` : ""}
            {cost.lodging_source_url ? (
              <>
                {" · "}
                <a
                  href={cost.lodging_source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sky-300 underline underline-offset-2 hover:text-sky-200"
                >
                  property page ↗
                </a>
              </>
            ) : null}
            {cost.lodging_quotes_count ? (
              <>
                {" · upper end = median of "}
                {cost.lodging_quotes_count}
                {" matching properties on Google Hotels"}
              </>
            ) : null}
          </p>
        ) : null}

        {budgetScope === "full" && cost ? (
          <div className="mt-4 rounded-xl border border-stone-800 bg-stone-950/40 p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-400">
              Why this daily range
            </h3>
            {dailyMin !== null ? (
              <p className="mt-1 text-sm text-stone-200">
                {formatRange(dailyMin, dailyMax)} per person per day
              </p>
            ) : (
              <p className="mt-1 text-sm text-amber-300/80">
                Daily spending was not researched for this destination, so the total stays
                partial.
              </p>
            )}
            {cost.daily_spending_basis ? (
              <p className="mt-1 text-[11px] text-stone-500">{cost.daily_spending_basis}</p>
            ) : null}
            {cost.daily_spending_detail ? (
              <p className="mt-3 text-sm leading-relaxed text-stone-300">
                {cost.daily_spending_detail}
              </p>
            ) : dailyMin !== null ? (
              <p className="mt-3 text-xs leading-relaxed text-stone-500">
                No explanation was stored with this estimate. The range comes from the sources
                below; running the search again re-reads them.
              </p>
            ) : null}
            {cost.research_confidence ? (
              <p className="mt-3 text-[10px] text-stone-500">
                Confidence: {CONFIDENCE_NOTE[cost.research_confidence] ?? cost.research_confidence}
              </p>
            ) : null}
          </div>
        ) : null}

        {report ? (
          <div className="mt-4 rounded-xl border border-stone-800 bg-stone-950/40 p-4">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-400">
                Activities, events and food from the sources
              </h3>
              <span className="text-[10px] text-stone-500">
                researched {formatDateTime(report.fetched_at)}
              </span>
            </div>
            <p className="mt-1 text-[10px] leading-relaxed text-stone-500">
              Extracted from web snippets for {report.month}/{report.travel_year}. Dated events
              outside your travel window are filtered out. Titles link to the snippet they came
              from; check the source before planning around them.
            </p>
            {report.partial ? (
              <p className="mt-2 rounded border border-amber-400/20 bg-amber-400/5 px-2 py-1 text-[10px] text-amber-300/90">
                Partial research: at least one mandatory cost is missing, so this destination is
                ranked provisionally.
              </p>
            ) : null}

            {report.interest_fit.length > 0 ? (
              <ul className="mt-3 divide-y divide-stone-800/80">
                {report.interest_fit.map((fit) => (
                  <li key={fit.interest} className="flex items-start justify-between gap-3 py-2">
                    <div className="min-w-0">
                      <p className="text-xs text-stone-200">{fit.interest}</p>
                      {fit.rationale ? (
                        <p className="mt-0.5 text-[10px] leading-relaxed text-stone-500">
                          {fit.rationale}
                        </p>
                      ) : null}
                    </div>
                    <span className="shrink-0 rounded bg-emerald-400/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
                      {fit.score === null ? "no evidence" : `${Math.round(fit.score)}/100`}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-[11px] text-stone-500">
                No researched interest evidence for this destination; its interests score uses
                the curated airport profile instead.
              </p>
            )}

            {report.highlights.length > 0 ? (
              <ul className="mt-3 space-y-2 border-t border-stone-800 pt-3">
                {report.highlights.map((highlight, index) => (
                  <li key={`${highlight.title}-${index}`}>
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                      <span className="rounded bg-stone-800 px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-stone-400">
                        {KIND_LABEL[highlight.kind]}
                      </span>
                      {highlight.source_url ? (
                        <a
                          href={highlight.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs text-sky-300 underline underline-offset-2 hover:text-sky-200"
                        >
                          {highlight.title} ↗
                        </a>
                      ) : (
                        <span className="text-xs text-stone-200">{highlight.title}</span>
                      )}
                      {highlight.event_date ? (
                        <span className="font-mono text-[10px] text-stone-500">
                          {formatDate(highlight.event_date)}
                        </span>
                      ) : null}
                    </div>
                    {highlight.summary ? (
                      <p className="mt-0.5 text-[10px] leading-relaxed text-stone-500">
                        {highlight.summary}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}

            {report.sources.length > 0 ? (
              <div className="mt-3 border-t border-stone-800 pt-2">
                <p className="text-[10px] uppercase tracking-wider text-stone-500">
                  Research sources ({report.sources.length})
                </p>
                <ul className="mt-1.5 space-y-1">
                  {report.sources.map((source) => (
                    <li key={source.url} className="text-[11px] leading-snug">
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sky-300 underline underline-offset-2 hover:text-sky-200"
                      >
                        {source.title ?? hostOf(source.url)}
                      </a>
                      <span className="text-stone-600"> · {hostOf(source.url)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}

        {cost && cost.daily_spending_sources.length > 0 ? (
          <div className="mt-3">
            <p className="text-[10px] uppercase tracking-wider text-stone-500">
              Cost sources ({cost.daily_spending_sources.length})
            </p>
            <ul className="mt-1.5 space-y-1">
              {cost.daily_spending_sources.map((source) => (
                <li key={source.url} className="text-[11px] leading-snug">
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sky-300 underline underline-offset-2 hover:text-sky-200"
                  >
                    {source.title ?? hostOf(source.url)}
                  </a>
                  <span className="text-stone-600"> · {hostOf(source.url)}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {cost && cost.assumptions.length > 0 ? (
          <div className="mt-4">
            <h3 className="text-[10px] uppercase tracking-wider text-stone-500">Assumptions</h3>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-stone-500">
              {cost.assumptions.map((assumption) => (
                <li key={assumption}>{assumption}</li>
              ))}
            </ul>
          </div>
        ) : null}

        {warnings.length > 0 ? (
          <div className="mt-4">
            <h3 className="text-[10px] uppercase tracking-wider text-stone-500">Caveats</h3>
            <ul className="mt-1.5 space-y-1 text-[11px] leading-relaxed text-amber-300/80">
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <p className="mt-4 border-t border-stone-800 pt-3 text-[10px] leading-relaxed text-stone-600">
          WhereNext AI estimates; it does not book. Costs and highlights are parsed from web
          search snippets by an LLM and converted with ECB rates, so they can be wide, stale or
          wrong.
        </p>
      </div>
    </div>
  );
}
