import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Loader2, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  AUTH_QUERY_KEY,
  ApiError,
  changePassword,
  getAccountDataExport,
  logoutAllSessions,
  requestPhoneChallenge,
  resendPhoneChallenge,
  updateAccountSettings,
  verifyPhoneOtp,
  type UserStatus,
} from "@/lib/api";

interface AccountSettingsPanelProps {
  user: UserStatus;
}

export function AccountSettingsPanel({ user }: AccountSettingsPanelProps) {
  const queryClient = useQueryClient();

  const [phoneInput, setPhoneInput] = useState(user.phone_number ?? "");
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [maskedPhone, setMaskedPhone] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const settingsMutation = useMutation({
    mutationFn: (payload: { is_whatsapp_enabled?: boolean; whatsapp_alerts_enabled?: boolean }) =>
      updateAccountSettings(payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(AUTH_QUERY_KEY, updated);
      toast.success("Account preferences updated");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not update preferences.");
    },
  });

  const phoneChallengeMutation = useMutation({
    mutationFn: () =>
      requestPhoneChallenge({
        phone_number: phoneInput.trim(),
        is_whatsapp_enabled: true,
      }),
    onSuccess: (res) => {
      setChallengeId(res.challenge_id);
      setMaskedPhone(res.masked_phone);
      toast.success(res.message);
    },
    onError: (err: unknown) => {
      toast.error(
        err instanceof ApiError ? err.message : "Could not send WhatsApp verification code.",
      );
    },
  });

  const phoneVerifyMutation = useMutation({
    mutationFn: () =>
      verifyPhoneOtp({
        challenge_id: challengeId!,
        otp_code: otpCode.trim(),
      }),
    onSuccess: async (res) => {
      await queryClient.invalidateQueries({ queryKey: AUTH_QUERY_KEY });
      toast.success(res.message);
      setChallengeId(null);
      setOtpCode("");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Invalid or expired verification code.");
    },
  });

  const passwordMutation = useMutation({
    mutationFn: () =>
      changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    onSuccess: (res) => {
      toast.success(res.message);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not change password.");
    },
  });

  const exportMutation = useMutation({
    mutationFn: () => getAccountDataExport(),
    onSuccess: (data) => {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "pawgangs-data-export.json";
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Account data export downloaded");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not export account data.");
    },
  });

  function onPhoneSubmit(e: FormEvent) {
    e.preventDefault();
    if (!phoneInput.trim()) return;
    phoneChallengeMutation.mutate();
  }

  function onPasswordSubmit(e: FormEvent) {
    e.preventDefault();
    if (newPassword.length < 15 || newPassword.length > 128 || /\s/.test(newPassword)) {
      toast.error(
        "Password must contain 15–128 characters and cannot contain spaces or whitespace characters.",
      );
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.error("New passwords do not match.");
      return;
    }
    passwordMutation.mutate();
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="rounded-3xl border border-border bg-card p-7 space-y-5">
        <div>
          <span className="eyebrow">Account & WhatsApp recovery</span>
          <h2 className="mt-1 text-2xl font-bold">Contact & alerts</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Account: <span className="font-medium text-ink">{user.email}</span> · Status:{" "}
            <span className="font-medium capitalize text-success">{user.status}</span>
          </p>
        </div>

        <form onSubmit={onPhoneSubmit} className="space-y-3">
          <label htmlFor="recovery-phone" className="text-sm font-medium">
            Primary phone (E.164 format, e.g. +919876543210)
          </label>
          <div className="flex gap-2">
            <input
              id="recovery-phone"
              value={phoneInput}
              onChange={(e) => setPhoneInput(e.target.value)}
              placeholder="+919876543210"
              className="h-10 flex-1 rounded-xl border border-input bg-background px-3 text-sm"
            />
            <Button type="submit" size="sm" disabled={phoneChallengeMutation.isPending}>
              {phoneChallengeMutation.isPending
                ? "Sending..."
                : user.phone_verified_at
                  ? "Update & verify"
                  : "Verify via WhatsApp"}
            </Button>
          </div>
          {user.phone_verified_at && (
            <p className="flex items-center gap-1.5 text-xs text-success">
              <ShieldCheck className="size-3.5" /> Verified recovery phone: {user.phone_number}
            </p>
          )}
        </form>

        {challengeId && (
          <div className="rounded-2xl border border-border bg-secondary p-4 space-y-3">
            <p className="text-xs text-foreground">
              Enter the 6-digit WhatsApp verification code sent to {maskedPhone}.
            </p>
            <div className="flex gap-2">
              <input
                aria-label="Phone verification OTP"
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="123456"
                className="h-10 w-32 rounded-xl border border-input bg-background px-3 text-center font-mono font-bold"
              />
              <Button
                type="button"
                size="sm"
                disabled={otpCode.length !== 6 || phoneVerifyMutation.isPending}
                onClick={() => phoneVerifyMutation.mutate()}
              >
                Verify OTP
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() =>
                  void resendPhoneChallenge(challengeId).then((r) => toast.success(r.message))
                }
              >
                Resend
              </Button>
            </div>
          </div>
        )}

        <div className="space-y-4 border-t border-border pt-4">
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-ink">WhatsApp finder contact link</p>
              <p className="text-xs text-muted-foreground">
                Allow finders to message you on WhatsApp.
              </p>
            </div>
            <Switch
              aria-label="Enable WhatsApp contact link"
              checked={user.is_whatsapp_enabled}
              disabled={settingsMutation.isPending}
              onCheckedChange={(val) => settingsMutation.mutate({ is_whatsapp_enabled: val })}
            />
          </div>

          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-ink">Automated WhatsApp scan alerts</p>
              <p className="text-xs text-muted-foreground">
                Receive an automatic WhatsApp alert when a tag is scanned (requires verified phone).
              </p>
            </div>
            <Switch
              aria-label="Enable automated WhatsApp scan alerts"
              checked={user.whatsapp_alerts_enabled}
              disabled={settingsMutation.isPending || !user.phone_verified_at}
              onCheckedChange={(val) => settingsMutation.mutate({ whatsapp_alerts_enabled: val })}
            />
          </div>
        </div>
      </div>

      <div className="space-y-6">
        {user.has_password && (
          <form
            onSubmit={onPasswordSubmit}
            className="rounded-3xl border border-border bg-card p-7 space-y-4"
          >
            <div>
              <span className="eyebrow">Security</span>
              <h2 className="mt-1 text-2xl font-bold">Change password</h2>
            </div>
            <div>
              <label htmlFor="cur-pw" className="text-sm font-medium">
                Current password
              </label>
              <input
                id="cur-pw"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
              />
            </div>
            <div>
              <label htmlFor="new-pw" className="text-sm font-medium">
                New password (15+ chars)
              </label>
              <input
                id="new-pw"
                type="password"
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
              />
            </div>
            <div>
              <label htmlFor="conf-pw" className="text-sm font-medium">
                Confirm new password
              </label>
              <input
                id="conf-pw"
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
              />
            </div>
            <Button type="submit" disabled={passwordMutation.isPending}>
              {passwordMutation.isPending ? (
                <>
                  <Loader2 className="size-4 animate-spin" /> Updating...
                </>
              ) : (
                "Update password"
              )}
            </Button>
          </form>
        )}

        <div className="rounded-3xl border border-border bg-card p-7 space-y-4">
          <h2 className="text-xl font-bold">Sessions & Data</h2>
          <div className="flex flex-wrap gap-3">
            <Button
              type="button"
              variant="outline"
              disabled={exportMutation.isPending}
              onClick={() => exportMutation.mutate()}
            >
              <Download className="size-4" /> Export account data (JSON)
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={async () => {
                await logoutAllSessions();
                queryClient.clear();
                window.location.href = "/sign-in";
              }}
            >
              Log out all devices
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
