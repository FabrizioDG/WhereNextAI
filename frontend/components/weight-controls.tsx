"use client";

import type { WeightConfig } from "@/lib/types";

const LABELS: Array<{ key: keyof WeightConfig; label: string; note?: string }> = [
  { key: "budget", label: "Budget", note: "researched total vs your budget" },
  { key: "climate", label: "Climate", note: "comfort heuristic" },
  { key: "interests", label: "Interests", note: "researched evidence, curated fallback" },
  { key: "logistics", label: "Logistics", note: "flight time and stops" },
  { key: "context", label: "Context", note: "needs research (P3)" },
];

export const DEFAULT_WEIGHTS: WeightConfig = {
  budget: 0.35,
  climate: 0.25,
  interests: 0.2,
  logistics: 0.1,
  context: 0.1,
};

export function WeightControls({
  weights,
  onChange,
}: {
  weights: WeightConfig;
  onChange: (weights: WeightConfig) => void;
}) {
  return (
    <aside className="rounded-2xl border border-stone-800 bg-stone-900/40 p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Ranking weights</h2>
        <button
          type="button"
          onClick={() => onChange(DEFAULT_WEIGHTS)}
          className="text-[11px] text-stone-500 underline-offset-2 hover:text-stone-300 hover:underline"
        >
          Reset
        </button>
      </div>
      <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
        Recomputed in your browser. No extra API calls.
      </p>

      <div className="mt-4 space-y-4">
        {LABELS.map(({ key, label, note }) => {
          const disabled = key === "context";
          return (
            <div key={key}>
              <div className="flex items-baseline justify-between gap-2">
                <span
                  className={`text-xs font-medium ${disabled ? "text-stone-600" : "text-stone-300"}`}
                >
                  {label}
                </span>
                <span className="font-mono text-[11px] text-stone-500">
                  {Math.round(weights[key] * 100)}%
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={weights[key]}
                disabled={disabled}
                onChange={(event) =>
                  onChange({ ...weights, [key]: Number(event.target.value) })
                }
                className="mt-1.5 w-full accent-emerald-400 disabled:opacity-30"
                aria-label={`${label} weight`}
              />
              {note ? <p className="text-[10px] text-stone-600">{note}</p> : null}
            </div>
          );
        })}
      </div>

      <p className="mt-4 border-t border-stone-800 pt-3 text-[10px] leading-relaxed text-stone-600">
        Missing components are excluded and the remaining weights are renormalized. Budget only
        appears when the researched total is known (it needs a flight fare plus lodging and, in
        the full scope, daily spending); context stays disabled until research evidence feeds it.
      </p>
    </aside>
  );
}
