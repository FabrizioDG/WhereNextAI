"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";

const NAV_ITEMS = [
  { href: "/", label: "New search" },
  { href: "/history", label: "History" },
  { href: "/account", label: "Account" },
];

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function AppHeader() {
  const { user, signOut } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [pending, setPending] = useState(false);

  if (!user) {
    return null;
  }

  async function handleSignOut() {
    setPending(true);
    try {
      await signOut();
      router.replace("/login");
    } finally {
      setPending(false);
    }
  }

  return (
    <header className="border-b border-stone-800/80">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-4">
        <Link href="/" className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-400 text-sm font-bold text-stone-950">
            WN
          </span>
          <span>
            <span className="block text-sm font-semibold tracking-wide">WhereNext AI</span>
            <span className="block text-xs text-stone-500">Travel discovery, not booking</span>
          </span>
        </Link>

        <nav className="order-3 flex w-full items-center gap-1 text-sm sm:order-none sm:w-auto">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`rounded-lg px-3 py-1.5 transition ${
                isActive(pathname, item.href)
                  ? "bg-stone-800 text-stone-100"
                  : "text-stone-400 hover:bg-stone-900 hover:text-stone-200"
              }`}
            >
              {item.label}
            </Link>
          ))}
          {user.is_admin ? (
            <Link
              href="/admin/users"
              className={`rounded-lg px-3 py-1.5 transition ${
                isActive(pathname, "/admin/users")
                  ? "bg-stone-800 text-stone-100"
                  : "text-stone-400 hover:bg-stone-900 hover:text-stone-200"
              }`}
            >
              Users
            </Link>
          ) : null}
        </nav>

        <div className="flex items-center gap-3">
          <div className="text-right">
            <p className="text-sm font-medium leading-tight">{user.display_name}</p>
            <p className="text-[11px] leading-tight text-stone-500">
              {user.is_admin ? "Administrator" : "Member"}
            </p>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            disabled={pending}
            className="rounded-lg border border-stone-700 px-3 py-1.5 text-xs font-medium text-stone-300 transition hover:border-stone-500 hover:text-stone-100 disabled:opacity-50"
          >
            {pending ? "Signing out…" : "Sign out"}
          </button>
        </div>
      </div>
    </header>
  );
}
