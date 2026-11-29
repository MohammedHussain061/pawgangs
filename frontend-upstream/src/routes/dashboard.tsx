import { useState, useEffect, type FormEvent } from "react";
import { createFileRoute, Link, redirect, useNavigate } from "@tanstack/react-router";
import {
  AlertTriangle,
  Bell,
  ChevronDown,
  ChevronUp,
  Eye,
  History,
  LayoutGrid,
  LogOut,
  MapPin,
  PencilLine,
  Plus,
  Settings,
  ShieldCheck,
  Truck,
  User,
  Loader2,
} from "lucide-react";
import { toast } from "sonner";
import { Logo, PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import {
  getCurrentUser,
  listPets,
  createPet,
  updatePet,
  deletePet,
  uploadPetPhoto,
  setPetLostMode,
  getPetVisibility,
  updatePetVisibility,
  getPetLastScan,
  listTags,
  claimTag,
  assignTag,
  unassignTag,
  normalizeTagSerial,
  listNotifications,
  getUnreadNotificationCount,
  markNotificationRead,
  listOwnerScans,
  requestPhoneChallenge,
  verifyPhoneOtp,
  updateAccountSettings,
  changePassword,
  logoutUser,
  logoutAllSessions,
  getAccountDataExport,
  type Pet,
  type PetCreateInput,
  type PetVisibility,
  type PetLastScanDetail,
  type TagRecord,
  type NotificationItem,
  type OwnerScanEvent,
  resolveMediaUrl,
} from "@/lib/api";

export const Route = createFileRoute("/dashboard")({
  ssr: false,
  loader: async () => {
    const user = await getCurrentUser();
    if (!user) {
      throw redirect({ to: "/sign-in" });
    }
    return { user };
  },
  head: () => ({
    meta: [
      { title: "Pet dashboard — Pawgangs" },
      { name: "description", content: "See your pet's status, recent tag scans and what finders can see." },
      { property: "og:title", content: "Pet dashboard — Pawgangs" },
      { property: "og:description", content: "Your pet's status, recent tag scans and privacy settings in one place." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: DashboardLayout,
});

const NAV = [
  { icon: LayoutGrid, label: "Overview", hash: "overview" },
  { icon: PawMark, label: "My pets", hash: "pets" },
  { icon: History, label: "Scan history", hash: "scans" },
  { icon: Bell, label: "Notifications", hash: "notifications" },
  { icon: Settings, label: "Settings", hash: "settings" },
  { icon: User, label: "Profile", hash: "profile" },
];

const VISIBILITY_FIELDS = [
  { id: "name", label: "Pet's name" },
  { id: "contact", label: "Owner phone number" },
  { id: "note", label: "Friendly note" },
  { id: "medical", label: "Medical notes" },
  { id: "address", label: "Home area" },
] as const;

function DashboardLayout() {
  const navigate = useNavigate();

  async function handleSignOut() {
    await logoutUser();
    toast.success("Signed out");
    navigate({ to: "/sign-in" });
  }

  return (
    <div className="min-h-screen bg-background lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="bg-sidebar text-sidebar-foreground lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:p-6">
        <div className="flex items-center justify-between px-5 py-4 lg:block lg:p-0">
          <Logo tone="light" />
          <Link to="/" className="text-sm font-medium text-sidebar-foreground lg:hidden">Back to site</Link>
        </div>
        <nav aria-label="Dashboard" className="flex gap-1 overflow-x-auto px-4 pb-4 lg:mt-10 lg:flex-col lg:p-0">
          {NAV.map(({ icon: Icon, label, hash }, i) => (
            <Link
              key={label}
              to="/dashboard"
              hash={hash}
              className={cn(
                "flex shrink-0 cursor-pointer items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors",
                i === 0 ? "bg-sidebar-accent text-sidebar-accent-foreground" : "hover:bg-sidebar-border",
              )}
            >
              <Icon className="size-4" />
              {label}
            </Link>
          ))}
        </nav>
        <div className="mt-auto hidden lg:block">
          <div className="rounded-2xl bg-sidebar-border p-4">
            <p className="font-display text-sm font-bold text-primary-foreground">Add another pet</p>
            <p className="mt-1 text-xs text-sidebar-foreground">Every collar gets its own profile.</p>
            <Button asChild size="sm" variant="peach" className="mt-3 w-full">
              <Link to="/collars">Shop collars</Link>
            </Button>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="mt-4 flex w-full cursor-pointer items-center gap-3 px-4 py-2.5 text-left text-sm font-medium hover:text-sidebar-primary"
          >
            <LogOut className="size-4" /> Sign out
          </button>
        </div>
      </aside>

      <main className="px-5 py-8 sm:px-8 lg:px-12 lg:py-10">
        <DashboardPage />
      </main>
    </div>
  );
}

// Overview Tab
function OverviewTab({ user }: { user: Awaited<ReturnType<typeof getCurrentUser>> | null }) {
  const [pets, setPets] = useState<Pet[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadPets();
  }, []);

  async function loadPets() {
    try {
      const data = await listPets();
      setPets(data);
    } catch (err) {
      console.error("Failed to load pets:", err);
    } finally {
      setLoading(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="size-5 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Overview</span>
          <h1 className="mt-2 text-4xl font-extrabold">Welcome back, {user?.email.split("@")[0] || "pet parent"}.</h1>
        </div>
      </div>

      {pets.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <PawMark className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No pets yet</h3>
          <p className="mt-2 text-muted-foreground">Add your first pet to get started with Pawgangs.</p>
          <Button asChild className="mt-6" size="lg">
            <Link to="/collars">Get a smart collar</Link>
          </Button>
        </div>
      ) : (
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {pets.map((pet) => (
            <PetCard key={pet.id} pet={pet} />
          ))}
        </div>
      )}
    </div>
  );
}

function PetCard({ pet }: { pet: Pet }) {
  const [lost, setLost] = useState(pet.status === "lost");
  const [shared, setShared] = useState<Record<string, boolean>>({});
  const [loadingLost, setLoadingLost] = useState(false);
  const [loadingVisibility, setLoadingVisibility] = useState(false);

  useEffect(() => {
    loadVisibility();
  }, [pet.id]);

  async function loadVisibility() {
    try {
      const vis = await getPetVisibility(pet.id);
      setShared(vis.visibility || {});
    } catch {
      // Default to empty
    }
  }

  async function toggleLostMode() {
    setLoadingLost(true);
    try {
      const newStatus = lost ? "normal" : "lost";
      const updated = await setPetLostMode(pet.id, { status: newStatus, lost_message: lost ? null : "Please call me if found!" });
      setLost(!lost);
      toast.success(lost ? "Pet marked as found" : "Pet marked as lost");
    } catch (err) {
      toast.error("Failed to update lost status");
    } finally {
      setLoadingLost(false);
    }
  }

  async function toggleVisibility(field: string) {
    setLoadingVisibility(true);
    try {
      const newVisibility = { ...shared, [field]: !shared[field] };
      await updatePetVisibility(pet.id, newVisibility);
      setShared(newVisibility);
    } catch (err) {
      toast.error("Failed to update visibility");
    } finally {
      setLoadingVisibility(false);
    }
  }

  const sharedCount = Object.values(shared).filter(Boolean).length;
  const photoSrc = resolveMediaUrl(pet.photo_url);

  return (
    <div className="overflow-hidden rounded-3xl border border-border bg-card">
      <div className="grid sm:grid-cols-[220px_1fr]">
        <div className="relative h-56 sm:h-full">
          {photoSrc ? (
            <img src={photoSrc} alt={pet.name} className="h-full w-full object-cover object-top" />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-muted">
              <PawMark className="size-12 text-muted-foreground" />
            </div>
          )}
          {lost && (
            <div className="absolute inset-0 bg-danger/10 flex items-center justify-center">
              <span className="rounded-full bg-danger-soft px-3 py-1 text-xs font-semibold text-danger">LOST</span>
            </div>
          )}
        </div>
        <div className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-2xl font-extrabold">{pet.name}</h2>
            {lost ? (
              <span className="rounded-full bg-danger-soft px-3 py-1 text-xs font-semibold text-danger">Marked as lost</span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-success-soft px-3 py-1 text-xs font-semibold text-success">
                <span className="size-1.5 rounded-full bg-success" /> Safe at home
              </span>
            )}
          </div>
          <p className="mt-1 text-muted-foreground capitalize">{pet.species} · {pet.breed || "Unknown breed"} · {pet.age_display || "Age unknown"}</p>

          {lost && pet.lost_message && (
            <div className="mt-4 rounded-xl border border-danger/30 bg-danger-soft p-4">
              <p className="font-serif text-lg leading-snug text-ink">"{pet.lost_message}"</p>
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant={lost ? "default" : "destructive"} size="sm" onClick={toggleLostMode} disabled={loadingLost}>
              {loadingLost ? <Loader2 className="size-3.5 animate-spin" /> : lost ? "Mark as found" : "Mark as lost"}
            </Button>
            <Button variant="soft" size="sm" onClick={() => { /* Navigation to edit pet would go here */ }}>
              Edit profile
            </Button>
          </div>

          <div className="mt-6 rounded-xl border border-border bg-background/60 p-4">
            <div className="flex items-center justify-between">
              <div>
                <span className="eyebrow">Privacy</span>
                <h4 className="mt-1 font-bold">{sharedCount} details shared</h4>
              </div>
              <Eye className="size-5 text-muted-foreground" />
            </div>
            <p className="mt-1 text-xs text-muted-foreground">What a finder can see when they tap.</p>
            <ul className="mt-4 space-y-3">
              {VISIBILITY_FIELDS.map((field) => (
                <li key={field.id} className="flex items-center justify-between gap-3">
                  <label htmlFor={`share-${pet.id}-${field.id}`} className="text-sm text-foreground">{field.label}</label>
                  <Switch
                    id={`share-${pet.id}-${field.id}`}
                    checked={shared[field.id] ?? false}
                    onCheckedChange={(v) => toggleVisibility(field.id)}
                    disabled={loadingVisibility}
                  />
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}

// My Pets Tab
function MyPetsTab() {
  const [pets, setPets] = useState<Pet[]>([]);
  const [loading, setLoading] = useState(true);
  const [showAddDialog, setShowAddDialog] = useState(false);
  const [editingPet, setEditingPet] = useState<Pet | null>(null);

  useEffect(() => {
    loadPets();
  }, []);

  async function loadPets() {
    try {
      const data = await listPets();
      setPets(data);
    } catch (err) {
      console.error("Failed to load pets:", err);
    } finally {
      setLoading(false);
    }
  }

  async function handlePetSaved(savedPet: Pet) {
    setShowAddDialog(false);
    setEditingPet(null);
    toast.success(editingPet ? `${savedPet.name}'s profile updated` : `${savedPet.name} registered!`);
  }

  async function handleDelete(petId: string) {
    if (!confirm("Are you sure you want to delete this pet? This action cannot be undone.")) return;
    try {
      await deletePet(petId);
      toast.success("Pet deleted");
      loadPets();
    } catch (err) {
      toast.error("Failed to delete pet");
    }
  }

  if (loading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="size-5 animate-spin text-primary" /></div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <span className="eyebrow">My pets</span>
          <h2 className="mt-1 text-3xl font-bold">Your pet profiles ({pets.length})</h2>
        </div>
        <Button onClick={() => { setEditingPet(null); setShowAddDialog(true); }}>
          <Plus className="size-4" /> Add pet
        </Button>
      </div>

      {pets.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <PawMark className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No pets yet</h3>
          <p className="mt-2 text-muted-foreground">Add your first pet to get started with Pawgangs.</p>
          <Button onClick={() => setShowAddDialog(true)} className="mt-6" size="lg">
            Add pet
          </Button>
        </div>
      ) : (
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {pets.map((pet) => (
            <PetCard key={pet.id} pet={pet} />
          ))}
        </div>
      )}

      <PetFormDialog
        open={showAddDialog}
        onOpenChange={setShowAddDialog}
        pet={editingPet}
        onSaved={handlePetSaved}
      />
    </div>
  );
}

// Scan History Tab
function ScanHistoryTab() {
  const [scans, setScans] = useState<OwnerScanEvent[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadScans();
  }, []);

  async function loadScans() {
    try {
      const data = await listOwnerScans({ limit: 50 });
      setScans(data);
    } catch (err) {
      console.error("Failed to load scans:", err);
    } finally {
      setLoading(false);
    }
  }

  if (loading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="size-5 animate-spin text-primary" /></div>;
  }

  return (
    <div className="space-y-4">
      <div>
        <span className="eyebrow">Scan history</span>
        <h2 className="mt-1 text-3xl font-bold">Recent tag scans</h2>
      </div>

      {scans.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <History className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No scans yet</h3>
          <p className="mt-2 text-muted-foreground">Tag scans will appear here when someone finds your pet.</p>
        </div>
      ) : (
        <div className="rounded-3xl border border-border bg-card overflow-hidden">
          <ul className="divide-y divide-border">
            {scans.map((scan) => (
              <li key={scan.id} className="flex items-center gap-4 p-4 hover:bg-muted/50">
                <div className={`grid size-11 shrink-0 place-items-center rounded-xl ${getScanTone(scan.location_provenance)}`}>
                  {getScanIcon(scan.location_provenance)}
                </div>
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-foreground truncate">{scan.coarse_area || `${scan.pet_name}'s tag scanned`}</p>
                  <p className="text-sm text-muted-foreground">{scan.coarse_area || "Location not shared"}</p>
                </div>
                <time className="text-xs text-muted-foreground whitespace-nowrap">{new Date(scan.created_at).toLocaleDateString()}</time>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function getScanTone(provenance: string): string {
  switch (provenance) {
    case "finder_granted": return "bg-tile-sky text-ink";
    case "finder_denied": return "bg-tile-rose text-coral";
    case "owner_shared": return "bg-success-soft text-success";
    default: return "bg-secondary text-ink";
  }
}

function getScanIcon(provenance: string) {
  switch (provenance) {
    case "finder_granted": return <MapPin className="size-4" />;
    case "finder_denied": return <Eye className="size-4" />;
    case "owner_shared": return <PencilLine className="size-4" />;
    default: return <History className="size-4" />;
  }
}

// Notifications Tab
function NotificationsTab() {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadNotifications();
    loadUnreadCount();
  }, []);

  async function loadNotifications() {
    try {
      const data = await listNotifications({ limit: 50 });
      setNotifications(data);
    } catch (err) {
      console.error("Failed to load notifications:", err);
    } finally {
      setLoading(false);
    }
  }

  async function loadUnreadCount() {
    try {
      const res = await getUnreadNotificationCount();
      setUnreadCount(res.unread_count);
    } catch {
      // Ignore
    }
  }

  async function handleMarkRead(id: string) {
    try {
      await markNotificationRead(id);
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true, read_at: new Date().toISOString() } : n)));
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch (err) {
      toast.error("Failed to mark as read");
    }
  }

  if (loading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="size-5 animate-spin text-primary" /></div>;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <span className="eyebrow">Notifications</span>
          <h2 className="mt-1 text-3xl font-bold">Alerts & updates {unreadCount > 0 && <span className="ml-2 rounded-full bg-primary px-2 py-0.5 text-xs font-bold text-primary-foreground">{unreadCount}</span>}</h2>
        </div>
      </div>

      {notifications.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <Bell className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No notifications</h3>
          <p className="mt-2 text-muted-foreground">You'll see alerts here when your pet's tag is scanned.</p>
        </div>
      ) : (
        <div className="rounded-3xl border border-border bg-card overflow-hidden">
          <ul className="divide-y divide-border">
            {notifications.map((notif) => (
              <li key={notif.id} className={`flex items-start gap-4 p-4 transition-colors ${!notif.is_read ? "bg-muted/30" : "hover:bg-muted/50"}`}>
                <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
                  <Bell className="size-4" />
                </div>
                <div className="flex-1 min-w-0">
                  <p className={`font-medium ${!notif.is_read ? "text-foreground" : "text-muted-foreground"}`}>{notif.title}</p>
                  <p className="text-sm text-muted-foreground">{notif.message}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{notif.coarse_location || "Location not shared"} · {new Date(notif.created_at).toLocaleString()}</p>
                </div>
                {!notif.is_read && (
                  <Button variant="ghost" size="icon" onClick={() => handleMarkRead(notif.id)} className="text-muted-foreground hover:text-primary">
                    <span className="sr-only">Mark as read</span>
                    <Bell className="size-4" />
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// Settings Tab
function SettingsTab({ user }: { user: Awaited<ReturnType<typeof getCurrentUser>> }) {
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
      const res = await requestPhoneChallenge({ phone_number: phoneInput.trim(), is_whatsapp_enabled: true });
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
      // Refresh user data would be ideal here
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
      await changePassword({ current_password: currentPassword, new_password: newPassword, confirm_password: confirmPassword });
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
              Account: <span className="font-medium text-ink">{user?.email}</span> · Status:{' '}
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
                {isLoading ? "Sending..." : user?.phone_verified_at ? "Update & verify" : "Verify via WhatsApp"}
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
              <p className="text-xs text-foreground">Enter the 6-digit WhatsApp code sent to {maskedPhone}.</p>
              <div className="flex gap-2">
                <Input
                  aria-label="Phone verification OTP"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="123456"
                  className="h-10 w-32 rounded-xl border border-input bg-background px-3 text-center font-mono font-bold"
                />
                <Button size="sm" disabled={otpCode.length !== 6 || isLoading} onClick={handleVerifyPhone}>
                  Verify OTP
                </Button>
              </div>
            </div>
          )}

          <div className="space-y-4 border-t border-border pt-4">
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-ink">WhatsApp finder contact link</p>
                <p className="text-xs text-muted-foreground">Allow finders to message you on WhatsApp.</p>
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
                <p className="text-xs text-muted-foreground">Receive an automatic WhatsApp alert when a tag is scanned.</p>
              </div>
              <Switch
                aria-label="Enable automated WhatsApp scan alerts"
                checked={user?.whatsapp_alerts_enabled}
                disabled={isLoading || !user?.phone_verified_at}
                onCheckedChange={(val) => void updateAccountSettings({ whatsapp_alerts_enabled: val })}
              />
            </div>
          </div>
        </div>

        <div className="space-y-6">
          {user?.has_password && (
            <form onSubmit={handlePasswordChange} className="rounded-3xl border border-border bg-card p-7 space-y-4">
              <div>
                <span className="eyebrow">Security</span>
                <h3 className="mt-1 text-2xl font-bold">Change password</h3>
              </div>
              <div>
                <Label htmlFor="cur-pw" className="text-sm font-medium">Current password</Label>
                <Input
                  id="cur-pw"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setCurrentPassword(e.target.value)}
                  className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                />
              </div>
              <div>
                <Label htmlFor="new-pw" className="text-sm font-medium">New password (15+ chars, no spaces)</Label>
                <Input
                  id="new-pw"
                  type="password"
                  required
                  value={newPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setNewPassword(e.target.value)}
                  className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                />
              </div>
              <div>
                <Label htmlFor="conf-pw" className="text-sm font-medium">Confirm new password</Label>
                <Input
                  id="conf-pw"
                  type="password"
                  required
                  value={confirmPassword}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setConfirmPassword(e.target.value)}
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
              <Button type="button" variant="outline" disabled={isLoading} onClick={handleExportData}>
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

// Profile Tab
function ProfileTab({ user }: { user: Awaited<ReturnType<typeof getCurrentUser>> }) {
  return (
    <div className="space-y-6">
      <div>
        <span className="eyebrow">Profile</span>
        <h2 className="mt-1 text-3xl font-bold">Your account</h2>
      </div>

      <div className="rounded-3xl border border-border bg-card p-7 space-y-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-sm text-muted-foreground">Email</dt>
            <dd className="mt-1 font-medium text-ink">{user?.email}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Status</dt>
            <dd className="mt-1 font-medium capitalize text-success">{user?.status}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Phone</dt>
            <dd className="mt-1 font-medium text-ink">{user?.phone_number || "Not verified"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">WhatsApp</dt>
            <dd className="mt-1 font-medium">{user?.is_whatsapp_enabled ? "Enabled" : "Disabled"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Scan alerts</dt>
            <dd className="mt-1 font-medium">{user?.whatsapp_alerts_enabled ? "Enabled" : "Disabled"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Has password</dt>
            <dd className="mt-1 font-medium">{user?.has_password ? "Yes" : "No (OAuth only)"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Member since</dt>
            <dd className="mt-1 font-medium text-ink">{user?.created_at ? new Date(user.created_at).toLocaleDateString() : "Unknown"}</dd>
          </div>
        </dl>
      </div>
    </div>
  );
}

// Main Dashboard Page with Tabs
function DashboardPage() {
  const { user } = Route.useLoaderData();

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Overview</span>
          <h1 className="mt-2 text-4xl font-extrabold">Welcome back, {user?.email.split("@")[0] || "pet parent"}.</h1>
        </div>
        <span className="rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground">
          Live data
        </span>
      </div>

      <Tabs defaultValue="overview" className="w-full">
        <TabsList className="grid w-full grid-cols-6">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="pets">My pets</TabsTrigger>
          <TabsTrigger value="scans">Scan history</TabsTrigger>
          <TabsTrigger value="notifications">Notifications</TabsTrigger>
          <TabsTrigger value="settings">Settings</TabsTrigger>
          <TabsTrigger value="profile">Profile</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-6">
          <OverviewTab user={user} />
        </TabsContent>
        <TabsContent value="pets" className="mt-6">
          <MyPetsTab />
        </TabsContent>
        <TabsContent value="scans" className="mt-6">
          <ScanHistoryTab />
        </TabsContent>
        <TabsContent value="notifications" className="mt-6">
          <NotificationsTab />
        </TabsContent>
        <TabsContent value="settings" className="mt-6">
          <SettingsTab user={user} />
        </TabsContent>
        <TabsContent value="profile" className="mt-6">
          <ProfileTab user={user} />
        </TabsContent>
      </Tabs>
    </div>
  );
}

// Pet Form Dialog (reused from existing frontend)
function PetFormDialog({ open, onOpenChange, pet, onSaved }: { open: boolean; onOpenChange: (open: boolean) => void; pet?: Pet | null; onSaved?: (pet: Pet) => void }) {
  const isEdit = Boolean(pet);
  const [name, setName] = useState("");
  const [species, setSpecies] = useState("dog");
  const [breed, setBreed] = useState("");
  const [ageDisplay, setAgeDisplay] = useState("");
  const [gender, setGender] = useState<"" | "male" | "female" | "unknown">("");
  const [collarColour, setCollarColour] = useState("");
  const [temperament, setTemperament] = useState("");
  const [medicalInfo, setMedicalInfo] = useState("");
  const [careInstructions, setCareInstructions] = useState("");
  const [feedingWarnings, setFeedingWarnings] = useState("");
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setPhotoFile(null);
    if (pet) {
      setName(pet.name);
      setSpecies(pet.species);
      setBreed(pet.breed ?? "");
      setAgeDisplay(pet.age_display ?? "");
      setGender((pet.gender as "male" | "female" | "unknown" | null) ?? "");
      setCollarColour(pet.collar_colour ?? "");
      setTemperament(pet.temperament ?? "");
      setMedicalInfo(pet.medical_information ?? "");
      setCareInstructions(pet.care_instructions ?? "");
      setFeedingWarnings(pet.feeding_warnings ?? "");
    } else {
      setName("");
      setSpecies("dog");
      setBreed("");
      setAgeDisplay("");
      setGender("");
      setCollarColour("");
      setTemperament("");
      setMedicalInfo("");
      setCareInstructions("");
      setFeedingWarnings("");
    }
  }, [open, pet]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!name.trim()) {
      setErrorMsg("Pet name is required.");
      return;
    }
    setIsSaving(true);
    try {
      const payload: PetCreateInput = {
        name: name.trim(),
        species: species.trim() || "dog",
        breed: breed.trim() || null,
        age_display: ageDisplay.trim() || null,
        gender: gender || null,
        collar_colour: collarColour.trim() || null,
        temperament: temperament.trim() || null,
        medical_information: medicalInfo.trim() || null,
        care_instructions: careInstructions.trim() || null,
        feeding_warnings: feedingWarnings.trim() || null,
      };

      let saved = isEdit && pet ? await updatePet(pet.id, payload) : await createPet(payload);
      if (photoFile) {
        saved = await uploadPetPhoto(saved.id, photoFile);
      }
      onSaved?.(saved);
      onOpenChange(false);
    } catch (err) {
      setErrorMsg("Could not save pet profile.");
    } finally {
      setIsSaving(false);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="pet-form-title">
      <div className="w-full max-w-lg rounded-3xl border border-border bg-card p-6 shadow-xl">
        <h2 id="pet-form-title" className="text-2xl font-bold">{isEdit ? `Edit ${pet?.name}` : "Register a new pet"}</h2>
        <p className="mt-1 text-sm text-muted-foreground">Sensitive medical and care fields default to private until you enable them in Privacy settings.</p>

        <form onSubmit={handleSubmit} className="mt-6 grid gap-4">
          {errorMsg && (
            <div role="alert" className="rounded-xl bg-destructive/10 p-3 text-sm text-destructive">
              {errorMsg}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pet-name" className="text-sm font-medium">Pet name *</Label>
              <Input id="pet-name" required value={name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setName(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="e.g. Milo" />
            </div>
            <div>
              <Label htmlFor="pet-species" className="text-sm font-medium">Species *</Label>
              <select id="pet-species" value={species} onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSpecies(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm">
                <option value="dog">Dog</option>
                <option value="cat">Cat</option>
                <option value="other">Other</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <Label htmlFor="pet-breed" className="text-sm font-medium">Breed</Label>
              <Input id="pet-breed" value={breed} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setBreed(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="e.g. Indie" />
            </div>
            <div>
              <Label htmlFor="pet-age" className="text-sm font-medium">Age</Label>
              <Input id="pet-age" value={ageDisplay} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setAgeDisplay(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="e.g. 3 years" />
            </div>
            <div>
              <Label htmlFor="pet-gender" className="text-sm font-medium">Gender</Label>
              <select id="pet-gender" value={gender} onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setGender(e.target.value as "" | "male" | "female" | "unknown")} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm">
                <option value="">Unspecified</option>
                <option value="male">Male</option>
                <option value="female">Female</option>
                <option value="unknown">Unknown</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pet-collar" className="text-sm font-medium">Collar colour</Label>
              <Input id="pet-collar" value={collarColour} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setCollarColour(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="e.g. Powder blue" />
            </div>
            <div>
              <Label htmlFor="pet-temperament" className="text-sm font-medium">Friendly note / Temperament</Label>
              <Input id="pet-temperament" value={temperament} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setTemperament(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="Friendly, loves treats" />
            </div>
          </div>

          <div>
            <Label htmlFor="pet-medical" className="text-sm font-medium">Medical notes (private by default)</Label>
            <textarea id="pet-medical" rows={2} value={medicalInfo} onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) => setMedicalInfo(e.target.value)} className="mt-1 w-full rounded-xl border border-input bg-background p-3 text-sm" placeholder="Allergies, medications, vet details" />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pet-care" className="text-sm font-medium">Care instructions (private)</Label>
              <Input id="pet-care" value={careInstructions} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setCareInstructions(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="Keep indoors, shy with strangers" />
            </div>
            <div>
              <Label htmlFor="pet-feeding" className="text-sm font-medium">Feeding warnings (private)</Label>
              <Input id="pet-feeding" value={feedingWarnings} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setFeedingWarnings(e.target.value)} className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" placeholder="No chicken or dairy" />
            </div>
          </div>

          <div>
            <Label htmlFor="pet-photo" className="text-sm font-medium">Pet photo (JPEG, PNG, WEBP · max 5 MB)</Label>
            <label htmlFor="pet-photo" className="mt-1 flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-input bg-muted/40 px-4 py-3 text-sm text-muted-foreground hover:bg-muted">
              <span className="size-4">📷</span>
              <span>{photoFile ? photoFile.name : isEdit ? "Choose new photo to replace current" : "Choose a photo"}</span>
            </label>
            <input id="pet-photo" type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e: React.ChangeEvent<HTMLInputElement>) => setPhotoFile(e.target.files?.[0] ?? null)} />
          </div>

          <div className="flex gap-3 pt-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} className="flex-1">Cancel</Button>
            <Button type="submit" disabled={isSaving} className="flex-1">
              {isSaving ? <Loader2 className="size-4 animate-spin" /> : isEdit ? "Save changes" : "Register pet"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}