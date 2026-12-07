import { redirect } from "next/navigation";

import { DiscoveryPanel } from "@/components/discovery-panel";
import { fetchHistoryDetail } from "@/lib/server-api";
import type { HistoryDetail, SearchDefaults, SearchRequest } from "@/lib/types";

// Default dates are relative to the request, not the build.
export const dynamic = "force-dynamic";

function isoDate(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addDays(date: Date, days: number): Date {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

function defaultsFromRequest(request: SearchRequest): SearchDefaults {
  return {
    origins: request.origin_airports.join(", "),
    earliest_departure: request.earliest_departure,
    latest_return: request.latest_return,
    duration_min: request.duration_min,
    duration_max: request.duration_max,
    travelers: request.travelers,
    budget: request.budget_per_person_eur,
    budget_scope: request.budget_scope,
    max_flight_hours: request.max_flight_hours,
    interests: request.interests.join(", "),
  };
}

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const rawHistory = params.history;
  const historyId = typeof rawHistory === "string" ? Number(rawHistory) : Number.NaN;

  let snapshot: HistoryDetail | null = null;
  if (Number.isInteger(historyId) && historyId > 0) {
    const result = await fetchHistoryDetail(historyId);
    if (result === "unauthorized") {
      redirect("/login");
    }
    if (result === "missing") {
      redirect("/history");
    }
    snapshot = result;
  }

  const today = new Date();
  const defaults: SearchDefaults = snapshot
    ? defaultsFromRequest(snapshot.request)
    : {
        origins: "MXP, LIN, BGY",
        earliest_departure: isoDate(addDays(today, 30)),
        latest_return: isoDate(addDays(today, 75)),
        duration_min: 3,
        duration_max: 7,
        travelers: 2,
        budget: 650,
        budget_scope: "flights",
        max_flight_hours: 5,
        interests: "food, culture",
      };

  return (
    <main className="min-h-screen">
      <section className="mx-auto max-w-6xl px-6 pb-8 pt-12">
        <p className="text-xs font-medium uppercase tracking-[0.25em] text-emerald-400">
          From your airport, outward
        </p>
        <h1 className="mt-3 max-w-3xl text-4xl font-semibold tracking-tight sm:text-5xl">
          Find where next, not just when.
        </h1>
        <p className="mt-4 max-w-2xl text-base text-stone-400">
          Flexible dates, a budget and a few interests. WhereNext suggests destinations from
          travel and climate data, scores them against your priorities, and tells you what is
          known, estimated or still missing.
        </p>
      </section>

      <DiscoveryPanel
        key={snapshot ? `history-${snapshot.id}` : "new-search"}
        defaults={defaults}
        initialRequest={snapshot?.request ?? null}
        initialResponse={snapshot?.response ?? null}
        initialSnapshot={
          snapshot ? { id: snapshot.id, created_at: snapshot.created_at } : null
        }
      />

      <footer className="mx-auto mt-16 max-w-6xl border-t border-stone-800/80 px-6 py-8 text-xs text-stone-600">
        <p>
          WhereNext AI · Estimates are not quotes and never include bookings. Provider calls are
          bounded per search; no background paid searches.
        </p>
      </footer>
    </main>
  );
}
