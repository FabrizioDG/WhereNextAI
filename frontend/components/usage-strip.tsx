"use client";

import { useEffect, useState } from "react";

import { getUsage } from "@/lib/api";
import type { UsageResponse } from "@/lib/types";

const compact = new Intl.NumberFormat("en", {
  notation: "compact",
  maximumFractionDigits: 1,
});

function barTone(ratio: number): string {
  if (ratio >= 0.9) {
    return "bg-red-400";
  }
  if (ratio >= 0.7) {
    return "bg-amber-400";
  }
  return "bg-emerald-400";
}

export function UsageStrip() {
  const [usage, setUsage] = useState<UsageResponse | null>(null);

  useEffect(() => {
    let active = true;
    const load = () => {
      getUsage()
        .then((next) => {
          if (active) {
            setUsage(next);
          }
        })
        .catch(() => {
          // Usage is informational: a failed fetch must not break the page.
        });
    };
    load();
    window.addEventListener("wherenext:usage-changed", load);
    return () => {
      active = false;
      window.removeEventListener("wherenext:usage-changed", load);
    };
  }, []);

  if (!usage || usage.items.length === 0) {
    return null;
  }

  return (
    <div
      aria-label="Provider usage against configured caps"
      className="border-b border-stone-800/60 bg-stone-950/80"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-1.5 px-6 py-2 text-[10px] text-stone-500">
        <span className="uppercase tracking-[0.2em] text-stone-600">Usage</span>
        {usage.items.map((item) => {
          const ratio = item.limit > 0 ? Math.min(1, item.used / item.limit) : 0;
          return (
            <div
              key={item.provider}
              className="flex items-center gap-2"
              title={`${item.label}: ${item.used} of ${item.limit} ${item.unit} this ${
                item.period
              }${item.approximate ? " (request count; weighted quota may be higher)" : ""}`}
            >
              <span>{item.label}</span>
              <span className="tabular-nums text-stone-400">
                {compact.format(item.used)} / {compact.format(item.limit)}
              </span>
              <span className="h-1 w-14 overflow-hidden rounded-full bg-stone-800">
                <span
                  role="progressbar"
                  aria-label={`${item.label} usage`}
                  aria-valuemin={0}
                  aria-valuemax={item.limit}
                  aria-valuenow={item.used}
                  className={`block h-full rounded-full ${barTone(ratio)}`}
                  style={{ width: `${Math.max(2, ratio * 100)}%` }}
                />
              </span>
              {item.approximate ? (
                <span className="text-stone-600" title="Approximate request count">
                  ~
                </span>
              ) : null}
            </div>
          );
        })}
        {usage.balances.map((balance) => {
          const formatted = new Intl.NumberFormat("en", {
            style: "currency",
            currency: balance.currency,
            maximumFractionDigits: 2,
          }).format(balance.total);
          return (
            <div
              key={balance.provider}
              className="ml-1 flex items-center gap-1.5 border-l border-stone-800 pl-4"
              title={balance.note}
            >
              <span>DeepSeek balance</span>
              <span
                className={`tabular-nums ${
                  balance.is_available ? "text-stone-300" : "text-red-300"
                }`}
              >
                {formatted}
              </span>
              {!balance.is_available ? (
                <span className="text-red-300">insufficient</span>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}
