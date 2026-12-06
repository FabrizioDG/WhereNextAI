import type { BudgetScope } from "@/lib/types";
import type { RankedCandidate } from "@/lib/scoring";
import { formatDate, formatDateTime, formatPrice } from "@/lib/format";

function BudgetBadge({
  verdict,
  budgetScope,
}: {
  verdict: "within" | "over" | "unknown" | null;
  budgetScope: BudgetScope;
}) {
  if (verdict === "over") {
    return (
      <span className="rounded-full border border-red-400/30 bg-red-400/10 px-2 py-0.5 text-[10px] text-red-300">
        {budgetScope === "flights" ? "Over flight budget" : "Over known budget"}
      </span>
    );
  }
  if (verdict === "within") {
    return (
      <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[10px] text-emerald-300">
        {budgetScope === "flights" ? "Within flight budget" : "Within known budget"}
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
  const totalHeader = budgetScope === "flights" ? "Flight total pp" : "Known total pp";

  return (
    <section className="mt-6 overflow-hidden rounded-2xl border border-emerald-400/20 bg-stone-900/40">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-800 px-4 py-3">
        <h3 className="text-sm font-semibold">Shortlist · known costs</h3>
        <p className="text-[10px] text-stone-500">
          Budget covers {budgetScope === "flights" ? "flights only" : "flights + one lodging unit"}
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[780px] text-left text-xs">
          <thead className="bg-stone-950/40 text-[10px] uppercase tracking-wider text-stone-600">
            <tr>
              <th className="px-4 py-2 font-medium">Destination</th>
              <th className="px-3 py-2 font-medium">Sample dates</th>
              <th className="px-3 py-2 font-medium text-right">Flight pp</th>
              <th className="px-3 py-2 font-medium text-right">Lodging pp</th>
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
                    {budgetScope === "flights" ? "—" : formatPrice(cost?.lodging)}
                    {budgetScope !== "flights" && cost?.lodging_nightly != null ? (
                      <p className="text-[10px] text-stone-600">
                        {formatPrice(cost.lodging_nightly)} / night
                      </p>
                    ) : null}
                  </td>
                  <td className="px-3 py-3 text-right font-semibold text-emerald-300">
                    {formatPrice(cost?.total_min)}
                  </td>
                  <td className="px-3 py-3 text-[10px] text-stone-500">
                    <p>flight {formatDateTime(flight?.fetched_at)}</p>
                    <p>hotel {formatDateTime(cost?.lodging_fetched_at)}</p>
                  </td>
                  <td className="px-3 py-3">
                    <BudgetBadge verdict={candidate.budget_verdict} budgetScope={budgetScope} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="border-t border-stone-800 px-4 py-2 text-[10px] leading-relaxed text-stone-600">
        {budgetScope === "flights"
          ? "Budget total = confirmed round-trip flight per person. Lodging and daily spending are excluded."
          : "Known total = confirmed flight + one accommodation unit divided by travellers. Daily spending, taxes and checked bags are excluded; this is not a verified total."}
      </p>
    </section>
  );
}
