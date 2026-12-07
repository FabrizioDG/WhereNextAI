"use client";

import { useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";

export default function LoginPage() {
  const { signIn } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    try {
      await signIn(
        String(formData.get("email") ?? ""),
        String(formData.get("password") ?? ""),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
      setPending(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-6 py-12">
      <div className="w-full max-w-md">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-400 text-sm font-bold text-stone-950">
            WN
          </span>
          <div>
            <p className="text-sm font-semibold tracking-wide">WhereNext AI</p>
            <p className="text-xs text-stone-500">Travel discovery, not booking</p>
          </div>
        </div>

        <div className="mt-8 rounded-2xl border border-stone-800 bg-stone-900/50 p-6 shadow-2xl shadow-black/20">
          <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-2 text-sm text-stone-400">
            Your searches are stored in your private history, so you can reopen them later.
          </p>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <label className="block">
              <span className="text-xs font-medium uppercase tracking-wider text-stone-500">
                Email
              </span>
              <input
                type="email"
                name="email"
                required
                autoComplete="username"
                autoFocus
                className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium uppercase tracking-wider text-stone-500">
                Password
              </span>
              <input
                type="password"
                name="password"
                required
                autoComplete="current-password"
                className="mt-1.5 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm text-stone-100 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
              />
            </label>

            {error ? (
              <p
                role="alert"
                className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300"
              >
                {error}
              </p>
            ) : null}

            <button
              type="submit"
              disabled={pending}
              className="w-full rounded-lg bg-emerald-400 px-5 py-2.5 text-sm font-semibold text-stone-950 transition hover:bg-emerald-300 focus:outline-none focus:ring-2 focus:ring-emerald-400/50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {pending ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </div>

        <p className="mt-6 text-xs leading-relaxed text-stone-600">
          Accounts are created by an administrator. The first administrator is taken from
          <code className="mx-1 rounded bg-stone-900 px-1 py-0.5 text-stone-400">
            ADMIN_EMAIL
          </code>
          and
          <code className="mx-1 rounded bg-stone-900 px-1 py-0.5 text-stone-400">
            ADMIN_PASSWORD
          </code>
          on the server&apos;s first start.
        </p>
      </div>
    </main>
  );
}
