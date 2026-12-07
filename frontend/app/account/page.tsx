"use client";

import { useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { updateProfile } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

export default function AccountPage() {
  const { user, refresh } = useAuth();
  const [nameNotice, setNameNotice] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [namePending, setNamePending] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [passwordPending, setPasswordPending] = useState(false);

  if (!user) {
    return null;
  }

  async function handleName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const displayName = String(new FormData(form).get("display_name") ?? "").trim();
    setNamePending(true);
    setNameError(null);
    setNameNotice(null);
    try {
      await updateProfile({ display_name: displayName });
      await refresh();
      setNameNotice("Display name updated.");
    } catch (err) {
      setNameError(err instanceof Error ? err.message : "Could not update your profile");
    } finally {
      setNamePending(false);
    }
  }

  async function handlePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const formData = new FormData(form);
    const currentPassword = String(formData.get("current_password") ?? "");
    const newPassword = String(formData.get("new_password") ?? "");
    const confirmPassword = String(formData.get("confirm_password") ?? "");

    if (newPassword !== confirmPassword) {
      setPasswordError("The new passwords do not match.");
      return;
    }

    setPasswordPending(true);
    setPasswordError(null);
    setPasswordNotice(null);
    try {
      await updateProfile({
        current_password: currentPassword,
        new_password: newPassword,
      });
      form.reset();
      setPasswordNotice("Password changed. Other sessions have been signed out.");
    } catch (err) {
      setPasswordError(err instanceof Error ? err.message : "Could not change your password");
    } finally {
      setPasswordPending(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <p className="text-xs font-medium uppercase tracking-[0.25em] text-emerald-400">
        Your account
      </p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">{user.display_name}</h1>
      <p className="mt-2 text-sm text-stone-400">{user.email}</p>
      <p className="mt-1 text-xs text-stone-600">
        {user.is_admin ? "Administrator" : "Member"} · joined{" "}
        {formatDateTime(user.created_at)} · last sign-in{" "}
        {user.last_login_at ? formatDateTime(user.last_login_at) : "—"}
      </p>

      <section className="mt-8 rounded-2xl border border-stone-800 bg-stone-900/40 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-stone-400">
          Profile
        </h2>
        <form onSubmit={handleName} className="mt-4 flex flex-wrap items-end gap-3">
          <label className="min-w-[240px] flex-1">
            <span className="text-xs text-stone-500">Display name</span>
            <input
              name="display_name"
              defaultValue={user.display_name}
              required
              maxLength={80}
              key={user.display_name}
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <button
            type="submit"
            disabled={namePending}
            className="rounded-lg bg-emerald-400 px-4 py-2 text-sm font-semibold text-stone-950 transition hover:bg-emerald-300 disabled:opacity-60"
          >
            {namePending ? "Saving…" : "Save"}
          </button>
        </form>
        {nameError ? <p className="mt-2 text-xs text-red-300">{nameError}</p> : null}
        {nameNotice ? <p className="mt-2 text-xs text-emerald-300">{nameNotice}</p> : null}
      </section>

      <section className="mt-6 rounded-2xl border border-stone-800 bg-stone-900/40 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-stone-400">
          Change password
        </h2>
        <form onSubmit={handlePassword} className="mt-4 grid gap-3 sm:grid-cols-3">
          <label className="block">
            <span className="text-xs text-stone-500">Current password</span>
            <input
              type="password"
              name="current_password"
              required
              autoComplete="current-password"
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <label className="block">
            <span className="text-xs text-stone-500">New password (8+ characters)</span>
            <input
              type="password"
              name="new_password"
              required
              minLength={8}
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <label className="block">
            <span className="text-xs text-stone-500">Confirm new password</span>
            <input
              type="password"
              name="confirm_password"
              required
              minLength={8}
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <div className="sm:col-span-3">
            <button
              type="submit"
              disabled={passwordPending}
              className="rounded-lg bg-emerald-400 px-4 py-2 text-sm font-semibold text-stone-950 transition hover:bg-emerald-300 disabled:opacity-60"
            >
              {passwordPending ? "Changing…" : "Change password"}
            </button>
          </div>
        </form>
        {passwordError ? <p className="mt-2 text-xs text-red-300">{passwordError}</p> : null}
        {passwordNotice ? (
          <p className="mt-2 text-xs text-emerald-300">{passwordNotice}</p>
        ) : null}
      </section>
    </main>
  );
}
