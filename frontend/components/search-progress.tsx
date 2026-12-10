"use client";

import type { SearchProgressEvent } from "@/lib/types";

const STAGES = [
  { key: "discovery", label: "Discovery", hint: "Real fares for flexible dates" },
  { key: "climate", label: "Climate", hint: "Historical averages per city" },
  {
    key: "research",
    label: "Destination research",
    hint: "Activities, events, interest fit and costs",
  },
  { key: "shortlist", label: "Shortlist", hint: "Fares and hotels re-checked" },
  { key: "rendering", label: "Ranking", hint: "Scores and cost estimates" },
] as const;

export interface SearchProgressView {
  events: SearchProgressEvent[];
  elapsedSeconds: number;
  connection: "starting" | "streaming" | "reconnecting";
}

function Dot({ state }: { state: "done" | "active" | "pending" }) {
  if (state === "done") {
    return (
      <span
        aria-hidden
        className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-emerald-400 text-[10px] font-bold text-stone-950"
      >
        ✓
      </span>
    );
  }
  if (state === "active") {
    return (
      <span aria-hidden className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
        <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-emerald-400" />
      </span>
    );
  }
  return (
    <span
      aria-hidden
      className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center"
    >
      <span className="h-2 w-2 rounded-full border border-stone-600" />
    </span>
  );
}

function elapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
}

export function SearchProgress({ events, elapsedSeconds, connection }: SearchProgressView) {
  const byStage = new Map<string, SearchProgressEvent>();
  for (const event of events) {
    byStage.set(event.stage, event);
  }
  const activeStage = events.length > 0 ? events[events.length - 1].stage : null;
  const activeIndex = STAGES.findIndex((stage) => stage.key === activeStage);
  const researchEvents = events.filter((event) => event.destination);
  const research = byStage.get("research");
  const total = research?.total ?? 0;
  const done = research?.done ?? researchEvents.length;

  return (
    <section
      aria-live="polite"
      className="mt-8 rounded-2xl border border-stone-800 bg-stone-900/40 p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <span className="h-3 w-3 animate-pulse rounded-full bg-emerald-400" />
          <h2 className="text-base font-semibold tracking-tight">Search in progress</h2>
          <span className="text-xs text-stone-500">{elapsed(elapsedSeconds)}</span>
        </div>
        <p className="text-[11px] text-stone-500">
          {connection === "reconnecting"
            ? "Reconnecting to the live progress stream…"
            : "Running on the server; results are saved to History when it finishes."}
        </p>
      </div>

      {events.length === 0 ? (
        <p className="mt-4 text-sm text-stone-500">Contacting the server…</p>
      ) : null}

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        {STAGES.map((stage, index) => {
          const event = byStage.get(stage.key);
          if (!event && index > Math.max(activeIndex, 0)) {
            return null;
          }
          // Only a stage that actually reported progress can be marked complete: fixture mode
          // skips climate and research, and a green check there would be a lie.
          const state = !event
            ? "pending"
            : index === activeIndex
              ? "active"
              : "done";
          return (
            <div
              key={stage.key}
              className={`rounded-xl border px-3 py-2.5 ${
                state === "active"
                  ? "border-emerald-400/30 bg-emerald-400/5"
                  : "border-stone-800 bg-stone-950/40"
              }`}
            >
              <div className="flex items-start gap-2">
                <Dot state={state} />
                <div className="min-w-0">
                  <p className="text-xs font-medium uppercase tracking-wider text-stone-400">
                    {stage.label}
                  </p>
                  <p className="mt-0.5 text-sm leading-snug text-stone-300">
                    {event?.message ?? stage.hint}
                  </p>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {research && total > 0 ? (
        <div className="mt-4 rounded-xl border border-stone-800 bg-stone-950/40 p-3">
          <div className="flex items-baseline justify-between gap-3">
            <p className="text-xs font-medium uppercase tracking-wider text-stone-400">
              Destinations researched
            </p>
            <p className="text-xs text-stone-500">
              {done} / {total}
            </p>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-stone-800">
            <div
              className="h-full rounded-full bg-emerald-400/70 transition-all"
              style={{ width: `${Math.min(100, Math.round((100 * done) / total))}%` }}
            />
          </div>
          <ul className="mt-2.5 flex flex-wrap gap-1.5">
            {researchEvents.map((event) => (
              <li
                key={event.destination}
                className={`rounded-full border px-2 py-0.5 text-[11px] ${
                  event.failed
                    ? "border-amber-400/30 bg-amber-400/10 text-amber-300"
                    : "border-emerald-400/20 bg-emerald-400/5 text-stone-300"
                }`}
              >
                {event.destination}
                {event.failed ? " · failed" : event.cached ? " · cached" : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
