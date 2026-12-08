import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mockNavigate = vi.fn();
let mockSearch: {
  mode?: "register" | "verify" | "forgot" | "reset";
  challenge_id?: string;
  token?: string;
  error?: string;
} = {};

const mockForgotPassword = vi.fn();
const mockResetPassword = vi.fn();
const mockToastSuccess = vi.fn();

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
    success: (...args: unknown[]) => mockToastSuccess(...args),
    error: vi.fn(),
  },
}));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    getOAuthConfig: vi.fn().mockResolvedValue({ google_enabled: false }),
    forgotPassword: (...args: unknown[]) => mockForgotPassword(...args),
    resetPassword: (...args: unknown[]) => mockResetPassword(...args),
  };
});

import { SignInPage } from "@/components/auth/SignInPage";

describe("SignInPage — Password Reset Privacy & Redirect Isolation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    mockSearch = { mode: "reset", token: "valid-reset-token-123456" };
  });

  afterEach(() => {
    cleanup();
  });

  it("clears password, confirmPassword, showPw, and email on reset -> redirect -> sign-in while preserving autofill", async () => {
    const newSecretPassword = "MyVerySecureNewPassword2026!";
    mockResetPassword.mockResolvedValueOnce({
      message: "Password has been reset successfully. Please log in with your new password.",
    });

    const { rerender } = render(<SignInPage />);

    const newPwInput = screen.getByLabelText(/^New password$/i) as HTMLInputElement;
    const confirmPwInput = screen.getByLabelText(/^Confirm new password$/i) as HTMLInputElement;
    const [toggleBtn] = screen.getAllByRole("button", { name: /Show password/i });
    expect(toggleBtn).toBeDefined();

    // Even if the user reveals the password while typing the new password
    if (toggleBtn) {
      fireEvent.click(toggleBtn);
    }
    expect(newPwInput.type).toBe("text");

    fireEvent.change(newPwInput, { target: { value: newSecretPassword } });
    fireEvent.change(confirmPwInput, { target: { value: newSecretPassword } });

    fireEvent.click(screen.getByRole("button", { name: /^Reset password$/i }));

    await waitFor(() => {
      expect(mockResetPassword).toHaveBeenCalledWith({
        token: "valid-reset-token-123456",
        new_password: newSecretPassword,
        confirm_password: newSecretPassword,
      });
      expect(mockNavigate).toHaveBeenCalledWith({ to: "/sign-in" });
    });

    // Generic success toast never contains the submitted password
    expect(mockToastSuccess).toHaveBeenCalledWith(
      "Your password has been updated successfully. You can now sign in with your new password.",
    );
    expect(JSON.stringify(mockToastSuccess.mock.calls)).not.toContain(newSecretPassword);

    // Simulate TanStack Router navigating to /sign-in (same mounted SignInPage, search={})
    mockSearch = {};
    rerender(<SignInPage />);

    const signInEmail = screen.getByLabelText(/^Email address$/i) as HTMLInputElement;
    const signInPassword = screen.getByLabelText(/^Password$/i) as HTMLInputElement;

    // Credentials are completely cleared, password input is masked again, and native autofill remains enabled
    expect(signInEmail.value).toBe("");
    expect(signInPassword.value).toBe("");
    expect(signInPassword.type).toBe("password");
    expect(signInEmail.getAttribute("autocomplete")).toBe("email");
    expect(signInPassword.getAttribute("autocomplete")).toBe("current-password");

    // Password never appears in DOM, localStorage, sessionStorage, or URL
    expect(document.body.innerHTML).not.toContain(newSecretPassword);
    expect(JSON.stringify(window.localStorage)).not.toContain(newSecretPassword);
    expect(JSON.stringify(window.sessionStorage)).not.toContain(newSecretPassword);
    expect(window.location.href).not.toContain(newSecretPassword);
  });

  it("sends exactly one forgot-password request on submit and ignores rapid double-clicks while in flight", async () => {
    let resolvePending: ((val: { message: string }) => void) | undefined;
    mockForgotPassword.mockImplementationOnce(
      () =>
        new Promise<{ message: string }>((resolve) => {
          resolvePending = resolve;
        }),
    );

    mockSearch = { mode: "forgot" };
    render(<SignInPage />);

    const emailInput = screen.getByLabelText(/^Email address$/i) as HTMLInputElement;
    fireEvent.change(emailInput, { target: { value: "Owner@Pawgangs.Test" } });

    const submitBtn = screen.getByRole("button", { name: /^Send reset link$/i });
    const form = submitBtn.closest("form")!;

    fireEvent.submit(form);
    fireEvent.submit(form);
    fireEvent.click(submitBtn);

    expect(mockForgotPassword).toHaveBeenCalledTimes(1);
    expect(mockForgotPassword).toHaveBeenCalledWith("owner@pawgangs.test");

    resolvePending?.({ message: "If an account exists, a reset link has been sent." });
    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith({ to: "/sign-in" });
    });
  });
});
