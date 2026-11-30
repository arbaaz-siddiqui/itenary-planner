// THE single network boundary. Every call the UI makes goes through here.
// Swapping mock -> real, or changing routes/auth, is a one-file change.

import { mockApi } from "./mock";
import {
  searchQuery,
  type AdminOverview,
  type AdminSearchList,
  type AdminTranscript,
  type AdminUserDetail,
  type AdminUserList,
  type SearchFilters,
} from "./admin";
import { parseBranding, type Branding } from "./branding";
import { parseSSE } from "./sse";
import type {
  ChatSession,
  Message,
  Preferences,
  SavedCardOut,
  StreamEvent,
  TourDetailSection,
  UiSettings,
  User,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");
export const MOCK_MODE = process.env.NEXT_PUBLIC_MOCK_MODE === "true";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const isUnauthorized = (e: unknown): boolean =>
  e instanceof ApiError ? e.status === 401 : (e as { status?: number })?.status === 401;

function url(path: string): string {
  return `${API_URL}${path}`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url(path), {
      ...init,
      // httpOnly session cookie — must ride along cross-origin.
      credentials: "include",
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch (cause) {
    // A bare "Cannot reach the server" hides WHY, and the causes need
    // different fixes: the API being down, a browser extension blocking a
    // cross-origin request, or a CORS rejection. Log the real error and keep
    // it as `cause` so the console shows something actionable.
    const detail = cause instanceof Error ? cause.message : String(cause);
    console.error(`[api] ${init.method ?? "GET"} ${url(path)} failed:`, cause);
    throw new ApiError(
      `Cannot reach the server (${url(path) || "same origin"}): ${detail}`,
      0,
    );
  }

  if (!res.ok) throw new ApiError(await errorMessage(res), res.status);
  if (res.status === 204) return undefined as T;

  const text = await res.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError("Malformed JSON from server", res.status);
  }
}

/** Prefer the API's own {detail}/{message}/{error} over a bare status code. */
async function errorMessage(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as Record<string, unknown>;
    for (const k of ["detail", "message", "error"]) {
      const v = body[k];
      if (typeof v === "string" && v) return v;
    }
  } catch {
    /* not JSON */
  }
  if (res.status === 401) return "Invalid email or password";
  return `Request failed (${res.status})`;
}

