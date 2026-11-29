/**
 * Authentication Service for Furrever Web Application.
 *
 * Provides typed functions for:
 * - User registration (`POST /api/v1/auth/register`)
 * - Email verification challenge request (`POST /api/v1/auth/email/verification-challenges`)
 * - Email verification OTP submission (`POST /api/v1/auth/email/verify`)
 * - Web cookie-based login (`POST /api/v1/auth/web/login`)
 * - Session refresh with in-flight deduplication (`POST /api/v1/auth/web/refresh`)
 * - Current user status retrieval (`GET /api/v1/auth/me`)
 * - Web cookie logout (`POST /api/v1/auth/web/logout`)
 * - Open-redirect destination sanitization
 *
 * Security:
 * - All tokens are stored in HttpOnly cookies managed by the browser.
 * - Zero token storage in localStorage or sessionStorage.
 * - Strict same-origin path validation for redirects.
 */

import { apiClient, type ApiClient } from "./client";
import { ApiError } from "./errors";
import type { components } from "./types";

export type UserStatus = components["schemas"]["UserStatusResponse"];
export type RegisterRequest = components["schemas"]["RegisterRequest"];
export type RegisterResponse = components["schemas"]["RegisterResponse"];
export type WebLoginRequest = components["schemas"]["WebLoginRequest"];
export type EmailVerificationRequest = components["schemas"]["EmailVerificationRequest"];
export type EmailVerificationResponse = components["schemas"]["EmailVerificationResponse"];
export type EmailChallengeRequest = components["schemas"]["EmailChallengeRequest"];
export type EmailChallengeResponse = components["schemas"]["EmailChallengeResponse"];

export interface WebLoginCredentials {
  email: string;
  password: string;
  remember_me?: boolean;
}

export interface WebLoginResponse {
  status: string;
  email: string;
  user: {
    id: string;
    email: string;
  };
  message: string;
}

export interface FrontendOAuthConfig {
  google_enabled: boolean;
  google_client_id?: string | null;
  apple_enabled: boolean;
}

export interface GoogleCredentialPayload {
  credential: string;
  nonce?: string;
  is_adult_confirmed?: boolean;
  consent_version?: string;
}

export const AUTH_QUERY_KEY = ["auth", "me"] as const;

// In-flight refresh promise deduplication
let inFlightRefreshPromise: Promise<boolean> | null = null;

/**
 * Strict validator for redirect destination URLs.
 *
 * Rejects:
 * - Protocol-relative URLs (e.g. `//external.example`, `///external.example`)
 * - Absolute external URLs (e.g. `https://external.example`, `http://...`)
 * - Backslash-based bypasses (e.g. `/\external.example`, `\\external.example`, `/\`)
 * - Dangerous schemes (e.g. `javascript:`, `data:`, `vbscript:`)
 * - Non-string inputs or control characters
 *
 * Accepts ONLY safe, application-relative same-origin paths starting with `/`.
 */
export function sanitizeRedirectUrl(url: unknown): string | undefined {
  if (typeof url !== "string") {
    return undefined;
  }

  const trimmed = url.trim();

  // Must begin with exactly one forward slash, followed by a non-slash, non-backslash character (or end of string)
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return undefined;
  }

  // Reject control characters or newlines
  if (
    Array.from(trimmed).some((ch) => {
      const code = ch.charCodeAt(0);
      return code <= 0x1f || code === 0x7f;
    })
  ) {
    return undefined;
  }

  try {
    const dummyOrigin = "http://localhost";
    const parsed = new URL(trimmed, dummyOrigin);

    // Ensure origin was not spoofed
    if (parsed.origin !== dummyOrigin) {
      return undefined;
    }

    // Ensure protocol was not modified
    if (parsed.protocol !== "http:") {
      return undefined;
    }

    // Ensure pathname still starts with single slash and has no protocol-relative or backslash prefix
    if (
      !parsed.pathname.startsWith("/") ||
      parsed.pathname.startsWith("//") ||
      parsed.pathname.includes("\\")
    ) {
      return undefined;
    }

    // Return the relative pathname + search + hash
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return undefined;
  }
}

/**
 * Register a new owner account.
 * Backend creates account with status "pending" and sends email OTP verification.
 */
export async function registerUser(
  data: RegisterRequest,
  client: ApiClient = apiClient,
): Promise<RegisterResponse> {
  return client.post<RegisterResponse>("/auth/register", data);
}

