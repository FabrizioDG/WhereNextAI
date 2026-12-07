"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { AppHeader } from "@/components/app-header";
import { useAuth } from "@/components/auth-provider";
import { UsageStrip } from "@/components/usage-strip";

/**
 * Client-side gate for the whole app. The backend enforces authentication on every
 * API call; this shell only decides what to render and where to redirect.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isLoginPage = pathname === "/login";

  useEffect(() => {
    if (loading) {
      return;
    }
    if (!user && !isLoginPage) {
      router.replace("/login");
    } else if (user && isLoginPage) {
      router.replace("/");
    }
  }, [loading, user, isLoginPage, router]);

  if (isLoginPage) {
    return <>{children}</>;
  }

  if (loading) {
    return (
      <main className="flex min-h-screen items-center justify-center">
        <p className="text-sm text-stone-500">Checking your session…</p>
      </main>
    );
  }

  if (!user) {
    return null;
  }

  return (
    <>
      <AppHeader />
      <UsageStrip />
      {children}
    </>
  );
}
