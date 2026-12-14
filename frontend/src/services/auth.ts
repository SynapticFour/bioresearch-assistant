/**
 * Auth service: OIDC status, login redirect, cookie session (no localStorage tokens).
 */

const API_URL =
  typeof import.meta !== "undefined" && import.meta.env?.VITE_API_URL
    ? String(import.meta.env.VITE_API_URL).replace(/\/$/, "")
    : "";

const fetchOpts: RequestInit = { credentials: "include" };

function appLoginPath(): string {
  const base = String(import.meta.env.BASE_URL || "/");
  const trimmed = base.endsWith("/") ? base.slice(0, -1) : base;
  return `${trimmed}/login`;
}

export interface AuthStatusResponse {
  auth_enabled: boolean;
  broker_login?: boolean;
  mode: string;
  oidc_issuer?: string | null;
  ga4gh_passport_support: boolean;
  supported_providers: string[];
  oidc_profile?: string;
  issues_passports?: boolean;
}

export interface AuthUser {
  sub?: string;
  email?: string;
  name?: string;
  roles?: string[];
  passports?: unknown[];
  visas?: unknown[];
  isolation_mode?: "user" | "team" | "open";
  team_id?: string;
  scope?: Record<string, string>;
}

const SILENT_TRIED_KEY = "bra.silentSignInTried";

/** Single sign-on: one silent sign-in attempt per browser tab. */
export function silentSignInTried(): boolean {
  try {
    return sessionStorage.getItem(SILENT_TRIED_KEY) === "1";
  } catch {
    return true;
  }
}

export function markSilentSignInTried(): void {
  try {
    sessionStorage.setItem(SILENT_TRIED_KEY, "1");
  } catch {
    /* private browsing */
  }
}

export const authService = {
  async getStatus(): Promise<AuthStatusResponse> {
    const res = await fetch(`${API_URL}/api/v1/auth/status`, fetchOpts);
    if (!res.ok) throw new Error("Failed to fetch auth status");
    return res.json();
  },

  login(prompt?: "none" | "login"): void {
    this.loginWithProvider("oidc", prompt);
  },

  loginWithProvider(provider: "oidc" | "google" | "microsoft", prompt?: "none" | "login"): void {
    const params = new URLSearchParams({ provider });
    if (prompt) params.set("prompt", prompt);
    window.location.href = `${API_URL}/api/v1/auth/login?${params.toString()}`;
  },

  async logout(): Promise<void> {
    markSilentSignInTried();
    let idpLogoutUrl: string | null = null;
    try {
      const res = await fetch(`${API_URL}/api/v1/auth/logout`, {
        ...fetchOpts,
        method: "POST",
      });
      if (res.ok) {
        const body = (await res.json()) as { idp_logout_url?: string | null };
        idpLogoutUrl = body.idp_logout_url ?? null;
      }
    } finally {
      window.location.href = idpLogoutUrl || appLoginPath();
    }
  },

  async getMe(): Promise<AuthUser | null> {
    const res = await fetch(`${API_URL}/api/v1/auth/me`, fetchOpts);
    if (!res.ok) return null;
    return res.json();
  },
};
