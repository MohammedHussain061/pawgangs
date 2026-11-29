import { useState, useEffect, useRef, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { AlertCircle, CheckCircle2, Eye, EyeOff, Loader2, MailCheck, Clock } from "lucide-react";
import heroDog from "@/assets/hero-dog.webp";
import { Logo, PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import {
  AUTH_QUERY_KEY,
  ApiError,
  FrontendOAuthConfig,
  forgotPassword,
  formatOAuthErrorMessage,
  getOAuthConfig,
  initiateOAuthLogin,
  loginUser,
  loginWithGoogleCredential,
  registerUser,
  requestEmailVerificationChallenge,
  resetPassword,
  sanitizeRedirectUrl,
  verifyEmailOtp,
} from "@/lib/api";

const PASSWORD_POLICY_ERROR =
  "Password must contain 15–128 characters and cannot contain spaces or whitespace characters.";

function validateNewPasswordPolicy(pwd: string): string | null {
  if (pwd.length < 15 || pwd.length > 128 || /\s/.test(pwd)) {
    return PASSWORD_POLICY_ERROR;
  }
  return null;
}

interface GoogleCredentialResponse {
  credential?: string;
}

interface GoogleAccountsWindow extends Window {
  google?: {
    accounts?: {
      id?: {
        initialize: (cfg: {
          client_id: string;
          callback: (resp: GoogleCredentialResponse) => void;
          cancel_on_tap_outside?: boolean;
        }) => void;
        prompt: (
          cb?: (notification: {
            isNotDisplayed?: () => boolean;
            isSkippedMoment?: () => boolean;
          }) => void,
        ) => void;
      };
    };
  };
}

let googleGsiLoadPromise: Promise<void> | null = null;

function loadGoogleGsiScript(): Promise<void> {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Google Sign-In is only available in the browser."));
  }
  const win = window as GoogleAccountsWindow;
  if (win.google?.accounts?.id) {
    return Promise.resolve();
  }
  if (googleGsiLoadPromise) {
    return googleGsiLoadPromise;
  }
  googleGsiLoadPromise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://accounts.google.com/gsi/client"]',
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => reject(new Error("Failed to load Google Sign-In.")),
        {
          once: true,
        },
      );
      return;
    }
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      googleGsiLoadPromise = null;
      reject(new Error("Failed to load Google Sign-In."));
    };
    document.head.appendChild(script);
  });
  return googleGsiLoadPromise;
}

type SignInSearch = {
  mode?: "register" | "verify" | "forgot" | "reset";
  redirect?: string;
  challenge_id?: string;
  email?: string;
  token?: string;
  error?: string;
};

