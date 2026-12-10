import type {
  AdminUser,
  Health,
  HistoryPage,
  ProfileUpdate,
  SearchJobStart,
  SearchJobState,
  SearchRequest,
  SearchResponse,
  UsageResponse,
  User,
  UserCreate,
  UserUpdate,
} from "./types";

function extractDetail(body: unknown): string | null {
  if (!body || typeof body !== "object") {
    return null;
  }
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        item && typeof item === "object" && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : null,
      )
      .filter(Boolean);
    return messages.length > 0 ? messages.join("; ") : null;
  }
  return null;
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { cache: "no-store", ...init, headers });

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new Error(extractDetail(body) ?? `Request failed (HTTP ${response.status})`);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function getHealth(): Promise<Health> {
  const response = await fetch("/api/health", { cache: "no-store" });

  if (!response.ok) {
    throw new Error(`Health check failed (HTTP ${response.status})`);
  }

  return (await response.json()) as Health;
}

export function getUsage(): Promise<UsageResponse> {
  return apiRequest<UsageResponse>("/api/usage");
}

export function searchDestinations(request: SearchRequest): Promise<SearchResponse> {
  return apiRequest<SearchResponse>("/api/search", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

// --- Background search jobs --------------------------------------------------

export function startSearchJob(request: SearchRequest): Promise<SearchJobStart> {
  return apiRequest<SearchJobStart>("/api/search/jobs", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function getSearchJob(id: string): Promise<SearchJobState> {
  return apiRequest<SearchJobState>(`/api/search/jobs/${id}`);
}

export function searchJobEventsUrl(id: string): string {
  return `/api/search/jobs/${id}/events`;
}

// --- Authentication ----------------------------------------------------------

export async function getMe(): Promise<User | null> {
  const response = await fetch("/api/auth/me", { cache: "no-store" });
  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`Session check failed (HTTP ${response.status})`);
  }
  return (await response.json()) as User;
}

export function login(email: string, password: string): Promise<User> {
  return apiRequest<User>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/api/auth/logout", { method: "POST" });
}

export function updateProfile(payload: ProfileUpdate): Promise<User> {
  return apiRequest<User>("/api/auth/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

// --- Search history ----------------------------------------------------------

export function listHistory(limit = 20, offset = 0): Promise<HistoryPage> {
  return apiRequest<HistoryPage>(`/api/history?limit=${limit}&offset=${offset}`);
}

export function deleteHistory(id: number): Promise<void> {
  return apiRequest<void>(`/api/history/${id}`, { method: "DELETE" });
}

// --- Admin: manage logins ----------------------------------------------------

export function listUsers(): Promise<AdminUser[]> {
  return apiRequest<AdminUser[]>("/api/admin/users");
}

export function createUser(payload: UserCreate): Promise<AdminUser> {
  return apiRequest<AdminUser>("/api/admin/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateUser(id: number, payload: UserUpdate): Promise<AdminUser> {
  return apiRequest<AdminUser>(`/api/admin/users/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteUser(id: number): Promise<void> {
  return apiRequest<void>(`/api/admin/users/${id}`, { method: "DELETE" });
}
