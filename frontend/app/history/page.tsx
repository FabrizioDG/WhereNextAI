"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { deleteHistory, listHistory } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { HistoryPage } from "@/lib/types";

const PAGE_SIZE = 20;

export default function HistoryPage() {
  const [page, setPage] = useState<HistoryPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    listHistory(PAGE_SIZE, offset)
      .then((result) => {
        if (active) {
          setPage(result);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Could not load history");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [offset, reloadKey]);

  const handleDelete = useCallback(
    async (id: number) => {
      if (!window.confirm("Delete this stored search? This cannot be undone.")) {
        return;
      }
      setDeletingId(id);
      setError(null);
      try {
        await deleteHistory(id);
        if (page && page.items.length === 1 && offset >= PAGE_SIZE) {
          setOffset(offset - PAGE_SIZE);
        } else {
          setReloadKey((key) => key + 1);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not delete the entry");
      } finally {
        setDeletingId(null);
      }
    },
    [offset, page],
  );

  const total = page?.total ?? 0;
  const hasPrevious = offset > 0;
  const hasNext = page !== null && offset + page.items.length < page.total;

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.25em] text-emerald-400">
            Stored searches
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">History</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-stone-400">
            Every search you run is saved with its results. Reopening a snapshot shows exactly
            what you saw, with no new provider calls and no refreshed prices.
          </p>
        </div>
        <Link
          href="/"
          className="rounded-lg border border-stone-700 px-4 py-2 text-sm text-stone-300 transition hover:border-stone-500 hover:text-stone-100"
        >
          New search
        </Link>
      </div>

      {error ? (
        <p
          role="alert"
          className="mt-6 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300"
        >
          {error}
        </p>
      ) : null}

      {loading && page === null ? (
        <p className="mt-8 text-sm text-stone-500">Loading your searches…</p>
      ) : null}

      {page !== null && page.items.length === 0 && !loading ? (
        <div className="mt-8 rounded-2xl border border-stone-800 bg-stone-900/40 px-5 py-8 text-sm text-stone-400">
          <p className="font-medium text-stone-200">No saved searches yet</p>
          <p className="mt-1">
            Run a discovery search and it will appear here automatically.
          </p>
        </div>
      ) : null}

      <ul className="mt-6 space-y-3">
        {page?.items.map((item) => (
          <li
            key={item.id}
            className="rounded-2xl border border-stone-800 bg-stone-900/40 p-4 transition hover:border-stone-700"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="truncate text-sm font-semibold text-stone-100">
                    {item.title}
                  </h2>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                      item.mode === "live"
                        ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                        : "border-amber-400/30 bg-amber-400/10 text-amber-300"
                    }`}
                  >
                    {item.mode === "live" ? "Live" : "Fixture"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-stone-500">
                  Saved {formatDateTime(item.created_at)} · {item.candidate_count} candidates
                  {item.shortlisted_count > 0
                    ? ` · ${item.shortlisted_count} shortlisted`
                    : ""}
                  {` · budget ${item.budget_per_person_eur} € pp (${
                    item.budget_scope === "flights"
                      ? "flights"
                      : item.budget_scope === "full"
                        ? "full trip"
                        : "flights + lodging"
                  })`}
                </p>
                <p className="mt-1 text-xs text-stone-600">
                  Window {item.earliest_departure} → {item.latest_return} ·{" "}
                  {item.duration_min}–{item.duration_max} nights · {item.travelers}{" "}
                  {item.travelers === 1 ? "traveller" : "travellers"}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Link
                  href={`/?history=${item.id}`}
                  className="rounded-lg bg-emerald-400 px-3 py-1.5 text-xs font-semibold text-stone-950 transition hover:bg-emerald-300"
                >
                  Reopen
                </Link>
                <button
                  type="button"
                  onClick={() => void handleDelete(item.id)}
                  disabled={deletingId === item.id}
                  className="rounded-lg border border-stone-700 px-3 py-1.5 text-xs text-stone-400 transition hover:border-red-500/40 hover:text-red-300 disabled:opacity-50"
                >
                  {deletingId === item.id ? "Deleting…" : "Delete"}
                </button>
              </div>
            </div>
          </li>
        ))}
      </ul>

      {total > PAGE_SIZE ? (
        <div className="mt-6 flex items-center justify-between text-xs text-stone-500">
          <span>
            {offset + 1}–{Math.min(offset + (page?.items.length ?? 0), total)} of {total}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setOffset(Math.max(0, offset - PAGE_SIZE));
              }}
              disabled={!hasPrevious}
              className="rounded-lg border border-stone-700 px-3 py-1.5 transition hover:border-stone-500 hover:text-stone-300 disabled:opacity-40"
            >
              Newer
            </button>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setOffset(offset + PAGE_SIZE);
              }}
              disabled={!hasNext}
              className="rounded-lg border border-stone-700 px-3 py-1.5 transition hover:border-stone-500 hover:text-stone-300 disabled:opacity-40"
            >
              Older
            </button>
          </div>
        </div>
      ) : null}
    </main>
  );
}
