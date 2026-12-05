import { useState, type FormEvent } from "react";
import { useRouter } from "@tanstack/react-router";
import { Settings, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  getCurrentUser,
  requestPhoneChallenge,
  verifyPhoneOtp,
  updateAccountSettings,
  changePassword,
  logoutAllSessions,
  getAccountDataExport,
} from "@/lib/api";

export function SettingsView({ user }: { user: Awaited<ReturnType<typeof getCurrentUser>> }) {
  const router = useRouter();
  const [phoneInput, setPhoneInput] = useState(user?.phone_number ?? "");
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [maskedPhone, setMaskedPhone] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [isLoading, setIsLoading] = useState(false);

  const handlePhoneSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!phoneInput.trim()) return;
    setIsLoading(true);
    try {
      const res = await requestPhoneChallenge({
        phone_number: phoneInput.trim(),
        is_whatsapp_enabled: true,
      });
      setChallengeId(res.challenge_id);
      setMaskedPhone(res.masked_phone);
      toast.success(res.message);
    } catch (err) {
      toast.error("Could not send verification code");
    } finally {
      setIsLoading(false);
    }
  };

  const handleVerifyPhone = async () => {
    if (otpCode.length !== 6) return;
    setIsLoading(true);
    try {
      await verifyPhoneOtp({ challenge_id: challengeId!, otp_code: otpCode });
      toast.success("Phone verified");
      setChallengeId(null);
      setOtpCode("");
      await router.invalidate(); // refresh the dashboard user (phone_verified_at)
    } catch (err) {
      toast.error("Invalid or expired code");
    } finally {
      setIsLoading(false);
    }
  };

  const handlePasswordChange = async (e: FormEvent) => {
    e.preventDefault();
    if (newPassword.length < 15 || newPassword.length > 128 || /\s/.test(newPassword)) {
      toast.error("Password must be 15-128 characters with no spaces");
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.error("Passwords do not match");
      return;
    }
    setIsLoading(true);
    try {
      await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      toast.success("Password updated");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      toast.error("Failed to update password");
    } finally {
      setIsLoading(false);
    }
  };

  const handleLogoutAll = async () => {
    if (!confirm("Log out of all devices? You'll need to sign in again everywhere.")) return;
    setIsLoading(true);
    try {
      await logoutAllSessions();
      toast.success("Logged out of all devices");
      window.location.href = "/sign-in";
    } catch (err) {
      toast.error("Failed to logout");
    } finally {
      setIsLoading(false);
    }
  };

  const handleExportData = async () => {
    setIsLoading(true);
    try {
      const data = await getAccountDataExport();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "pawgangs-data-export.json";
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Account data exported");
    } catch (err) {
      toast.error("Failed to export data");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <span className="eyebrow">Settings</span>
        <h2 className="mt-1 text-3xl font-bold">Account & security</h2>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-3xl border border-border bg-card p-7 space-y-5">
          <div>
            <span className="eyebrow">Account & WhatsApp recovery</span>
            <h3 className="mt-1 text-2xl font-bold">Contact & alerts</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Account: <span className="font-medium text-ink">{user?.email}</span> · Status:{" "}
              <span className="font-medium capitalize text-success">{user?.status}</span>
            </p>
          </div>

          <form onSubmit={handlePhoneSubmit} className="space-y-3">
            <Label htmlFor="recovery-phone" className="text-sm font-medium">
              Primary phone (E.164 format, e.g. +919876543210)
            </Label>
            <div className="flex gap-2">
              <Input
                id="recovery-phone"
                value={phoneInput}
                onChange={(e) => setPhoneInput(e.target.value)}
                placeholder="+919876543210"
                className="h-10 flex-1 rounded-xl border border-input bg-background px-3 text-sm"
              />
              <Button type="submit" size="sm" disabled={isLoading}>
                {isLoading
                  ? "Sending..."
                  : user?.phone_verified_at
                    ? "Update & verify"
                    : "Verify via WhatsApp"}
              </Button>
            </div>
            {user?.phone_verified_at && (
              <p className="flex items-center gap-1.5 text-xs text-success">
                <span className="size-3.5">✓</span> Verified: {user.phone_number}
              </p>
            )}
          </form>

          {challengeId && (
            <div className="rounded-2xl border border-border bg-secondary p-4 space-y-3">
              <p className="text-xs text-foreground">
                Enter the 6-digit WhatsApp code sent to {maskedPhone}.
              </p>
              <div className="flex gap-2">
                <Input
                  aria-label="Phone verification OTP"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="123456"
                  className="h-10 w-32 rounded-xl border border-input bg-background px-3 text-center font-mono font-bold"
                />
                <Button
                  size="sm"
                  disabled={otpCode.length !== 6 || isLoading}
                  onClick={handleVerifyPhone}
                >
                  Verify OTP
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
                checked={user?.is_whatsapp_enabled}
                disabled={isLoading}
                onCheckedChange={(val) => void updateAccountSettings({ is_whatsapp_enabled: val })}
              />
            </div>

            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-ink">Automated WhatsApp scan alerts</p>
                <p className="text-xs text-muted-foreground">
                  Receive an automatic WhatsApp alert when a tag is scanned.
                </p>
              </div>
              <Switch
                aria-label="Enable automated WhatsApp scan alerts"
                checked={user?.whatsapp_alerts_enabled}
                disabled={isLoading || !user?.phone_verified_at}
                onCheckedChange={(val) =>
                  void updateAccountSettings({ whatsapp_alerts_enabled: val })
                }
              />
            </div>
          </div>
        </div>

        <div className="space-y-6">
          {user?.has_password && (
            <form
              onSubmit={handlePasswordChange}
              className="rounded-3xl border border-border bg-card p-7 space-y-4"
            >
              <div>
                <span className="eyebrow">Security</span>
                <h3 className="mt-1 text-2xl font-bold">Change password</h3>
              </div>
              <div>
                <Label htmlFor="cur-pw" className="text-sm font-medium">
                  Current password
                </Label>
                <Input
                  id="cur-pw"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                    setCurrentPassword(e.target.value)
                  }
                  className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                />
              </div>
              <div>
                <Label htmlFor="new-pw" className="text-sm font-medium">
                  New password (15+ chars, no spaces)
                </Label>
                <Input
                  id="new-pw"
                  type="password"
                  required
                  value={newPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                    setNewPassword(e.target.value)
                  }
                  className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                />
              </div>
              <div>
                <Label htmlFor="conf-pw" className="text-sm font-medium">
                  Confirm new password
                </Label>
                <Input
                  id="conf-pw"
                  type="password"
                  required
                  value={confirmPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                    setConfirmPassword(e.target.value)
                  }
                  className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                />
              </div>
              <Button type="submit" disabled={isLoading}>
                {isLoading ? <Loader2 className="size-4 animate-spin" /> : "Update password"}
              </Button>
            </form>
          )}

          <div className="rounded-3xl border border-border bg-card p-7 space-y-4">
            <h3 className="text-xl font-bold">Sessions & Data</h3>
            <div className="flex flex-wrap gap-3">
              <Button
                type="button"
                variant="outline"
                disabled={isLoading}
                onClick={handleExportData}
              >
                <span className="size-4">⬇</span> Export account data (JSON)
              </Button>
              <Button type="button" variant="destructive" onClick={handleLogoutAll}>
                Log out all devices
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