export const Route = createFileRoute("/sign-in")({
  validateSearch: (search: Record<string, unknown>): SignInSearch => {
    const result: SignInSearch = {};
    if (
      search["mode"] === "register" ||
      search["mode"] === "verify" ||
      search["mode"] === "forgot" ||
      search["mode"] === "reset"
    ) {
      result.mode = search["mode"];
    }

    const safeRedirect = sanitizeRedirectUrl(search["redirect"]);
    if (safeRedirect) {
      result.redirect = safeRedirect;
    }

    if (typeof search["challenge_id"] === "string" && search["challenge_id"].trim()) {
      result.challenge_id = search["challenge_id"].trim();
    }

    if (typeof search["email"] === "string" && search["email"].trim()) {
      result.email = search["email"].trim();
    }

    if (typeof search["token"] === "string" && search["token"].trim()) {
      result.token = search["token"].trim();
    }

    if (typeof search["error"] === "string" && search["error"].trim()) {
      result.error = search["error"].trim();
    }

    return result;
  },
  head: () => ({
    meta: [
      { title: "Sign in — Pawgangs" },
      {
        name: "description",
        content: "Sign in to manage your pet's Pawgangs tag, profile and privacy settings.",
      },
      { property: "og:title", content: "Sign in — Pawgangs" },
      {
        property: "og:description",
        content: "Manage your pet's Pawgangs tag, profile and privacy settings.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: SignInPage,
});

const fieldClass =
  "h-12 w-full rounded-xl border border-input bg-card px-4 text-[15px] text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-4 focus:ring-primary/15";

const EMAIL_FORMAT_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function normalizeEmail(raw: string): string {
  return raw.trim().toLowerCase();
}

function SignInPage() {
  const search = Route.useSearch();
  const isRegister = search.mode === "register";
  const isVerify = search.mode === "verify";
  const isForgot = search.mode === "forgot";
  const isReset = search.mode === "reset";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  // Form states
  const [email, setEmail] = useState(search.email ?? "");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [resetToken, setResetToken] = useState(search.token ?? "");
  const [showPw, setShowPw] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [isAdultConfirmed, setIsAdultConfirmed] = useState(false);
  const [agreeToTerms, setAgreeToTerms] = useState(false);

  // Email verification state
  const [challengeId, setChallengeId] = useState(search.challenge_id ?? "");
  const [otpCode, setOtpCode] = useState("");
  const [isResending, setIsResending] = useState(false);

  // Status feedback
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [needsVerificationEmail, setNeedsVerificationEmail] = useState<string | null>(null);
  const [retryAfterSeconds, setRetryAfterSeconds] = useState<number | null>(null);

  // In-flight request lock to prevent duplicate submissions
  const inFlightRef = useRef(false);

  // OAuth provider status & loading state
  const [oauthConfig, setOauthConfig] = useState<FrontendOAuthConfig>({
    google_enabled: false,
    apple_enabled: false,
  });
  const [oauthLoadingProvider, setOauthLoadingProvider] = useState<"google" | "apple" | null>(null);

  // Fetch available OAuth providers on mount
  useEffect(() => {
    let isMounted = true;
    getOAuthConfig().then((cfg) => {
      if (isMounted) {
        setOauthConfig(cfg);
      }
    });
    return () => {
      isMounted = false;
    };
  }, []);

  // Sync state if search params change or if a reset token is passed in URL fragment (#token=...)
  useEffect(() => {
    if (search.email) setEmail(search.email);
    if (search.challenge_id) setChallengeId(search.challenge_id);
    if (search.token) setResetToken(search.token);
    if (typeof window !== "undefined" && window.location.hash) {
      const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
      const hashToken = hashParams.get("token")?.trim();
      if (hashToken) {
        setResetToken(hashToken);
        window.history.replaceState(
          null,
          "",
          `${window.location.pathname}${window.location.search}`,
        );
      }
    }
    if (search.error) {
      setErrorMessage(formatOAuthErrorMessage(search.error));
    }
  }, [search.email, search.challenge_id, search.token, search.error]);

  async function handleOAuthClick(provider: "google" | "apple") {
    if (provider !== "google" || oauthLoadingProvider || isLoading) return;
    setErrorMessage(null);
    setSuccessMessage(null);

    if (isRegister && (!isAdultConfirmed || !agreeToTerms)) {
      setErrorMessage(
        "Please confirm you are 18+ and accept the Terms of Service and Privacy Policy before signing up with Google.",
      );
      return;
    }

    const googleClientId =
      (import.meta.env["VITE_GOOGLE_CLIENT_ID"] as string | undefined)?.trim() ||
      oauthConfig.google_client_id ||
      "";

    if (!googleClientId) {
      if (oauthConfig.google_enabled) {
        setOauthLoadingProvider("google");
        initiateOAuthLogin("google", search.redirect);
        return;
      }
      setErrorMessage(
        "Google Sign-In is not configured on this environment. Please sign in with your email and password.",
      );
      return;
    }

    setOauthLoadingProvider("google");
    try {
      await loadGoogleGsiScript();
      const win = window as GoogleAccountsWindow;
      const gsi = win.google?.accounts?.id;
      if (!gsi) {
        throw new Error("Google Identity Services did not initialize.");
      }

      gsi.initialize({
        client_id: googleClientId,
        callback: async (resp: GoogleCredentialResponse) => {
          if (!resp.credential) {
            setOauthLoadingProvider(null);
            setErrorMessage("Google Sign-In was cancelled or did not return a credential.");
            return;
          }
          try {
            await loginWithGoogleCredential({
              credential: resp.credential,
              is_adult_confirmed: isAdultConfirmed,
              ...(isAdultConfirmed && agreeToTerms ? { consent_version: "v1.0" } : {}),
            });
            await queryClient.invalidateQueries({ queryKey: AUTH_QUERY_KEY });
            await navigate({ to: search.redirect || "/dashboard" });
          } catch (err: unknown) {
            if (err instanceof ApiError) {
              setErrorMessage(err.message);
            } else {
              setErrorMessage("Unable to complete Google Sign-In. Please try again.");
            }
          } finally {
            setOauthLoadingProvider(null);
          }
        },
      });

      gsi.prompt((notification) => {
        if (notification.isNotDisplayed?.() || notification.isSkippedMoment?.()) {
          setOauthLoadingProvider(null);
          setErrorMessage(
            "Google Sign-In prompt was dismissed or blocked by browser settings. Please try again.",
          );
        }
      });
    } catch (err: unknown) {
      setOauthLoadingProvider(null);
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Unable to load Google Sign-In. Please try again later.",
      );
    }
  }

  const passwordMismatch =
    (isRegister || isReset) && confirmPassword.length > 0 && password !== confirmPassword;

  async function handleResendVerification() {
    const targetEmail = normalizeEmail(email || search.email || "");
    if (!targetEmail || !EMAIL_FORMAT_RE.test(targetEmail)) {
      setErrorMessage("Please enter a valid registered email address to resend verification.");
      return;
    }

    setIsResending(true);
    setErrorMessage(null);
    try {
      const res = await requestEmailVerificationChallenge({ email: targetEmail });
      setSuccessMessage(
        res.message || "A new verification email has been sent if the account exists.",
      );
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 429) {
        setErrorMessage("Please wait a minute before requesting another verification email.");
      } else {
        setErrorMessage("Unable to request verification email right now. Please try again later.");
      }
    } finally {
      setIsResending(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (isLoading || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    setNeedsVerificationEmail(null);
    setRetryAfterSeconds(null);

    // MODE 1: Verify OTP
    if (isVerify) {
      const trimmedChallengeId = challengeId.trim();
      const trimmedOtp = otpCode.trim();

      if (!trimmedChallengeId) {
        setErrorMessage(
          "Please provide the verification challenge ID from your verification link.",
        );
        return;
      }
      if (!/^\d{6}$/.test(trimmedOtp)) {
        setErrorMessage("Please enter the 6-digit numeric verification code.");
        inFlightRef.current = false;
        setIsLoading(false);
        return;
      }

      try {
        const res = await verifyEmailOtp({
          challenge_id: trimmedChallengeId,
          otp: trimmedOtp,
        });

        setSuccessMessage(res.message || "Account activated successfully! You can now sign in.");
        // Clear OTP and switch to sign in mode
        setOtpCode("");
        await navigate({
          to: "/sign-in",
          search: search.redirect ? { redirect: search.redirect } : {},
        });
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          if (err.status === 400) {
            setErrorMessage(
              "Invalid or expired verification code. Please check your code or request a new one.",
            );
          } else if (err.status === 429) {
            const retryAfter = err.headers?.["Retry-After"];
            if (retryAfter) {
              const seconds = parseInt(retryAfter, 10);
              if (!isNaN(seconds) && seconds > 0) {
                setRetryAfterSeconds(seconds);
                const minutes = Math.ceil(seconds / 60);
                if (minutes >= 2) {
                  setErrorMessage(`Too many incorrect attempts. Please wait ${minutes} minute${minutes > 1 ? "s" : ""} before trying again.`);
                } else {
                  setErrorMessage(`Too many incorrect attempts. Please wait ${seconds} second${seconds > 1 ? "s" : ""} before trying again.`);
                }
              } else {
                setErrorMessage("Too many incorrect attempts. Please wait before trying again.");
              }
            } else {
              setErrorMessage("Too many incorrect attempts. Please wait before trying again.");
            }
          } else {
            setErrorMessage(err.message || "Verification failed.");
          }
        } else {
          setErrorMessage("Failed to verify code. Please check your connection.");
        }
      } finally {
        inFlightRef.current = false;
        setIsLoading(false);
      }
      return;
    }

    // MODE 1B: Forgot Password
    if (isForgot) {
      const trimmedEmail = normalizeEmail(email);
      if (!trimmedEmail || !EMAIL_FORMAT_RE.test(trimmedEmail)) {
        setErrorMessage("Please enter a valid account email address.");
        inFlightRef.current = false;
        setIsLoading(false);
        return;
      }
      try {
        const res = await forgotPassword(trimmedEmail);
        setSuccessMessage(res.message);
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 429) {
          // Read Retry-After header for human-readable cooldown
          const retryAfter = err.headers?.["Retry-After"];
          if (retryAfter) {
            const seconds = parseInt(retryAfter, 10);
            if (!isNaN(seconds) && seconds > 0) {
              setRetryAfterSeconds(seconds);
              const minutes = Math.ceil(seconds / 60);
              if (minutes >= 2) {
                setErrorMessage(`Too many requests. Please wait ${minutes} minute${minutes > 1 ? "s" : ""} before trying again.`);
              } else {
                setErrorMessage(`Too many requests. Please wait ${seconds} second${seconds > 1 ? "s" : ""} before trying again.`);
              }
            } else {
              setErrorMessage("Too many password reset requests. Please wait before trying again.");
            }
          } else {
            setErrorMessage("Too many password reset requests. Please wait before trying again.");
          }
        } else {
          setErrorMessage("Unable to process password reset request right now.");
        }
      } finally {
        inFlightRef.current = false;
        setIsLoading(false);
      }
      return;
    }

    // MODE 1C: Reset Password with token
    if (isReset) {
      const trimmedToken = resetToken.trim();
      if (trimmedToken.length < 16) {
        setErrorMessage("Please enter the full reset token from your reset instructions.");
        return;
      }
      const pwdError = validateNewPasswordPolicy(password);
      if (pwdError) {
        setErrorMessage(pwdError);
        return;
      }
      if (password !== confirmPassword) {
        setErrorMessage("Passwords do not match.");
        return;
      }
      setIsLoading(true);
      try {
        const res = await resetPassword({
          token: trimmedToken,
          new_password: password,
          confirm_password: confirmPassword,
        });
        setPassword("");
        setConfirmPassword("");
        setSuccessMessage(res.message);
        await navigate({
          to: "/sign-in",
          search: search.redirect ? { redirect: search.redirect } : {},
        });
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          setErrorMessage(err.message || "Invalid or expired reset token.");
        } else {
          setErrorMessage("Unable to reset password right now.");
        }
      } finally {
        inFlightRef.current = false;
        setIsLoading(false);
      }
      return;
    }

    // Common email validation
    const trimmedEmail = normalizeEmail(email);
    if (!trimmedEmail || !EMAIL_FORMAT_RE.test(trimmedEmail)) {
      setErrorMessage("Please enter a valid email address.");
      return;
    }

    // MODE 2: Register User
    if (isRegister) {
      const pwdError = validateNewPasswordPolicy(password);
      if (pwdError) {
        setErrorMessage(pwdError);
        return;
      }
      if (password !== confirmPassword) {
        setErrorMessage("Passwords do not match.");
        return;
      }
      if (!isAdultConfirmed) {
        setErrorMessage("You must confirm that you are at least 18 years old.");
        return;
      }
      if (!agreeToTerms) {
        setErrorMessage("You must agree to the Terms of Service and Privacy Policy.");
        inFlightRef.current = false;
        setIsLoading(false);
        return;
      }

      try {
        const response = await registerUser({
          email: trimmedEmail,
          password,
          is_adult_confirmed: true,
          consent_version: "v1.0",
        });

        setSuccessMessage(
          response.message ||
            "Account created! Please check your email for your verification code.",
        );
        setPassword("");
        setConfirmPassword("");
        setNeedsVerificationEmail(trimmedEmail);
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          if (err.status === 409) {
            setErrorMessage("An account with this email already exists. Please sign in instead.");
          } else if (err.status === 429) {
            const retryAfter = err.headers?.["Retry-After"];
            if (retryAfter) {
              const seconds = parseInt(retryAfter, 10);
              if (!isNaN(seconds) && seconds > 0) {
                setRetryAfterSeconds(seconds);
                const minutes = Math.ceil(seconds / 60);
                if (minutes >= 2) {
                  setErrorMessage(`Too many registration attempts. Please wait ${minutes} minute${minutes > 1 ? "s" : ""} before trying again.`);
                } else {
                  setErrorMessage(`Too many registration attempts. Please wait ${seconds} second${seconds > 1 ? "s" : ""} before trying again.`);
                }
              } else {
                setErrorMessage("Too many registration attempts. Please try again later.");
              }
            } else {
              setErrorMessage("Too many registration attempts. Please try again later.");
            }
          } else {
            setErrorMessage(err.message || "Failed to create account. Please check your details.");
          }
        } else {
          setErrorMessage("An unexpected error occurred. Please try again.");
        }
      } finally {
        inFlightRef.current = false;
        setIsLoading(false);
      }
      return;
    }

    // MODE 3: Sign In
    if (!password) {
      setErrorMessage("Please enter your password.");
      inFlightRef.current = false;
      setIsLoading(false);
      return;
    }

    try {
      await loginUser({
        email: trimmedEmail,
        password,
        remember_me: rememberMe,
      });

      // Invalidate auth query so components fetch fresh user session
      await queryClient.invalidateQueries({ queryKey: AUTH_QUERY_KEY });

      const safeTarget = sanitizeRedirectUrl(search.redirect) ?? "/dashboard";
      await navigate({ to: safeTarget });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          const msg = err.message || "Invalid email or password.";
          setErrorMessage(msg);
          if (
            msg.toLowerCase().includes("not active") ||
            msg.toLowerCase().includes("verify your email")
          ) {
            setNeedsVerificationEmail(trimmedEmail);
          }
        } else if (err.status === 429) {
          const retryAfter = err.headers?.["Retry-After"];
          if (retryAfter) {
            const seconds = parseInt(retryAfter, 10);
            if (!isNaN(seconds) && seconds > 0) {
              setRetryAfterSeconds(seconds);
              const minutes = Math.ceil(seconds / 60);
              if (minutes >= 2) {
                setErrorMessage(`Too many sign-in attempts. Please wait ${minutes} minute${minutes > 1 ? "s" : ""} before trying again.`);
              } else {
                setErrorMessage(`Too many sign-in attempts. Please wait ${seconds} second${seconds > 1 ? "s" : ""} before trying again.`);
              }
            } else {
              setErrorMessage("Too many sign-in attempts. Please wait before trying again.");
            }
          } else {
            setErrorMessage("Too many sign-in attempts. Please wait before trying again.");
          }
        } else {
          setErrorMessage(err.message || "Sign-in failed. Please try again.");
        }
      } else {
        setErrorMessage("Unable to connect to the server. Please check your internet connection.");
      }
    } finally {
      inFlightRef.current = false;
      setIsLoading(false);
    }
  }

  const pageTitle = isVerify
    ? "Verify your email."
    : isForgot
      ? "Reset your password."
      : isReset
        ? "Choose a new password."
        : isRegister
          ? "Welcome to the family."
          : "Hello, pet parent.";

  const pageSubtitle = isVerify
    ? "Enter the 6-digit verification code sent to your email."
    : isForgot
      ? "Enter your account email to request password reset instructions."
      : isReset
        ? "Enter your reset token and choose a new 15+ character password."
        : isRegister
          ? "Create your account to register your pet’s Pawgangs tag."
          : "Sign in to look after your pet’s tag and details.";

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col px-6 py-8 sm:px-12 lg:px-20">
        <Logo />
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12">
          <h1 className="font-serif text-4xl font-normal tracking-[-0.01em] text-foreground">
            {pageTitle}
          </h1>
          <p className="mt-3 text-muted-foreground">{pageSubtitle}</p>

          {!isVerify && !isForgot && !isReset && (
            <>
              {/* Social Sign-in Buttons */}
              <div className="mt-8 grid gap-3">
                <button
                  type="button"
                  data-testid="google-signin-button"
                  onClick={() => handleOAuthClick("google")}
                  disabled={oauthLoadingProvider !== null || isLoading}
                  aria-busy={oauthLoadingProvider === "google"}
                  className="flex h-12 items-center justify-center gap-3 rounded-xl border border-input bg-card px-4 text-[15px] font-medium text-foreground transition-all hover:bg-muted/50 hover:border-foreground/20 focus:outline-none focus:ring-4 focus:ring-primary/15 disabled:cursor-not-allowed disabled:opacity-70"
                >
                  {oauthLoadingProvider === "google" ? (
                    <>
                      <Loader2 className="size-4 animate-spin text-muted-foreground" />
                      <span>Signing in with Google...</span>
                    </>
                  ) : (
                    <>
                      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
                        <path
                          fill="#4285F4"
                          d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z"
                        />
                        <path
                          fill="#34A853"
                          d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z"
                        />
                        <path
                          fill="#FBBC05"
                          d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332z"
                        />
                        <path
                          fill="#EA4335"
                          d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z"
                        />
                      </svg>
                      <span>{isRegister ? "Sign up with Google" : "Continue with Google"}</span>
                    </>
                  )}
                </button>

                <button
                  type="button"
                  data-testid="apple-signin-button"
                  disabled
                  aria-disabled="true"
                  title="Sign in with Apple — Coming Soon"
                  className="flex h-12 cursor-not-allowed items-center justify-center gap-3 rounded-xl bg-ink/60 text-[15px] font-medium text-background opacity-70"
                >
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 24 24"
                    fill="currentColor"
                    aria-hidden="true"
                  >
                    <path d="M17.05 20.28c-.98.95-2.05.8-3.08.35-1.09-.46-2.09-.48-3.24 0-1.44.62-2.2.44-3.06-.35C2.79 15.25 3.51 7.59 9.05 7.31c1.35.07 2.29.74 3.08.8 1.18-.24 2.31-.93 3.57-.84 1.51.12 2.65.72 3.4 1.8-3.12 1.87-2.38 5.98.48 7.13-.57 1.5-1.31 2.99-2.53 4.08zM12.03 7.25c-.15-2.23 1.66-4.07 3.74-4.25.29 2.58-2.34 4.5-3.74 4.25z" />
                  </svg>
                  Sign in with Apple{" "}
                  <span className="text-xs text-background/80">— Coming Soon</span>
                </button>
              </div>

              <div
                className="my-6 flex items-center gap-4 text-xs font-medium tracking-[0.14em] text-muted-foreground"
                role="separator"
              >
                <span className="h-px flex-1 bg-border" /> OR{" "}
                <span className="h-px flex-1 bg-border" />
              </div>
            </>
          )}

          {/* Feedback alerts */}
          {errorMessage && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-3 rounded-xl border border-destructive/20 bg-destructive/10 p-3.5 text-sm text-destructive"
            >
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <div className="flex-1">
                <p>{errorMessage}</p>
                {needsVerificationEmail && (
                  <div className="mt-2.5">
                    <Link
                      to="/sign-in"
                      search={{
                        mode: "verify",
                        email: needsVerificationEmail,
                        ...(search.redirect ? { redirect: search.redirect } : {}),
                      }}
                      className="inline-flex items-center gap-1.5 font-semibold text-destructive underline underline-offset-4 hover:opacity-80"
                    >
                      <MailCheck className="size-4" /> Enter verification code &rarr;
                    </Link>
                  </div>
                )}
              </div>
            </div>
          )}

          {successMessage && (
            <div
              role="status"
              className="mb-4 flex items-start gap-3 rounded-xl border border-emerald-500/20 bg-emerald-500/10 p-3.5 text-sm text-emerald-800 dark:text-emerald-300"
            >
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" />
              <div className="flex-1">
                <p>{successMessage}</p>
                {needsVerificationEmail && (
                  <div className="mt-2.5">
                    <Link
                      to="/sign-in"
                      search={{
                        mode: "verify",
                        email: needsVerificationEmail,
                        ...(search.redirect ? { redirect: search.redirect } : {}),
                      }}
                      className="inline-flex items-center gap-1.5 font-semibold text-emerald-800 dark:text-emerald-300 underline underline-offset-4 hover:opacity-80"
                    >
                      <MailCheck className="size-4" /> Enter 6-digit verification code &rarr;
                    </Link>
                  </div>
                )}
              </div>
            </div>
          )}

          {retryAfterSeconds && retryAfterSeconds > 0 && (
            <div
              role="status"
              className="mb-4 flex items-start gap-3 rounded-xl border border-amber-500/20 bg-amber-500/10 p-3.5 text-sm text-amber-800 dark:text-amber-300"
              aria-live="polite"
            >
              <Clock className="mt-0.5 size-4 shrink-0 text-amber-600" />
              <div className="flex-1">
                <p>
                  Please wait {Math.ceil(retryAfterSeconds / 60)} minute{Math.ceil(retryAfterSeconds / 60) > 1 ? "s" : ""} before trying again.
                </p>
              </div>
            </div>
          )}

          {/* FORM */}
          <form onSubmit={onSubmit} className="grid gap-4">
            {isVerify ? (
              // EMAIL VERIFICATION FORM
              <>
                <div>
                  <label htmlFor="challenge-id" className="text-sm font-medium text-foreground">
                    Verification Challenge ID
                  </label>
                  <input
                    id="challenge-id"
                    type="text"
                    required
                    value={challengeId}
                    onChange={(e) => setChallengeId(e.target.value)}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5 font-mono text-xs`}
                    placeholder="e.g. 123e4567-e89b-12d3-a456-426614174000"
                  />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Provided in your registration or email link.
                  </p>
                </div>

                <div>
                  <label htmlFor="otp-code" className="text-sm font-medium text-foreground">
                    6-digit verification code
                  </label>
                  <input
                    id="otp-code"
                    type="text"
                    inputMode="numeric"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    required
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5 tracking-widest text-center font-mono text-lg font-bold`}
                    placeholder="123456"
                    autoFocus
                  />
                </div>

                <div className="flex items-center justify-between text-xs text-muted-foreground pt-1">
                  <span>Didn't receive a code?</span>
                  <button
                    type="button"
                    disabled={isResending}
                    onClick={handleResendVerification}
                    className="font-semibold text-ink underline underline-offset-2 hover:opacity-80 disabled:opacity-50"
                  >
                    {isResending ? "Resending..." : "Resend code"}
                  </button>
                </div>

                <Button type="submit" size="lg" disabled={isLoading} className="mt-2 w-full">
                  {isLoading ? (
                    <span className="flex items-center gap-2">
                      <Loader2 className="size-4 animate-spin" /> Verifying code...
                    </span>
                  ) : (
                    "Verify & activate account"
                  )}
                </Button>
              </>
            ) : isForgot ? (
              <>
                <div>
                  <label htmlFor="email" className="text-sm font-medium text-foreground">
                    Email address
                  </label>
                  <input
                    id="email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5`}
                    placeholder="you@example.com"
                    autoComplete="email"
                  />
                </div>
                <Button type="submit" size="lg" disabled={isLoading} className="mt-2 w-full">
                  {isLoading ? (
                    <span className="flex items-center gap-2">
                      <Loader2 className="size-4 animate-spin" /> Requesting reset...
                    </span>
                  ) : (
                    "Request password reset"
                  )}
                </Button>
                <div className="text-center text-xs text-muted-foreground">
                  <Link
                    to="/sign-in"
                    search={{
                      mode: "reset",
                      ...(search.redirect ? { redirect: search.redirect } : {}),
                    }}
                    className="font-semibold text-ink underline underline-offset-4"
                  >
                    Already have a reset token? Enter it here
                  </Link>
                </div>
              </>
            ) : isReset ? (
              <>
                <div>
                  <label htmlFor="reset-token" className="text-sm font-medium text-foreground">
                    Reset token
                  </label>
                  <input
                    id="reset-token"
                    type="text"
                    required
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5 font-mono text-xs`}
                    placeholder="Paste your password reset token"
                  />
                </div>
                <div>
                  <label htmlFor="password" className="text-sm font-medium text-foreground">
                    New password
                  </label>
                  <input
                    id="password"
                    type={showPw ? "text" : "password"}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5`}
                    placeholder="At least 15 characters"
                    maxLength={128}
                    autoComplete="new-password"
                  />
                </div>
                <div>
                  <label htmlFor="confirm-password" className="text-sm font-medium text-foreground">
                    Confirm new password
                  </label>
                  <input
                    id="confirm-password"
                    type={showPw ? "text" : "password"}
                    required
                    value={confirmPassword}
                    onChange={(e) => {
                      setConfirmPassword(e.target.value);
                      if (errorMessage === "Passwords do not match.") setErrorMessage(null);
                    }}
                    disabled={isLoading}
                    aria-invalid={passwordMismatch}
                    aria-describedby={passwordMismatch ? "confirm-password-error" : undefined}
                    className={`${fieldClass} mt-1.5`}
                    placeholder="Re-enter your new password"
                    maxLength={128}
                    autoComplete="new-password"
                  />
                  {passwordMismatch && (
                    <p
                      id="confirm-password-error"
                      role="alert"
                      className="mt-1 text-xs font-medium text-destructive"
                    >
                      Passwords do not match.
                    </p>
                  )}
                </div>
                <Button type="submit" size="lg" disabled={isLoading} className="mt-2 w-full">
                  {isLoading ? (
                    <span className="flex items-center gap-2">
                      <Loader2 className="size-4 animate-spin" /> Resetting password...
                    </span>
                  ) : (
                    "Reset password"
                  )}
                </Button>
              </>
            ) : (
              // LOGIN OR REGISTER FORM
              <>
                <div>
                  <label htmlFor="email" className="text-sm font-medium text-foreground">
                    Email address
                  </label>
                  <input
                    id="email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={isLoading}
                    className={`${fieldClass} mt-1.5`}
                    placeholder="you@example.com"
                    autoComplete="email"
                  />
                </div>

                <div>
                  <label htmlFor="password" className="text-sm font-medium text-foreground">
                    Password
                  </label>
                  <div className="relative mt-1.5">
                    <input
                      id="password"
                      type={showPw ? "text" : "password"}
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      disabled={isLoading}
                      className={`${fieldClass} pr-12`}
                      placeholder={isRegister ? "At least 15 characters" : "Your password"}
                      maxLength={128}
                      autoComplete={isRegister ? "new-password" : "current-password"}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPw((v) => !v)}
                      aria-label={showPw ? "Hide password" : "Show password"}
                      aria-pressed={showPw}
                      className="absolute right-2 top-1/2 grid size-9 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground hover:text-ink"
                    >
                      {showPw ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                    </button>
                  </div>
                  {isRegister && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      Must be 15–128 characters. Spaces and special characters are allowed.
                    </p>
                  )}
                </div>

                {isRegister && (
                  <>
                    <div>
                      <label
                        htmlFor="confirm-password"
                        className="text-sm font-medium text-foreground"
                      >
                        Confirm password
                      </label>
                      <input
                        id="confirm-password"
                        type={showPw ? "text" : "password"}
                        required
                        value={confirmPassword}
                        onChange={(e) => {
                          setConfirmPassword(e.target.value);
                          if (errorMessage === "Passwords do not match.") setErrorMessage(null);
                        }}
                        disabled={isLoading}
                        aria-invalid={passwordMismatch}
                        aria-describedby={passwordMismatch ? "confirm-password-error" : undefined}
                        className={`${fieldClass} mt-1.5`}
                        placeholder="Re-enter your password"
                        maxLength={128}
                        autoComplete="new-password"
                      />
                      {passwordMismatch && (
                        <p
                          id="confirm-password-error"
                          role="alert"
                          className="mt-1 text-xs font-medium text-destructive"
                        >
                          Passwords do not match.
                        </p>
                      )}
                    </div>
                    <div className="space-y-3 pt-1">
                      <label className="flex items-start gap-2.5 text-xs text-foreground leading-normal cursor-pointer">
                        <input
                          type="checkbox"
                          checked={isAdultConfirmed}
                          onChange={(e) => setIsAdultConfirmed(e.target.checked)}
                          disabled={isLoading}
                          className="mt-0.5 size-4 accent-primary rounded"
                        />
                        <span>I confirm that I am at least 18 years of age.</span>
                      </label>

                      <label className="flex items-start gap-2.5 text-xs text-foreground leading-normal cursor-pointer">
                        <input
                          type="checkbox"
                          checked={agreeToTerms}
                          onChange={(e) => setAgreeToTerms(e.target.checked)}
                          disabled={isLoading}
                          className="mt-0.5 size-4 accent-primary rounded"
                        />
                        <span>
                          I agree to the{" "}
                          <Link to="/terms" className="font-semibold underline underline-offset-2">
                            Terms of Service
                          </Link>{" "}
                          and{" "}
                          <Link
                            to="/privacy"
                            className="font-semibold underline underline-offset-2"
                          >
                            Privacy Policy
                          </Link>
                          .
                        </span>
                      </label>
                    </div>
                  </>
                )}

                {!isRegister && (
                  <div className="flex items-center justify-between text-sm">
                    <label className="flex items-center gap-2 text-foreground cursor-pointer">
                      <input
                        type="checkbox"
                        checked={rememberMe}
                        onChange={(e) => setRememberMe(e.target.checked)}
                        disabled={isLoading}
                        className="size-4 accent-primary rounded"
                      />
                      Keep me signed in
                    </label>
                    <Link
                      to="/sign-in"
                      search={{
                        mode: "forgot",
                        ...(search.redirect ? { redirect: search.redirect } : {}),
                      }}
                      onClick={() => {
                        setErrorMessage(null);
                        setSuccessMessage(null);
                      }}
                      className="font-medium text-ink hover:underline"
                    >
                      Forgot password?
                    </Link>
                  </div>
                )}

                <Button type="submit" size="lg" disabled={isLoading} className="mt-2 w-full">
                  {isLoading ? (
                    <span className="flex items-center gap-2">
                      <Loader2 className="size-4 animate-spin" />
                      {isRegister ? "Creating account..." : "Signing in..."}
                    </span>
                  ) : isRegister ? (
                    "Create account"
                  ) : (
                    "Sign in"
                  )}
                </Button>
              </>
            )}
          </form>

          {/* Mode switch links */}
          <div className="mt-8 text-center text-sm text-muted-foreground">
            {isVerify || isForgot || isReset ? (
              <p>
                Back to{" "}
                <Link
                  to="/sign-in"
                  search={search.redirect ? { redirect: search.redirect } : {}}
                  onClick={() => {
                    setErrorMessage(null);
                    setSuccessMessage(null);
                  }}
                  className="font-semibold text-ink underline-offset-4 hover:underline"
                >
                  Sign in
                </Link>
              </p>
            ) : isRegister ? (
              <p>
                Already have an account?{" "}
                <Link
                  to="/sign-in"
                  search={search.redirect ? { redirect: search.redirect } : {}}
                  onClick={() => {
                    setErrorMessage(null);
                    setSuccessMessage(null);
                  }}
                  className="font-semibold text-ink underline-offset-4 hover:underline"
                >
                  Sign in
                </Link>
              </p>
            ) : (
              <p>
                New to Pawgangs?{" "}
                <Link
                  to="/sign-in"
                  search={{
                    mode: "register",
                    ...(search.redirect ? { redirect: search.redirect } : {}),
                  }}
                  onClick={() => {
                    setErrorMessage(null);
                    setSuccessMessage(null);
                  }}
                  className="font-semibold text-ink underline-offset-4 hover:underline"
                >
                  Create an account
                </Link>
              </p>
            )}
          </div>
        </div>
      </div>

      <div className="bg-hero relative hidden flex-col items-center justify-center overflow-hidden px-12 text-center lg:flex">
        <div
          className="absolute -bottom-40 -left-40 size-[440px] rounded-full bg-accent/70"
          aria-hidden
        />
        <div className="relative">
          <div className="mx-auto h-24 w-3.5 rounded-b bg-primary" />
          <div className="mx-auto -mt-1 grid size-52 origin-[50%_-96px] animate-sway place-items-center rounded-full border-[10px] border-card bg-card shadow-float ring-2 ring-accent">
            <img src={heroDog} alt="" className="size-full rounded-full object-cover object-top" />
          </div>
          <span className="absolute -right-6 top-32 grid size-14 place-items-center rounded-full bg-primary text-primary-foreground shadow-lift">
            <PawMark className="size-6" />
          </span>
        </div>
        <p className="relative mx-auto mt-12 max-w-sm font-serif text-3xl leading-snug text-foreground">
          Fresh water, a soft bed, and a tag that always finds the way home.
        </p>
        <p className="relative mt-3 text-muted-foreground">
          Because every wag deserves a happy ending.
        </p>
      </div>
    </div>
  );
}
