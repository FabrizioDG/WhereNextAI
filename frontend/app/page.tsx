import { DiscoveryPanel } from "@/components/discovery-panel";
import type { SearchDefaults } from "@/lib/types";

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

export default function HomePage() {
  const today = new Date();
  const defaults: SearchDefaults = {
    origins: "MXP, LIN, BGY",
    earliest_departure: isoDate(addDays(today, 30)),
    latest_return: isoDate(addDays(today, 75)),
    duration_min: 3,
    duration_max: 7,
    travelers: 2,
    budget: 650,
    budget_scope: "flights_and_lodging",
    max_flight_hours: 5,
    interests: "food, culture",
  };

  return (
    <main className="min-h-screen">
      <header className="border-b border-stone-800/80">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-400 text-sm font-bold text-stone-950">
              WN
            </span>
            <div>
              <p className="text-sm font-semibold tracking-wide">WhereNext AI</p>
              <p className="text-xs text-stone-500">Travel discovery, not booking</p>
            </div>
          </div>
          <p className="hidden text-xs text-stone-600 sm:block">
            Live exploration · evidence over guesses
          </p>
        </div>
      </header>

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

      <DiscoveryPanel defaults={defaults} />

      <footer className="mx-auto mt-16 max-w-6xl border-t border-stone-800/80 px-6 py-8 text-xs text-stone-600">
        <p>
          WhereNext AI · Estimates are not quotes and never include bookings. Provider calls are
          bounded per search; no background paid searches.
        </p>
      </footer>
    </main>
  );
}
