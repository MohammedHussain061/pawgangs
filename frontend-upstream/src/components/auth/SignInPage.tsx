import { useState, type FormEvent, useRef, useCallback, useEffect } from "react";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Eye, EyeOff, Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Separator } from "@/components/ui/separator";
import { Logo, PawMark } from "@/components/site/Logo";
import heroDog from "@/assets/hero-dog.jpg";
import {
  ApiError,
  forgotPassword,
  formatOAuthErrorMessage,
  getOAuthConfig,
  initiateOAuthLogin,
  loginUser,
  registerUser,
  requestEmailVerificationChallenge,
  resetPassword,
  verifyEmailOtp,
} from "@/lib/api";


const fieldClass =
  "h-12 w-full rounded-xl border border-input bg-card px-4 text-[15px] text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-4 focus:ring-primary/15";

const VERIFY_CHALLENGE_STORAGE_KEY = "pawgangs_verify_challenge_id";
const VERIFY_EMAIL_STORAGE_KEY = "pawgangs_verify_email";

function readSessionStorage(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeSessionStorage(key: string, value: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (value) {
      window.sessionStorage.setItem(key, value);
    } else {
      window.sessionStorage.removeItem(key);
    }
  } catch {
    // Ignore storage unavailability
  }
}

export function SignInPage() {
  const { mode, challenge_id, token, error } = useSearch({ from: "/sign-in" });
  const isRegister = mode === "register";
  const isVerify = mode === "verify";
  const isForgot = mode === "forgot";
  const isReset = mode === "reset";
  const showSocialAuth = !isVerify && !isForgot && !isReset;

  const navigate = useNavigate();
  const [resetToken, setResetToken] = useState<string>(token ?? "");
  const [activeChallengeId, setActiveChallengeId] = useState<string | null>(() => {
    const trimmed = challenge_id?.trim();
    if (trimmed) return trimmed;
    return readSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY);
  });
  const [showPw, setShowPw] = useState(false);
  const [showConfirmPw, setShowConfirmPw] = useState(false);
  const [email, setEmail] = useState(() => readSessionStorage(VERIFY_EMAIL_STORAGE_KEY) ?? "");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [isAdultConfirmed, setIsAdultConfirmed] = useState(false);
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [isGoogleConfigured, setIsGoogleConfigured] = useState(false);
  const [oauthConfigLoaded, setOauthConfigLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [rateLimitCooldown, setRateLimitCooldown] = useState<number | null>(null);

  // In-flight lock to prevent duplicate submissions
  const inFlightRef = useRef(false);

  // Clear sensitive password/token state whenever navigating between auth modes
  useEffect(() => {
    setPassword("");
    setConfirmPassword("");
    setShowPw(false);
    setShowConfirmPw(false);
    setErrorMsg(null);
    if (!isReset) {
      setResetToken("");
    }
    if (!isVerify && !isForgot) {
      setEmail("");
    }
  }, [mode, isReset, isVerify, isForgot]);

  // Synchronize email verification challenge context from email link and preserve across refreshes
  useEffect(() => {
    const trimmed = challenge_id?.trim();
    if (trimmed) {
      setActiveChallengeId(trimmed);
      writeSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY, trimmed);
      return;
    }
    if (isVerify) {
      const stored = readSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY);
      if (stored) {
        setActiveChallengeId(stored);
      }
    }
  }, [challenge_id, isVerify]);

  // Extract reset token from URL hash fragment (#token=...) and scrub from history
  useEffect(() => {
    if (token) {
      setResetToken(token);
      return;
    }
    if (typeof window === "undefined" || !window.location.hash) return;
    const hashParams = new URLSearchParams(window.location.hash.slice(1));
    const fragmentToken = hashParams.get("token");
    if (fragmentToken) {
      setResetToken(fragmentToken);
      window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);
    }
  }, [token]);

  useEffect(() => {
    if (error) {
      setErrorMsg(formatOAuthErrorMessage(error));
    }
  }, [error]);

  // Load Google OAuth configuration
  useEffect(() => {
    (async () => {
      try {
        const config = await getOAuthConfig();
        setIsGoogleConfigured(config.google_enabled);
      } catch {
        // Config unavailable, Google button will show unavailable state
      } finally {
        setOauthConfigLoaded(true);
      }
    })();
  }, []);

  // Form validation helpers
  const validatePassword = (pw: string): string | null => {
    if (pw.length < 15 || pw.length > 128) return "Password must be 15–128 characters long.";
    if (/\s/.test(pw)) return "Password cannot contain spaces or whitespace characters.";
    const uniqueChars = new Set(pw).size;
    if (uniqueChars < 4) return "Password must contain at least 4 unique characters.";
    return null;
  };

  const validateOtp = (code: string): boolean => /^\d{6}$/.test(code);

  // Rate limit handler
  const handleRateLimit = useCallback((err: ApiError) => {
    const retryAfter = err.headers["retry-after"];
    if (retryAfter) {
      const seconds = parseInt(retryAfter, 10);
      if (!isNaN(seconds) && seconds > 0) {
        setRateLimitCooldown(seconds);
        const interval = setInterval(() => {
          setRateLimitCooldown((prev) => {
            if (prev === null || prev <= 1) {
              clearInterval(interval);
              return null;
            }
            return prev - 1;
          });
        }, 1000);
        return () => clearInterval(interval);
      }
    }
    return () => {};
  }, []);

  // Format cooldown for display
  const formatCooldown = (seconds: number): string => {
    if (seconds >= 60) {
      const mins = Math.ceil(seconds / 60);
      return `${mins} minute${mins > 1 ? "s" : ""}`;
    }
    return `${seconds} second${seconds > 1 ? "s" : ""}`;
  };

  // Handlers
  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    if (!isAdultConfirmed) {
      setErrorMsg("You must confirm you are 18 or older.");
      return;
    }
    if (!consentAccepted) {
      setErrorMsg("You must accept the Terms of Service and Privacy Policy.");
      return;
    }
    const pwError = validatePassword(password);
    if (pwError) {
      setErrorMsg(pwError);
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      const normalizedEmail = email.trim().toLowerCase();
      await registerUser({
        email: normalizedEmail,
        password,
        is_adult_confirmed: isAdultConfirmed,
        consent_version: "v1",
      });
      writeSessionStorage(VERIFY_EMAIL_STORAGE_KEY, normalizedEmail);
      writeSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY, null);
      setActiveChallengeId(null);
      setOtp("");
      toast.success(
        "Account created! Check your email and click the verification link to enter your 6-digit code.",
      );
      navigate({
        to: "/sign-in",
        search: { mode: "verify" },
      });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Too many registration attempts. Please wait before trying again.");
        } else {
          setErrorMsg(err.message || "Registration failed. Please try again.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const handleVerify = async (e: FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    if (!validateOtp(otp)) {
      setErrorMsg("Enter a valid 6-digit code.");
      return;
    }

    if (!activeChallengeId) {
      setErrorMsg("Open the verification link from your email first, or request a new verification email below.");
      return;
    }

    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      await verifyEmailOtp({ challenge_id: activeChallengeId, otp });
      writeSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY, null);
      writeSessionStorage(VERIFY_EMAIL_STORAGE_KEY, null);
      setActiveChallengeId(null);
      setOtp("");
      toast.success("Email verified! You can now sign in.");
      navigate({ to: "/sign-in" });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Too many verification attempts. Please wait before trying again.");
        } else if (err.message === "CHALLENGE_NOT_FOUND_OR_EXPIRED") {
          writeSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY, null);
          setActiveChallengeId(null);
          setErrorMsg("Your verification code has expired or is no longer valid. Request a new verification email below.");
        } else if (err.message === "INVALID_OTP") {
          setErrorMsg("That 6-digit code is incorrect. Please check your email and try again.");
        } else {
          setErrorMsg(err.message || "Invalid or expired code. Please try again.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const handleResendVerify = async () => {
    if (inFlightRef.current) return;
    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail) {
      setErrorMsg("Enter your email address below to request a new verification email.");
      return;
    }
    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      const res = await requestEmailVerificationChallenge({ email: normalizedEmail });
      writeSessionStorage(VERIFY_EMAIL_STORAGE_KEY, normalizedEmail);
      writeSessionStorage(VERIFY_CHALLENGE_STORAGE_KEY, null);
      setActiveChallengeId(null);
      setOtp("");
      toast.success(res.message || "Verification email sent. Open the link in the new email to continue.");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Please wait before requesting another code.");
        } else {
          setErrorMsg(err.message || "Could not resend code. Please try again.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;

    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      await loginUser({ email: email.trim().toLowerCase(), password, remember_me: rememberMe });
      toast.success("Welcome back!");
      navigate({ to: "/dashboard" });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Too many login attempts. Please wait before trying again.");
        } else if (err.status === 401) {
          setErrorMsg("Invalid email or password.");
        } else if (err.status === 403) {
          setErrorMsg(
            err.message || "Account not verified. Please check your email for a verification code.",
          );
        } else {
          setErrorMsg(err.message || "Sign in failed. Please try again.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const handleForgot = async (e: FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;

    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      const res = await forgotPassword(email.trim().toLowerCase());
      toast.success(res.message);
      navigate({ to: "/sign-in" });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Too many requests. Please wait before trying again.");
        } else {
          // Generic response to prevent account enumeration
          setErrorMsg("If an account exists, a reset link has been sent.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const handleReset = async (e: FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    const pwError = validatePassword(password);
    if (pwError) {
      setErrorMsg(pwError);
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    const activeResetToken = resetToken || token;
    if (!activeResetToken) {
      setErrorMsg("Missing or invalid reset token. Please open the link from your email again.");
      return;
    }

    inFlightRef.current = true;
    setIsLoading(true);
    setErrorMsg(null);

    try {
      await resetPassword({
        token: activeResetToken,
        new_password: password,
        confirm_password: confirmPassword,
      });
      setPassword("");
      setConfirmPassword("");
      setResetToken("");
      setEmail("");
      setShowPw(false);
      setShowConfirmPw(false);
      setErrorMsg(null);
      toast.success(
        "Your password has been updated successfully. You can now sign in with your new password.",
      );
      navigate({ to: "/sign-in" });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.isRateLimited) {
          handleRateLimit(err);
          setErrorMsg("Too many attempts. Please wait before trying again.");
        } else if (err.status === 400 || err.status === 410) {
          setErrorMsg("This reset link is invalid or has expired. Please request a new one.");
        } else {
          setErrorMsg(err.message || "Password reset failed. Please try again.");
        }
      } else {
        setErrorMsg("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsLoading(false);
      inFlightRef.current = false;
    }
  };

  const renderForm = () => {
    if (isRegister) {
      return (
        <form onSubmit={handleRegister} className="grid gap-4">
          <div>
            <Label htmlFor="email" className="text-sm font-medium text-foreground">
              Email address
            </Label>
            <Input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={`${fieldClass} mt-1.5`}
              placeholder="you@example.com"
              autoComplete="email"
            />
          </div>
          <div>
            <Label htmlFor="password" className="text-sm font-medium text-foreground">
              Password
            </Label>
            <div className="relative mt-1.5">
              <Input
                id="password"
                type={showPw ? "text" : "password"}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={`${fieldClass} pr-12`}
                placeholder="At least 15 characters, no spaces"
                autoComplete="new-password"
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
            <p className="mt-1.5 text-xs text-muted-foreground">
              15–128 characters, no spaces, at least 4 unique characters
            </p>
          </div>
          <div>
            <Label htmlFor="confirmPassword" className="text-sm font-medium text-foreground">
              Confirm password
            </Label>
            <div className="relative mt-1.5">
              <Input
                id="confirmPassword"
                type={showConfirmPw ? "text" : "password"}
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className={`${fieldClass} pr-12`}
                placeholder="Confirm your password"
                autoComplete="new-password"
              />
              <button
                type="button"
                onClick={() => setShowConfirmPw((v) => !v)}
                aria-label={showConfirmPw ? "Hide confirm password" : "Show confirm password"}
                aria-pressed={showConfirmPw}
                className="absolute right-2 top-1/2 grid size-9 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground hover:text-ink"
              >
                {showConfirmPw ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <input
              type="checkbox"
              id="adult-confirm"
              required
              checked={isAdultConfirmed}
              onChange={(e) => setIsAdultConfirmed(e.target.checked)}
              className="mt-0.5 size-4 accent-primary rounded"
            />
            <Label htmlFor="adult-confirm" className="text-sm text-foreground cursor-pointer">
              I am 18 years or older
            </Label>
          </div>
          <div className="flex items-start gap-2">
            <input
              type="checkbox"
              id="consent"
              required
              checked={consentAccepted}
              onChange={(e) => setConsentAccepted(e.target.checked)}
              className="mt-0.5 size-4 accent-primary rounded"
            />
            <Label htmlFor="consent" className="text-sm text-foreground cursor-pointer">
              I accept the{" "}
              <Link to="/terms" className="underline hover:no-underline">
                Terms of Service
              </Link>{" "}
              and{" "}
              <Link to="/privacy" className="underline hover:no-underline">
                Privacy Policy
              </Link>
            </Label>
          </div>
          <Button
            type="submit"
            variant="default"
            size="lg"
            className="mt-2 w-full"
            disabled={isLoading}
          >
            {isLoading ? (
              <>
                <Loader2 className="size-4 animate-spin" /> Creating account...
              </>
            ) : (
              "Create account"
            )}
          </Button>
        </form>
      );
    }

    if (isVerify) {
      const isOtpValid = validateOtp(otp);
      return (
        <div className="grid gap-4">
          {activeChallengeId ? (
            <>
              <p className="text-sm text-muted-foreground">
                Enter the 6-digit verification code from your email to activate your account.
              </p>
              <form onSubmit={handleVerify} className="grid gap-4">
                <div>
                  <Label htmlFor="otp" className="text-sm font-medium text-foreground">
                    Verification code
                  </Label>
                  <Input
                    id="otp"
                    inputMode="numeric"
                    required
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    className={`${fieldClass} mt-1.5 text-center font-mono text-2xl tracking-[0.5em]`}
                    placeholder="123456"
                    autoComplete="one-time-code"
                    maxLength={6}
                  />
                </div>
                <Button
                  type="submit"
                  variant="default"
                  size="lg"
                  className="mt-2 w-full"
                  disabled={isLoading || !activeChallengeId || !isOtpValid}
                >
                  {isLoading ? (
                    <>
                      <Loader2 className="size-4 animate-spin" /> Verifying...
                    </>
                  ) : (
                    "Verify email"
                  )}
                </Button>
              </form>
            </>
          ) : (
            <div className="rounded-xl border border-border bg-muted/40 p-4 text-sm text-muted-foreground">
              <p className="font-medium text-foreground">Check your email to continue</p>
              <p className="mt-1">
                We sent a verification email{email ? ` to ${email}` : ""}. Click the{" "}
                <strong className="text-foreground">Verify your email address</strong> button in
                that email, then enter your 6-digit code.
              </p>
            </div>
          )}

          <div className="grid gap-2 pt-2 border-t border-border/60">
            <Label htmlFor="resend-verify-email" className="text-xs font-medium text-muted-foreground">
              Didn&apos;t receive the email or did it expire?
            </Label>
            <Input
              id="resend-verify-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={fieldClass}
              placeholder="you@example.com"
              autoComplete="email"
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleResendVerify}
              disabled={isLoading || !!rateLimitCooldown || !email.trim()}
              className="w-full"
            >
              {rateLimitCooldown ? (
                <>
                  <Loader2 className="size-4 animate-spin" /> Resend in{" "}
                  {formatCooldown(rateLimitCooldown)}
                </>
              ) : (
                "Resend verification email"
              )}
            </Button>
          </div>
        </div>
      );
    }

    if (isForgot) {
      return (
        <form onSubmit={handleForgot} className="grid gap-4">
          <div>
            <Label htmlFor="email" className="text-sm font-medium text-foreground">
              Email address
            </Label>
            <Input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={`${fieldClass} mt-1.5`}
              placeholder="you@example.com"
              autoComplete="email"
            />
          </div>
          <Button
            type="submit"
            variant="default"
            size="lg"
            className="mt-2 w-full"
            disabled={isLoading}
          >
            {isLoading ? (
              <>
                <Loader2 className="size-4 animate-spin" /> Sending reset link...
              </>
            ) : (
              "Send reset link"
            )}
          </Button>
        </form>
      );
    }

    if (isReset) {
      return (
        <form onSubmit={handleReset} className="grid gap-4">
          <p className="text-sm text-muted-foreground">
            Enter your new password. The reset link expires after 15 minutes.
          </p>
          <div>
            <Label htmlFor="password" className="text-sm font-medium text-foreground">
              New password
            </Label>
            <div className="relative mt-1.5">
              <Input
                id="password"
                type={showPw ? "text" : "password"}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={`${fieldClass} pr-12`}
                placeholder="At least 15 characters, no spaces"
                autoComplete="new-password"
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
            <p className="mt-1.5 text-xs text-muted-foreground">
              15–128 characters, no spaces, at least 4 unique characters
            </p>
          </div>
          <div>
            <Label htmlFor="confirmPassword" className="text-sm font-medium text-foreground">
              Confirm new password
            </Label>
            <div className="relative mt-1.5">
              <Input
                id="confirmPassword"
                type={showConfirmPw ? "text" : "password"}
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className={`${fieldClass} pr-12`}
                placeholder="Confirm new password"
                autoComplete="new-password"
              />
              <button
                type="button"
                onClick={() => setShowConfirmPw((v) => !v)}
                aria-label={showConfirmPw ? "Hide password" : "Show password"}
                aria-pressed={showConfirmPw}
                className="absolute right-2 top-1/2 grid size-9 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground hover:text-ink"
              >
                {showConfirmPw ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
          </div>
          <Button
            type="submit"
            variant="default"
            size="lg"
            className="mt-2 w-full"
            disabled={isLoading}
          >
            {isLoading ? (
              <>
                <Loader2 className="size-4 animate-spin" /> Resetting password...
              </>
            ) : (
              "Reset password"
            )}
          </Button>
        </form>
      );
    }

    // Default: Login
    return (
      <form onSubmit={handleLogin} className="grid gap-4">
        <div>
          <Label htmlFor="email" className="text-sm font-medium text-foreground">
            Email address
          </Label>
          <Input
            id="email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={`${fieldClass} mt-1.5`}
            placeholder="you@example.com"
            autoComplete="email"
          />
        </div>
        <div>
          <Label htmlFor="password" className="text-sm font-medium text-foreground">
            Password
          </Label>
          <div className="relative mt-1.5">
            <Input
              id="password"
              type={showPw ? "text" : "password"}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={`${fieldClass} pr-12`}
              placeholder="Your password"
              autoComplete="current-password"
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
        </div>
        <div className="flex items-center justify-between text-sm">
          <Label className="flex items-center gap-2 text-foreground cursor-pointer">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className="size-4 accent-primary rounded"
            />
            Keep me signed in
          </Label>
          <Link
            to="/sign-in"
            search={{ mode: "forgot" }}
            className="font-medium text-ink underline-offset-4 hover:underline"
          >
            Forgot password?
          </Link>
        </div>
        <Button
          type="submit"
          variant="default"
          size="lg"
          className="mt-2 w-full"
          disabled={isLoading}
        >
          {isLoading ? (
            <>
              <Loader2 className="size-4 animate-spin" /> Signing in...
            </>
          ) : (
            "Sign in"
          )}
        </Button>
      </form>
    );
  };

  // Rate limit alert
  const rateLimitAlert = rateLimitCooldown && (
    <div
      role="alert"
      className="mb-4 flex items-start gap-2 rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-sm text-amber-800 dark:text-amber-200"
      aria-live="polite"
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0" />
      <span>
        Too many attempts. Please wait {formatCooldown(rateLimitCooldown)} before trying again.
      </span>
    </div>
  );

  // Google button (always visible in Login and Registration; clearly reflects unavailable state when not configured)
  const googleButton = (
    <div className="grid gap-1.5">
      <button
        type="button"
        onClick={() => {
          if (inFlightRef.current || !isGoogleConfigured) return;
          initiateOAuthLogin("google", "/dashboard");
        }}
        disabled={isLoading || !isGoogleConfigured}
        aria-disabled={isLoading || !isGoogleConfigured}
        title={
          isGoogleConfigured
            ? "Continue with Google"
            : "Google Sign-In is not configured in this environment."
        }
        className="flex h-12 w-full items-center justify-center gap-3 rounded-xl border border-input bg-card px-4 text-[15px] font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
      >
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
        Continue with Google
      </button>
      {oauthConfigLoaded && !isGoogleConfigured && (
        <p className="text-center text-xs text-muted-foreground">
          Google Sign-In is not configured in this environment.
        </p>
      )}
    </div>
  );

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col px-6 py-8 sm:px-12 lg:px-20">
        <Logo />
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12">
          <h1 className="font-serif text-4xl font-normal tracking-[-0.01em] text-foreground">
            {isRegister
              ? "Welcome to the family."
              : isVerify
                ? "Verify your email"
                : isForgot
                  ? "Reset your password"
                  : isReset
                    ? "Set new password"
                    : "Hello, pet parent."}
          </h1>
          <p className="mt-3 text-muted-foreground">
            {isRegister
              ? "Create your account to register your pet's Pawgangs tag."
              : isVerify
                ? "Click the verification link in your email, then enter the 6-digit code here."
                : isForgot
                  ? "Enter your email and we'll send a reset link if an account exists."
                  : isReset
                    ? "Your new password must be 15–128 characters with no spaces."
                    : "Sign in to look after your pet's tag and details."}
          </p>

          {showSocialAuth && (
            <>
              <div className="mt-8 grid gap-3">{googleButton}</div>

              <Separator className="my-6" decorative>
                <span className="text-xs font-medium tracking-[0.14em] text-muted-foreground">
                  OR
                </span>
              </Separator>
            </>
          )}

          <div className={showSocialAuth ? "" : "mt-6"}>
            {rateLimitAlert}

            {errorMsg && (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2 rounded-xl border border-danger/30 bg-danger-soft p-3 text-sm text-danger"
                aria-live="polite"
              >
                <AlertCircle className="mt-0.5 size-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            )}

            {renderForm()}
          </div>

          <p className="mt-8 text-center text-sm text-muted-foreground">
            {isRegister ? "Already have an account? " : "New to Pawgangs? "}
            {isRegister && (
              <Link
                to="/sign-in"
                className="font-semibold text-ink underline-offset-4 hover:underline"
              >
                Sign in
              </Link>
            )}
            {!isRegister && (
              <Link
                to="/sign-in"
                search={{ mode: "register" }}
                className="font-semibold text-ink underline-offset-4 hover:underline"
              >
                Create an account
              </Link>
            )}
            {isVerify && (
              <>
                Didn't receive a code?{" "}
                <Link
                  to="/sign-in"
                  search={{ mode: "register" }}
                  className="font-semibold text-ink underline-offset-4 hover:underline"
                >
                  Register again
                </Link>
              </>
            )}
          </p>
        </div>
      </div>

      <div className="bg-hero relative hidden flex-col items-center justify-center overflow-hidden px-12 text-center lg:flex">
        <div
          className="absolute -bottom-40 -left-40 size-[440px] rounded-full bg-accent/70"
          aria-hidden
        />
        <div className="relative">
          <div className="mx-auto h-24 w-3.5 rounded-b bg-primary" />
          <div className="mx-auto -mt-1 grid size-52 origin-[50%_-96px] animate-sway place-items-center overflow-hidden rounded-full border-[10px] border-card bg-card shadow-float ring-2 ring-accent">
            <img
              src={heroDog}
              alt="Dog wearing a Pawgangs smart collar tag"
              className="h-full w-full rounded-full object-cover object-top"
            />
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