/**
 * Verify an email verification challenge using 6-digit OTP.
 * On success, activates the account in the database.
 */
export async function verifyEmailOtp(
  data: EmailVerificationRequest,
  client: ApiClient = apiClient,
): Promise<EmailVerificationResponse> {
  return client.post<EmailVerificationResponse>("/auth/email/verify", data);
}

/**
 * Request or resend an email verification challenge.
 * Always returns a generic success message to prevent user enumeration.
 */
export async function requestEmailVerificationChallenge(
  data: EmailChallengeRequest,
  client: ApiClient = apiClient,
): Promise<EmailChallengeResponse> {
  return client.post<EmailChallengeResponse>("/auth/email/verification-challenges", data);
}

/**
 * Log in using email and password.
 * Backend issues HttpOnly access_token and refresh_token cookies.
 */
export async function loginUser(
  credentials: WebLoginCredentials,
  client: ApiClient = apiClient,
): Promise<WebLoginResponse> {
  const payload: WebLoginRequest = {
    email: credentials.email,
    password: credentials.password,
    remember_me: credentials.remember_me ?? false,
  };
  return client.post<WebLoginResponse>("/auth/web/login", payload);
}

/**
 * Attempt to refresh the session using the HttpOnly refresh_token cookie.
 * In-flight requests are deduplicated so concurrent 401s only trigger a single token rotation.
 */
export async function refreshSession(client: ApiClient = apiClient): Promise<boolean> {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }

  inFlightRefreshPromise = (async () => {
    try {
      await client.post<{ status: string }>("/auth/web/refresh");
      return true;
    } catch {
      return false;
    } finally {
      inFlightRefreshPromise = null;
    }
  })();

  return inFlightRefreshPromise;
}

/**
 * Get current authenticated user profile and contact status.
 * Automatically tries to refresh the session once if a 401 Unauthorized is encountered.
 */
export async function getCurrentUser(client: ApiClient = apiClient): Promise<UserStatus | null> {
  try {
    return await client.get<UserStatus>("/auth/me");
  } catch (err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      // Attempt silent refresh
      const refreshed = await refreshSession(client);
      if (refreshed) {
        try {
          return await client.get<UserStatus>("/auth/me");
        } catch {
          return null;
        }
      }
    }
    return null;
  }
}

/**
 * Log out user by revoking server session and clearing cookies.
 * Swallows network / 401 errors so caller can unconditionally proceed with local state cleanup.
 */
export async function logoutUser(client: ApiClient = apiClient): Promise<void> {
  try {
    await client.post<{ status: string }>("/auth/web/logout");
  } catch {
    // Session may already be expired; proceed with local cleanup
  }
}

/**
 * Retrieve public OAuth provider configuration and availability status.
 * Fails safely to all-false if network is unavailable or backend lacks endpoint.
 */
export async function getOAuthConfig(client: ApiClient = apiClient): Promise<FrontendOAuthConfig> {
  try {
    return await client.get<FrontendOAuthConfig>("/config/oauth");
  } catch {
    return {
      google_enabled: false,
      apple_enabled: false,
    };
  }
}

/**
 * Generate full backend OAuth authorization URL with safe destination redirect.
 */
export function getOAuthAuthorizationUrl(
  provider: "google" | "apple",
  redirectPath?: string,
  client: ApiClient = apiClient,
): string {
  const safePath = sanitizeRedirectUrl(redirectPath) ?? "/dashboard";
  let targetUrl: string;
  if (typeof window !== "undefined") {
    targetUrl = new URL(safePath, window.location.origin).toString();
  } else {
    targetUrl = safePath;
  }
  const apiBase = client.getBaseUrl();
  if (provider === "google") {
    return `${apiBase}/auth/google/start?redirect_url=${encodeURIComponent(targetUrl)}`;
  }
  return `${apiBase}/auth/oauth/apple/authorize?redirect_url=${encodeURIComponent(targetUrl)}`;
}

/**
 * Initiate browser redirection to the backend OAuth authorization endpoint.
 */
export function initiateOAuthLogin(
  provider: "google" | "apple",
  redirectPath?: string,
  client: ApiClient = apiClient,
): void {
  if (typeof window !== "undefined") {
    window.location.href = getOAuthAuthorizationUrl(provider, redirectPath, client);
  }
}

