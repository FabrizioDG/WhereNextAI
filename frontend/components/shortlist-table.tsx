import type { BudgetScope } from "@/lib/types";
import type { RankedCandidate } from "@/lib/scoring";
import { formatDate, formatDateTime, formatPrice, formatRange } from "@/lib/format";

function BudgetBadge({
  verdict,
  budgetScope,
  hasRange,
}: {
  verdict: "within" | "over" | "unknown" | null;
  budgetScope: BudgetScope;
  hasRange: boolean;
}) {
  if (verdict === "over") {
    return (
      <span className="rounded-full border border-red-400/30 bg-red-400/10 px-2 py-0.5 text-[10px] text-red-300">
        {budgetScope === "flights"
          ? "Over flight budget"
          : budgetScope === "full"
            ? "Over full-trip budget"
            : "Over known budget"}
      </span>
    );
  }
  if (verdict === "within") {
    return (
      <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[10px] text-emerald-300">
        {budgetScope === "flights"
          ? "Within flight budget"
          : budgetScope === "full"
            ? "Within full-trip budget"
            : "Within known budget"}
      </span>
    );
  }
  if (budgetScope === "full" && hasRange) {
    return (
      <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 text-[10px] text-amber-300">
        Could exceed the cap
      </span>
    );
  }
  return (
    <span className="rounded-full border border-stone-700 px-2 py-0.5 text-[10px] text-stone-500">
      Budget unknown
    </span>
  );
}

export function ShortlistTable({
  entries,
  budgetScope,
}: {
  entries: RankedCandidate[];
  budgetScope: BudgetScope;
}) {
  const totalHeader =
    budgetScope === "flights"
      ? "Flight total pp"
      : budgetScope === "full"
        ? "Full-trip estimate pp"
        : "Known total pp";
  const scopeLabel =
    budgetScope === "flights"
      ? "flights only"
      : budgetScope === "full"
        ? "the estimated full trip"
        : "flights + one lodging unit";

  return (
    <section className="mt-6 overflow-hidden rounded-2xl border border-emerald-400/20 bg-stone-900/40">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-800 px-4 py-3">
        <h3 className="text-sm font-semibold">
          Shortlist · {budgetScope === "full" ? "estimated full costs" : "known costs"}
        </h3>
        <p className="text-[10px] text-stone-500">Budget covers {scopeLabel}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[780px] text-left text-xs">
          <thead className="bg-stone-950/40 text-[10px] uppercase tracking-wider text-stone-600">
            <tr>
              <th className="px-4 py-2 font-medium">Destination</th>
              <th className="px-3 py-2 font-medium">Sample dates</th>
              <th className="px-3 py-2 font-medium text-right">Flight pp</th>
              <th className="px-3 py-2 font-medium text-right">Lodging pp</th>
              {budgetScope === "full" ? (
                <th className="px-3 py-2 font-medium text-right">Daily pp</th>
              ) : null}
              <th className="px-3 py-2 font-medium text-right">{totalHeader}</th>
              <th className="px-3 py-2 font-medium">Freshness</th>
              <th className="px-3 py-2 font-medium">Budget</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-800/80">
            {entries.map(({ candidate, score }) => {
              const cost = candidate.cost;
              const flight = candidate.flight;
              return (
                <tr key={candidate.destination.stable_id} className="align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-stone-200">{candidate.destination.name}</p>
                    <p className="text-[10px] text-stone-500">
                      {candidate.destination.country} · {candidate.destination.airport}
                      {score === null ? "" : ` · score ${Math.round(score)}`}
                    </p>
                  </td>
                  <td className="px-3 py-3 text-stone-400">
                    {flight
                      ? `${formatDate(flight.departure_date)} – ${formatDate(flight.return_date)}`
                      : "—"}
                    {cost?.nights != null ? (
                      <p className="text-[10px] text-stone-600">{cost.nights} nights</p>
                    ) : null}
                  </td>
                  <td className="px-3 py-3 text-right text-stone-300">
                    {formatPrice(cost?.flight)}
                  </td>
                  <td className="px-3 py-3 text-right text-stone-300">
                    {formatRange(cost?.lodging_min, cost?.lodging_max)}
                    {cost?.lodging_nightly_min != null ? (
                      <p className="text-[10px] text-stone-600">
                        {formatRange(cost.lodging_nightly_min, cost.lodging_nightly_max)} /
                        night
                      </p>
                    ) : null}
                    {cost?.lodging_source === "research" ? (
                      <p className="text-[10px] text-sky-300/70">research</p>
                    ) : cost?.lodging_source === "fixture" ? (
                      <p className="text-[10px] text-amber-300/70">fixture</p>
                    ) : null}
                  </td>
                  {budgetScope === "full" ? (
                    <td className="px-3 py-3 text-right text-stone-300">
                      {formatRange(cost?.daily_spending_min, cost?.daily_spending_max)}
                      <p className="text-[10px] text-stone-600">per day</p>
                    </td>
                  ) : null}
                  <td className="px-3 py-3 text-right font-semibold text-emerald-300">
                    {formatRange(cost?.total_min, cost?.total_max)}
                  </td>
                  <td className="px-3 py-3 text-[10px] text-stone-500">
                    <p>flight {formatDateTime(flight?.fetched_at)}</p>
                    <p>lodging {formatDateTime(cost?.lodging_fetched_at)}</p>
                    {cost?.daily_spending_fetched_at ? (
                      <p>costs {formatDateTime(cost.daily_spending_fetched_at)}</p>
                    ) : null}
                  </td>
                  <td className="px-3 py-3">
                    <BudgetBadge
                      verdict={candidate.budget_verdict}
                      budgetScope={budgetScope}
                      hasRange={cost?.total_min != null && cost?.total_max != null}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="border-t border-stone-800 px-4 py-2 text-[10px] leading-relaxed text-stone-600">
        {budgetScope === "flights"
          ? "Budget total = confirmed round-trip flight per person. Lodging, when shown, is for information; daily spending is excluded."
          : budgetScope === "full"
            ? "Full-trip estimate = confirmed flight + one lodging unit ÷ travellers + researched daily spending (meals, local transport, attractions). Ranges are estimates, not quotes; taxes and bags may be missing."
            : "Known total = confirmed flight + one accommodation unit divided by travellers. Daily spending, taxes and checked bags are excluded; this is not a verified total."}
      </p>
    </section>
  );
}