export const api = {
  mockMode: MOCK_MODE,

  // --- auth ---
  register: (
    email: string,
    password: string,
    firstName = "",
    lastName = "",
  ): Promise<{ user: User }> =>
    MOCK_MODE
      ? mockApi.login(email, password)
      : request("/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password, first_name: firstName, last_name: lastName }),
        }),

  login: (email: string, password: string): Promise<{ user: User }> =>
    MOCK_MODE
      ? mockApi.login(email, password)
      : request("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),

  logout: (): Promise<void> =>
    MOCK_MODE ? mockApi.logout() : request("/auth/logout", { method: "POST" }),

  me: (): Promise<{ user: User }> => (MOCK_MODE ? mockApi.me() : request("/auth/me")),

  getPreferences: (): Promise<{ preferences: Preferences }> =>
    MOCK_MODE ? Promise.resolve({ preferences: {} }) : request("/me/preferences"),

  setPreferences: (prefs: Preferences): Promise<{ preferences: Preferences }> =>
    MOCK_MODE
      ? Promise.resolve({ preferences: prefs })
      : request("/me/preferences", { method: "PATCH", body: JSON.stringify(prefs) }),

  updateProfile: (firstName: string, lastName: string): Promise<{ user: User }> =>
    MOCK_MODE
      ? mockApi.me().then(({ user }) => ({ user: { ...user, first_name: firstName, last_name: lastName } }))
      : request("/auth/me", {
          method: "PATCH",
          body: JSON.stringify({ first_name: firstName, last_name: lastName }),
        }),

  // --- sessions ---
  listSessions: (): Promise<ChatSession[]> =>
    MOCK_MODE ? mockApi.listSessions() : request("/chat/sessions"),

  createSession: (title?: string): Promise<ChatSession> =>
    MOCK_MODE
      ? mockApi.createSession(title)
      : request("/chat/sessions", {
          method: "POST",
          body: JSON.stringify(title ? { title } : {}),
        }),

  renameSession: (id: string, title: string): Promise<ChatSession> =>
    MOCK_MODE
      ? mockApi.renameSession(id, title)
      : request(`/chat/sessions/${encodeURIComponent(id)}`, {
          method: "PATCH",
          body: JSON.stringify({ title }),
        }),

  setSessionPinned: (id: string, pinned: boolean): Promise<ChatSession> =>
    MOCK_MODE
      ? mockApi.updateSession(id, { pinned })
      : request(`/chat/sessions/${encodeURIComponent(id)}`, {
          method: "PATCH",
          body: JSON.stringify({ pinned }),
        }),

  // --- account data: saved cards, screen settings (stored per account) ---
  listSavedCards: (): Promise<{ cards: SavedCardOut[] }> =>
    MOCK_MODE ? mockApi.listSavedCards() : request("/me/saved-cards"),

  saveCard: (id: string, kind: string, item: Record<string, unknown>): Promise<void> =>
    MOCK_MODE
      ? mockApi.saveCard(id, kind, item)
      : request(`/me/saved-cards/${encodeURIComponent(id)}`, {
          method: "PUT",
          body: JSON.stringify({ kind, item }),
        }),

  unsaveCard: (id: string): Promise<void> =>
    MOCK_MODE
      ? mockApi.unsaveCard(id)
      : request(`/me/saved-cards/${encodeURIComponent(id)}`, { method: "DELETE" }),

  getSettings: (): Promise<{ settings: UiSettings }> =>
    MOCK_MODE ? mockApi.getSettings() : request("/me/settings"),

  setSettings: (settings: UiSettings): Promise<{ settings: UiSettings }> =>
    MOCK_MODE
      ? mockApi.setSettings(settings)
      : request("/me/settings", { method: "PATCH", body: JSON.stringify(settings) }),

  deleteSession: (id: string): Promise<void> =>
    MOCK_MODE
      ? mockApi.deleteSession(id)
      : request(`/chat/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),

  /** Whether a reply is still being worked on in this chat. */
  sessionStatus: (id: string): Promise<{ busy: boolean }> =>
    MOCK_MODE ? Promise.resolve({ busy: false }) : request(`/chat/sessions/${encodeURIComponent(id)}/status`),

  /** Stop button: the server drops the reply in progress. */
  cancelTurn: (id: string): Promise<void> =>
    MOCK_MODE
      ? Promise.resolve()
      : request(`/chat/sessions/${encodeURIComponent(id)}/cancel`, { method: "POST" }),

  rateMessage: (id: string, value: "up" | "down" | null): Promise<void> =>
    MOCK_MODE
      ? Promise.resolve()
      : request(`/chat/messages/${encodeURIComponent(id)}/feedback`, {
          method: "POST",
          body: JSON.stringify({ value }),
        }),

  listMessages: (id: string): Promise<Message[]> =>
    MOCK_MODE
      ? mockApi.listMessages(id)
      : request(`/chat/sessions/${encodeURIComponent(id)}/messages`),

  /**
   * Inclusions, exclusions and policies for one tour variant.
   *
   * Fetched only when the customer opens "Show details" -- one supplier call
   * per variant, so loading it for every row of a 17-tour search would be 17
   * calls for panels nobody opened.
   */
  tourOptionDetails: (
    tourId: number,
    optionId: string | number,
    supplierId: number,
  ): Promise<{ sections: TourDetailSection[] }> =>
    request(
      `/tours/${tourId}/options/${encodeURIComponent(String(optionId))}` +
        `/details?supplier_id=${supplierId}`,
    ),

  /** Every photo of a tour, loaded when its card opens (search carries one). */
  tourImages: (tourId: number): Promise<{ images: string[] }> =>
    MOCK_MODE ? Promise.resolve({ images: [] }) : request(`/tours/${tourId}/images`),

  /** Whose name, logo and contact this deployment shows (public, no sign-in). */
  branding: async (): Promise<Branding> =>
    parseBranding(MOCK_MODE ? await mockApi.branding() : await request("/branding")),

  // --- admin panel (read-only; the server answers 404 to non-admins) ---
  adminOverview: (days = 30): Promise<AdminOverview> =>
    MOCK_MODE ? mockApi.adminOverview(days) : request(`/admin-api/overview?days=${days}`),

  adminUsers: (q = "", page = 1, pageSize = 25): Promise<AdminUserList> => {
    const p = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (q.trim()) p.set("q", q.trim());
    return MOCK_MODE ? mockApi.adminUsers(q, page, pageSize) : request(`/admin-api/users?${p}`);
  },

  adminUser: (id: string): Promise<AdminUserDetail> =>
    MOCK_MODE ? mockApi.adminUser(id) : request(`/admin-api/users/${encodeURIComponent(id)}`),

  adminTranscript: (sessionId: string): Promise<AdminTranscript> =>
    MOCK_MODE
      ? mockApi.adminTranscript(sessionId)
      : request(`/admin-api/sessions/${encodeURIComponent(sessionId)}/messages`),

  adminSearches: (filters: SearchFilters): Promise<AdminSearchList> =>
    MOCK_MODE ? mockApi.adminSearches(filters) : request(`/admin-api/searches${searchQuery(filters)}`),

  /**
   * Stream one assistant turn. Yields StreamEvents in arrival order; the
   * caller decides how to fold them into a message.
   */
  async *stream(
    sessionId: string,
    message: string,
    signal?: AbortSignal,
    mode: "ask" | "plan" = "ask",
    regenerate = false,
  ): AsyncGenerator<StreamEvent> {
    if (MOCK_MODE) {
      yield* mockApi.stream(sessionId, message, signal);
      return;
    }

    let res: Response;
    try {
      res = await fetch(url("/chat/stream"), {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ session_id: sessionId, message, mode, regenerate }),
        signal,
      });
    } catch (e) {
      if ((e as Error)?.name === "AbortError") return;
      throw new ApiError("Cannot reach the server. Is the backend running?", 0);
    }

    if (!res.ok) throw new ApiError(await errorMessage(res), res.status);
    if (!res.body) throw new ApiError("Server sent no stream body", 500);

    yield* parseSSE(res.body, signal);
  },
};
