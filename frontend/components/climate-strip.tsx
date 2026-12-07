import type { MonthlyClimate } from "@/lib/types";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function comfortScore(month: MonthlyClimate): number | null {
  if (month.daily_high_c === null) {
    return null;
  }
  const temperature = Math.max(
    0,
    Math.min(100, 100 - Math.abs(month.daily_high_c - 24) * 6),
  );
  if (month.wet_day_fraction === null) {
    return temperature;
  }
  return 0.65 * temperature + 0.35 * (100 * (1 - month.wet_day_fraction));
}

export function ClimateStrip({
  months,
  travelMonth,
}: {
  months: MonthlyClimate[];
  travelMonth?: number | null;
}) {
  const scored = months.map((month) => ({ ...month, score: comfortScore(month) }));
  const best = [...scored]
    .filter((month) => month.score !== null)
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
    .slice(0, 3)
    .map((month) => month.month)
    .sort((a, b) => a - b);
  const bestLabel = best.map((month) => MONTHS[month - 1]).join(", ");

  return (
    <div className="mt-2">
      <div
        role="img"
        aria-label={`Monthly comfort by month. Best months: ${bestLabel || "unknown"}.`}
        className="flex h-8 items-end gap-[2px]"
      >
        {scored.map((month) => {
          const height = month.score === null ? 6 : Math.max(8, Math.round(month.score));
          const isBest = best.includes(month.month);
          const isTravel = travelMonth === month.month;
          return (
            <span
              key={month.month}
              title={`${MONTHS[month.month - 1]}: ${
                month.daily_high_c === null ? "no data" : `${Math.round(month.daily_high_c)}°C`
              }${
                month.wet_day_fraction === null
                  ? ""
                  : `, ${Math.round(month.wet_day_fraction * 100)}% wet`
              }`}
              style={{ height: `${height}%` }}
              className={`flex-1 rounded-sm ${
                isBest ? "bg-emerald-400/80" : "bg-stone-600/60"
              } ${isTravel ? "ring-1 ring-sky-300" : ""}`}
            />
          );
        })}
      </div>
      <p className="mt-1 text-[9px] text-stone-500">
        Best months: {bestLabel || "unknown"}
        {travelMonth ? ` · highlighted: ${MONTHS[travelMonth - 1]}` : ""}
      </p>
    </div>
  );
}
