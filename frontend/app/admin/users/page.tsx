"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { createUser, deleteUser, listUsers, updateUser } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { AdminUser } from "@/lib/types";

export default function AdminUsersPage() {
  const { user } = useAuth();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [resetFor, setResetFor] = useState<number | null>(null);
  const [resetPassword, setResetPassword] = useState("");

  const load = useCallback(async () => {
    try {
      setUsers(await listUsers());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load users");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    listUsers()
      .then((result) => {
        if (active) {
          setUsers(result);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Could not load users");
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
  }, []);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const formData = new FormData(form);
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createUser({
        email: String(formData.get("email") ?? ""),
        display_name: String(formData.get("display_name") ?? ""),
        password: String(formData.get("password") ?? ""),
        is_admin: formData.get("is_admin") === "on",
      });
      form.reset();
      setNotice(`Account created for ${created.email}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the account");
    } finally {
      setCreating(false);
    }
  }

  async function applyUpdate(id: number, successMessage: string, action: () => Promise<unknown>) {
    setPendingId(id);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(successMessage);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the account");
    } finally {
      setPendingId(null);
    }
  }

  async function handleDelete(member: AdminUser) {
    if (
      !window.confirm(
        `Delete ${member.email}? Their stored searches will be deleted as well. This cannot be undone.`,
      )
    ) {
      return;
    }
    setPendingId(member.id);
    setError(null);
    setNotice(null);
    try {
      await deleteUser(member.id);
      setNotice(`Account ${member.email} deleted.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the account");
    } finally {
      setPendingId(null);
    }
  }

  async function handleReset(member: AdminUser) {
    if (resetPassword.length < 8) {
      setError("The new password must be at least 8 characters long.");
      return;
    }
    await applyUpdate(member.id, `Password reset for ${member.email}.`, () =>
      updateUser(member.id, { password: resetPassword }),
    );
    setResetFor(null);
    setResetPassword("");
  }

  if (user && !user.is_admin) {
    return (
      <main className="mx-auto max-w-3xl px-6 py-12">
        <h1 className="text-2xl font-semibold tracking-tight">Users</h1>
        <p className="mt-3 text-sm text-stone-400">
          Administrator access is required to manage accounts.
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <p className="text-xs font-medium uppercase tracking-[0.25em] text-emerald-400">
        Administration
      </p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Sign-in accounts</h1>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed text-stone-400">
        Create accounts, disable access, reset passwords and grant administrator rights.
        Disabling an account blocks any open session immediately.
      </p>

      {error ? (
        <p
          role="alert"
          className="mt-6 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300"
        >
          {error}
        </p>
      ) : null}
      {notice ? (
        <p
          role="status"
          className="mt-6 rounded-xl border border-emerald-400/30 bg-emerald-400/10 px-4 py-3 text-sm text-emerald-300"
        >
          {notice}
        </p>
      ) : null}

      <section className="mt-8 rounded-2xl border border-stone-800 bg-stone-900/40 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-stone-400">
          Create an account
        </h2>
        <form onSubmit={handleCreate} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block">
            <span className="text-xs text-stone-500">Display name</span>
            <input
              name="display_name"
              required
              maxLength={80}
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <label className="block">
            <span className="text-xs text-stone-500">Email</span>
            <input
              type="email"
              name="email"
              required
              autoComplete="off"
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <label className="block">
            <span className="text-xs text-stone-500">Initial password (8+ characters)</span>
            <input
              type="password"
              name="password"
              required
              minLength={8}
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-stone-700 bg-stone-950 px-3 py-2 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
            />
          </label>
          <div className="flex items-end gap-3">
            <label className="flex items-center gap-2 pb-2 text-xs text-stone-400">
              <input
                type="checkbox"
                name="is_admin"
                className="h-3.5 w-3.5 accent-emerald-400"
              />
              Administrator
            </label>
            <button
              type="submit"
              disabled={creating}
              className="ml-auto rounded-lg bg-emerald-400 px-4 py-2 text-sm font-semibold text-stone-950 transition hover:bg-emerald-300 disabled:opacity-60"
            >
              {creating ? "Creating…" : "Create"}
            </button>
          </div>
        </form>
      </section>

      <section className="mt-8 overflow-hidden rounded-2xl border border-stone-800">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] border-collapse text-left text-sm">
            <thead className="bg-stone-900/80 text-[11px] uppercase tracking-wider text-stone-500">
              <tr>
                <th className="px-4 py-3 font-medium">User</th>
                <th className="px-4 py-3 font-medium">Role</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Last sign-in</th>
                <th className="px-4 py-3 font-medium">Searches</th>
                <th className="px-4 py-3 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-800 bg-stone-900/30">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-stone-500">
                    Loading accounts…
                  </td>
                </tr>
              ) : null}
              {users?.map((member) => {
                const isSelf = member.id === user?.id;
                const isPending = pendingId === member.id;
                return (
                  <UserRow
                    key={member.id}
                    member={member}
                    isSelf={isSelf}
                    isPending={isPending}
                    resetOpen={resetFor === member.id}
                    resetPassword={resetPassword}
                    onResetPasswordChange={setResetPassword}
                    onToggleAdmin={() =>
                      void applyUpdate(
                        member.id,
                        `${member.display_name} is ${member.is_admin ? "no longer" : "now"} an administrator.`,
                        () => updateUser(member.id, { is_admin: !member.is_admin }),
                      )
                    }
                    onToggleActive={() =>
                      void applyUpdate(
                        member.id,
                        `${member.display_name} is ${member.is_active ? "disabled" : "enabled"}.`,
                        () => updateUser(member.id, { is_active: !member.is_active }),
                      )
                    }
                    onOpenReset={() => {
                      setResetFor(member.id);
                      setResetPassword("");
                      setError(null);
                    }}
                    onCancelReset={() => {
                      setResetFor(null);
                      setResetPassword("");
                    }}
                    onSaveReset={() => void handleReset(member)}
                    onDelete={() => void handleDelete(member)}
                  />
                );
              })}
              {!loading && users?.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-stone-500">
                    No accounts yet.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>

      <p className="mt-4 text-xs leading-relaxed text-stone-600">
        Passwords are stored as scrypt hashes. Sessions last 7 days, are revoked on a password
        reset, and stop working as soon as an account is disabled. You cannot disable, demote or
        delete your own account, so at least one administrator always keeps access.
      </p>
    </main>
  );
}

interface UserRowProps {
  member: AdminUser;
  isSelf: boolean;
  isPending: boolean;
  resetOpen: boolean;
  resetPassword: string;
  onResetPasswordChange: (value: string) => void;
  onToggleAdmin: () => void;
  onToggleActive: () => void;
  onOpenReset: () => void;
  onCancelReset: () => void;
  onSaveReset: () => void;
  onDelete: () => void;
}

function UserRow({
  member,
  isSelf,
  isPending,
  resetOpen,
  resetPassword,
  onResetPasswordChange,
  onToggleAdmin,
  onToggleActive,
  onOpenReset,
  onCancelReset,
  onSaveReset,
  onDelete,
}: UserRowProps) {
  const actionClass =
    "rounded-lg border border-stone-700 px-2.5 py-1 text-[11px] text-stone-400 transition hover:border-stone-500 hover:text-stone-200 disabled:cursor-not-allowed disabled:opacity-40";

  return (
    <>
      <tr className={member.is_active ? "" : "opacity-60"}>
        <td className="px-4 py-3">
          <p className="font-medium text-stone-200">
            {member.display_name}
            {isSelf ? <span className="ml-2 text-[10px] text-stone-500">you</span> : null}
          </p>
          <p className="text-xs text-stone-500">{member.email}</p>
        </td>
        <td className="px-4 py-3">
          <span
            className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
              member.is_admin
                ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                : "border-stone-700 text-stone-400"
            }`}
          >
            {member.is_admin ? "Admin" : "Member"}
          </span>
        </td>
        <td className="px-4 py-3">
          <span className={member.is_active ? "text-emerald-300" : "text-red-300"}>
            {member.is_active ? "Active" : "Disabled"}
          </span>
        </td>
        <td className="px-4 py-3 text-xs text-stone-400">
          {member.last_login_at ? formatDateTime(member.last_login_at) : "Never"}
        </td>
        <td className="px-4 py-3 text-xs text-stone-400">{member.search_count}</td>
        <td className="px-4 py-3">
          <div className="flex flex-wrap justify-end gap-1.5">
            <button
              type="button"
              onClick={onToggleAdmin}
              disabled={isSelf || isPending}
              className={actionClass}
            >
              {member.is_admin ? "Revoke admin" : "Make admin"}
            </button>
            <button
              type="button"
              onClick={onToggleActive}
              disabled={isSelf || isPending}
              className={actionClass}
            >
              {member.is_active ? "Disable" : "Enable"}
            </button>
            <button type="button" onClick={onOpenReset} className={actionClass}>
              Reset password
            </button>
            <button
              type="button"
              onClick={onDelete}
              disabled={isSelf || isPending}
              className={`${actionClass} hover:border-red-500/40 hover:text-red-300`}
            >
              {isPending ? "Working…" : "Delete"}
            </button>
          </div>
        </td>
      </tr>
      {resetOpen ? (
        <tr>
          <td colSpan={6} className="bg-stone-950/40 px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <label className="text-xs text-stone-500" htmlFor={`reset-${member.id}`}>
                New password for {member.email}
              </label>
              <input
                id={`reset-${member.id}`}
                type="password"
                value={resetPassword}
                onChange={(event) => onResetPasswordChange(event.target.value)}
                minLength={8}
                autoComplete="new-password"
                className="w-56 rounded-lg border border-stone-700 bg-stone-950 px-3 py-1.5 text-sm outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/20"
              />
              <button
                type="button"
                onClick={onSaveReset}
                disabled={isPending}
                className="rounded-lg bg-emerald-400 px-3 py-1.5 text-xs font-semibold text-stone-950 transition hover:bg-emerald-300 disabled:opacity-60"
              >
                Save password
              </button>
              <button type="button" onClick={onCancelReset} className={actionClass}>
                Cancel
              </button>
              <span className="text-[11px] text-stone-600">
                Resetting a password signs that user out everywhere.
              </span>
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}