export async function loginWithGoogleCredential(
  payload: GoogleCredentialPayload,
  client: ApiClient = apiClient,
): Promise<WebLoginResponse> {
  return client.post<WebLoginResponse>("/auth/oauth/google/credential", payload);
}

/**
 * Translate backend or provider OAuth error codes into user-friendly messages.
 */
export function formatOAuthErrorMessage(errorCode: string): string {
  const code = errorCode.trim();
  if (code === "account_exists_link_required") {
    return "An account with this email already exists. Please sign in with your password to link your account.";
  }
  if (code === "access_denied" || code === "cancelled") {
    return "Social sign-in was cancelled.";
  }
  if (code === "state_expired") {
    return "Your sign-in session expired. Please try again.";
  }
  if (
    code.includes("Google OAuth client ID is not configured") ||
    code === "google_not_configured"
  ) {
    return "Google Sign-In is not currently configured on this environment.";
  }
  if (code.includes("Apple OAuth client ID") || code === "apple_not_configured") {
    return "Apple Sign-In is not currently configured on this environment.";
  }
  if (code === "invalid_callback") {
    return "Sign-in callback was invalid. Please try again.";
  }
  try {
    return decodeURIComponent(code);
  } catch {
    return code;
  }
}

// Register automatic 401 refresh handler on the browser apiClient
apiClient.setUnauthorizedRefreshHandler(() => refreshSession(apiClient));

export interface ForgotPasswordResponse {
  message: string;
}

export interface ResetPasswordPayload {
  token: string;
  new_password: string;
  confirm_password: string;
}

export interface ResetPasswordResponse {
  message: string;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
  confirm_password: string;
}

export interface ChangePasswordResponse {
  message: string;
}

export interface UpdateAccountSettingsPayload {
  is_whatsapp_enabled?: boolean;
  whatsapp_alerts_enabled?: boolean;
}

export interface PhoneChallengeResponse {
  challenge_id: string;
  masked_phone: string;
  cooldown_seconds: number;
  expires_in_seconds: number;
  message: string;
}

export interface PhoneVerifyResponse {
  verified: boolean;
  phone_number: string;
  is_whatsapp_enabled: boolean;
  message: string;
}

export async function forgotPassword(
  email: string,
  client: ApiClient = apiClient,
): Promise<ForgotPasswordResponse> {
  return client.post<ForgotPasswordResponse>("/auth/password/forgot", { email });
}

export async function resetPassword(
  payload: ResetPasswordPayload,
  client: ApiClient = apiClient,
): Promise<ResetPasswordResponse> {
  return client.post<ResetPasswordResponse>("/auth/password/reset", payload);
}

export async function changePassword(
  payload: ChangePasswordPayload,
  client: ApiClient = apiClient,
): Promise<ChangePasswordResponse> {
  return client.post<ChangePasswordResponse>("/auth/password/change", payload);
}

export async function updateAccountSettings(
  payload: UpdateAccountSettingsPayload,
  client: ApiClient = apiClient,
): Promise<UserStatus> {
  return client.patch<UserStatus>("/auth/me", payload);
}

export async function requestPhoneChallenge(
  payload: { phone_number: string; is_whatsapp_enabled: boolean },
  client: ApiClient = apiClient,
): Promise<PhoneChallengeResponse> {
  return client.post<PhoneChallengeResponse>("/auth/phone/challenge", payload);
}

export async function verifyPhoneOtp(
  payload: { challenge_id: string; otp_code: string },
  client: ApiClient = apiClient,
): Promise<PhoneVerifyResponse> {
  return client.post<PhoneVerifyResponse>("/auth/phone/verify", payload);
}

export async function resendPhoneChallenge(
  challengeId: string,
  client: ApiClient = apiClient,
): Promise<PhoneChallengeResponse> {
  return client.post<PhoneChallengeResponse>("/auth/phone/resend", { challenge_id: challengeId });
}

export async function acknowledgePublicDisclosure(
  client: ApiClient = apiClient,
): Promise<Record<string, string>> {
  return client.post<Record<string, string>>("/auth/phone/acknowledge-disclosure");
}

export async function logoutAllSessions(
  client: ApiClient = apiClient,
): Promise<{ status: string; revoked_count: number; message: string }> {
  return client.post("/auth/web/logout-all");
}

export async function getAccountDataExport(
  client: ApiClient = apiClient,
): Promise<Record<string, unknown>> {
  return client.get("/account/data-export");
}