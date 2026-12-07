import { cookies } from "next/headers";

import type { HistoryDetail } from "./types";

const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export type HistoryFetchResult = HistoryDetail | "unauthorized" | "missing";

/**
 * Server-side history lookup. The browser never sees the session cookie, so the
 * snapshot has to be fetched by the Next server and passed down as a prop.
 */
export async function fetchHistoryDetail(id: number): Promise<HistoryFetchResult> {
  const cookieHeader = (await cookies()).toString();
  const response = await fetch(`${backendUrl}/api/history/${id}`, {
    headers: cookieHeader ? { cookie: cookieHeader } : {},
    cache: "no-store",
  });

  if (response.status === 401) {
    return "unauthorized";
  }
  if (!response.ok) {
    return "missing";
  }
  return (await response.json()) as HistoryDetail;
}
