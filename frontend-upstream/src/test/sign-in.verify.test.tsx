import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";

const mockNavigate = vi.fn();
let mockSearch: {
  mode?: "register" | "verify" | "forgot" | "reset";
  challenge_id?: string;
  token?: string;
  error?: string;
} = {};

const mockVerifyEmailOtp = vi.fn();
const mockRequestEmailVerificationChallenge = vi.fn();
const mockRegisterUser = vi.fn();

vi.mock("@tanstack/react-router", () => ({
  createFileRoute: () => () => ({
    useSearch: () => mockSearch,
  }),
  useSearch: () => mockSearch,
  Link: ({ children, to, ...props }: { children: React.ReactNode; to: string }) => (
    <a href={to} {...props}>
      {children}
    </a>
  ),
  useNavigate: () => mockNavigate,
}));

vi.mock("sonner", () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
  },
}));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    getOAuthConfig: vi.fn().mockResolvedValue({ google_enabled: false }),
    verifyEmailOtp: (...args: unknown[]) => mockVerifyEmailOtp(...args),
    requestEmailVerificationChallenge: (...args: unknown[]) =>
      mockRequestEmailVerificationChallenge(...args),
    registerUser: (...args: unknown[]) => mockRegisterUser(...args),
  };
});

import { SignInPage } from "@/components/auth/SignInPage";

describe("SignInPage — Simplified Email OTP Verification UX", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    mockSearch = { mode: "verify" };
  });

  afterEach(() => {
    cleanup();
  });

  it("initializes challenge automatically from email link, enables Verify only on 6 digits, and activates account", async () => {
    const challengeId = "c4b4a1b0-1234-5678-90ab-cdef12345678";
    mockSearch = { mode: "verify", challenge_id: challengeId };
    mockVerifyEmailOtp.mockResolvedValueOnce({
      activated: true,
      message: "Email verified and account activated. Please log in.",
    });

    render(<SignInPage />);

    // Never asks user to enter or view a Challenge ID
    expect(screen.queryByText(/No verification challenge found/i)).toBeNull();
    expect(screen.queryByLabelText(/Challenge ID/i)).toBeNull();

    const verifyButton = screen.getByRole("button", { name: /Verify email/i });
    const otpInput = screen.getByLabelText(/Verification code/i);

    // Disabled until 6 numeric digits are entered
    expect(verifyButton).toBeDisabled();
    fireEvent.change(otpInput, { target: { value: "12345" } });
    expect(verifyButton).toBeDisabled();

    // Entering 6 digits enables Verify email
    fireEvent.change(otpInput, { target: { value: "654321" } });
    expect(verifyButton).toBeEnabled();

    fireEvent.click(verifyButton);

    await waitFor(() => {
      expect(mockVerifyEmailOtp).toHaveBeenCalledWith({
        challenge_id: challengeId,
        otp: "654321",
      });
      expect(mockNavigate).toHaveBeenCalledWith({ to: "/sign-in" });
    });
  });

  it("preserves verification challenge context across page refresh via sessionStorage", async () => {
    const challengeId = "a1b2c3d4-1234-5678-90ab-cdef12345678";
    mockSearch = { mode: "verify", challenge_id: challengeId };

    const { unmount } = render(<SignInPage />);
    expect(window.sessionStorage.getItem("pawgangs_verify_challenge_id")).toBe(challengeId);
    unmount();

    // Simulate page refresh without challenge_id in search params
    mockSearch = { mode: "verify" };
    mockVerifyEmailOtp.mockResolvedValueOnce({ activated: true, message: "Activated" });

    render(<SignInPage />);
    const otpInput = screen.getByLabelText(/Verification code/i);
    const verifyButton = screen.getByRole("button", { name: /Verify email/i });

    fireEvent.change(otpInput, { target: { value: "112233" } });
    expect(verifyButton).toBeEnabled();
    fireEvent.click(verifyButton);

    await waitFor(() => {
      expect(mockVerifyEmailOtp).toHaveBeenCalledWith({
        challenge_id: challengeId,
        otp: "112233",
      });
    });
  });

  it("shows clear messages for invalid and expired OTPs and supports resending verification email", async () => {
    const challengeId = "d4e5f6a7-1234-5678-90ab-cdef12345678";
    mockSearch = { mode: "verify", challenge_id: challengeId };

    mockVerifyEmailOtp.mockRejectedValueOnce(new ApiError("INVALID_OTP", { status: 400 }));
    render(<SignInPage />);

    fireEvent.change(screen.getByLabelText(/Verification code/i), {
      target: { value: "000000" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Verify email/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/That 6-digit code is incorrect/i),
      ).toBeInTheDocument();
    });

    // Expired challenge clears stale context and guides user to resend
    mockVerifyEmailOtp.mockRejectedValueOnce(
      new ApiError("CHALLENGE_NOT_FOUND_OR_EXPIRED", { status: 400 }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Verify email/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Your verification code has expired or is no longer valid/i),
      ).toBeInTheDocument();
    });
    expect(window.sessionStorage.getItem("pawgangs_verify_challenge_id")).toBeNull();

    // Resend verification email
    mockRequestEmailVerificationChallenge.mockResolvedValueOnce({
      message: "If the email is registered and pending, a verification email will be sent.",
    });
    fireEvent.change(screen.getByLabelText(/Didn't receive the email/i), {
      target: { value: "owner@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Resend verification email/i }));

    await waitFor(() => {
      expect(mockRequestEmailVerificationChallenge).toHaveBeenCalledWith({
        email: "owner@example.com",
      });
    });
  });
});
