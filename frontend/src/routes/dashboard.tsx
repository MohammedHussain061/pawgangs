import { useEffect, useMemo, useState, type ComponentType } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, redirect } from "@tanstack/react-router";
import {
  AlertTriangle,
  Bell,
  Check,
  ExternalLink,
  Eye,
  History,
  LayoutGrid,
  Loader2,
  LogOut,
  MapPin,
  PencilLine,
  Plus,
  Settings,
  Tag,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { AccountSettingsPanel } from "@/components/dashboard/AccountSettingsPanel";
import { PetFormDialog } from "@/components/dashboard/PetFormDialog";
import { TagManagerPanel } from "@/components/dashboard/TagManagerPanel";
import { Logo, PawMark } from "@/components/site/Logo";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  AUTH_QUERY_KEY,
  ApiError,
  NOTIFICATIONS_QUERY_KEY,
  PETS_QUERY_KEY,
  SCANS_QUERY_KEY,
  TAGS_QUERY_KEY,
  UNREAD_COUNT_QUERY_KEY,
  deletePet,
  getCurrentUser,
  getPetLastScan,
  getPetVisibility,
  getUnreadNotificationCount,
  listNotifications,
  listOwnerScans,
  listPets,
  listTags,
  logoutUser,
  markNotificationRead,
  resolveMediaUrl,
  sanitizeRedirectUrl,
  setPetLostMode,
  updatePetVisibility,
  type Pet,
} from "@/lib/api";
import { fetchCurrentUserServer } from "@/lib/api/auth-server";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/dashboard")({
  beforeLoad: async ({ context, location }) => {
    const user = await context.queryClient.ensureQueryData({
      queryKey: AUTH_QUERY_KEY,
      queryFn: async () => {
        if (typeof window === "undefined") {
          return await fetchCurrentUserServer();
        }
        return await getCurrentUser();
      },
      staleTime: 60 * 1000,
    });

    if (!user) {
      const safeRedirect = sanitizeRedirectUrl(location.href) ?? "/dashboard";
      throw redirect({
        to: "/sign-in",
        search: { redirect: safeRedirect },
      });
    }

    return { user };
  },
  head: () => ({
    meta: [
      { title: "Pet dashboard — Pawgangs" },
      {
        name: "description",
        content: "See your pet's status, recent tag scans and what finders can see.",
      },
      { property: "og:title", content: "Pet dashboard — Pawgangs" },
      {
        property: "og:description",
        content: "Your pet's status, recent tag scans and privacy settings in one place.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: DashboardPage,
});

type DashboardTab = "overview" | "pets" | "tags" | "scans" | "notifications" | "settings";

const NAV: { id: DashboardTab; icon: ComponentType<{ className?: string }>; label: string }[] = [
  { id: "overview", icon: LayoutGrid, label: "Overview" },
  { id: "pets", icon: PawMark, label: "My pets" },
  { id: "tags", icon: Tag, label: "Tags" },
  { id: "scans", icon: History, label: "Scan history" },
  { id: "notifications", icon: Bell, label: "Notifications" },
  { id: "settings", icon: Settings, label: "Settings" },
];

const VISIBILITY_FIELDS: { id: string; label: string }[] = [
  { id: "breed", label: "Breed" },
  { id: "age_display", label: "Age" },
  { id: "gender", label: "Gender" },
  { id: "coat_colour", label: "Coat colour" },
  { id: "collar_colour", label: "Collar colour" },
  { id: "temperament", label: "Friendly note / temperament" },
  { id: "distinguishing_features", label: "Distinguishing features" },
  { id: "responds_to_names", label: "Responds to names" },
  { id: "medical_information", label: "Medical notes" },
  { id: "care_instructions", label: "Care instructions" },
  { id: "feeding_warnings", label: "Feeding warnings" },
];

function DashboardPage() {
  const { user: initialUser } = Route.useRouteContext();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<DashboardTab>("overview");
  const [selectedPetId, setSelectedPetId] = useState<string | null>(null);
  const [petDialogOpen, setPetDialogOpen] = useState(false);
  const [editingPet, setEditingPet] = useState<Pet | null>(null);
  const [deletingPet, setDeletingPet] = useState<Pet | null>(null);
  const [lostMessageDraft, setLostMessageDraft] = useState("");
  const [showLostPrompt, setShowLostPrompt] = useState(false);

  const userQuery = useQuery({
    queryKey: AUTH_QUERY_KEY,
    queryFn: () => getCurrentUser(),
    initialData: initialUser,
  });
  const user = userQuery.data ?? initialUser;

  const petsQuery = useQuery({
    queryKey: PETS_QUERY_KEY,
    queryFn: () => listPets(),
  });
  const tagsQuery = useQuery({
    queryKey: TAGS_QUERY_KEY,
    queryFn: () => listTags(),
  });
  const scansQuery = useQuery({
    queryKey: SCANS_QUERY_KEY,
    queryFn: () => listOwnerScans({ limit: 50 }),
  });
  const notificationsQuery = useQuery({
    queryKey: NOTIFICATIONS_QUERY_KEY,
    queryFn: () => listNotifications({ limit: 50 }),
  });
  const unreadQuery = useQuery({
    queryKey: UNREAD_COUNT_QUERY_KEY,
    queryFn: () => getUnreadNotificationCount(),
  });

  const pets = useMemo(() => petsQuery.data ?? [], [petsQuery.data]);
  const tags = tagsQuery.data ?? [];
  const scans = scansQuery.data ?? [];
  const notifications = notificationsQuery.data ?? [];
  const unreadCount = unreadQuery.data?.unread_count ?? 0;

  useEffect(() => {
    if (pets.length === 0) {
      setSelectedPetId(null);
    } else if (!selectedPetId || !pets.some((p) => p.id === selectedPetId)) {
      setSelectedPetId(pets[0]!.id);
    }
  }, [pets, selectedPetId]);

  const activePet = pets.find((p) => p.id === selectedPetId) ?? pets[0] ?? null;
  const activeTag = activePet
    ? (tags.find((t) => t.assigned_pet_id === activePet.id) ?? null)
    : null;

  const visibilityQuery = useQuery({
    queryKey: ["pet-visibility", activePet?.id],
    queryFn: () => getPetVisibility(activePet!.id),
    enabled: Boolean(activePet),
  });

  const lastScanQuery = useQuery({
    queryKey: ["pet-last-scan", activePet?.id],
    queryFn: () => getPetLastScan(activePet!.id),
    enabled: Boolean(activePet),
  });

  const lostModeMutation = useMutation({
    mutationFn: ({
      petId,
      status,
      lost_message,
    }: {
      petId: string;
      status: "normal" | "lost";
      lost_message?: string | null;
    }) => setPetLostMode(petId, { status, lost_message: lost_message ?? null }),
    onSuccess: async (updated) => {
      await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
      setShowLostPrompt(false);
      setLostMessageDraft("");
      toast.success(
        updated.status === "lost"
          ? `${updated.name} marked as lost`
          : `${updated.name} marked as safe`,
      );
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not update lost mode.");
    },
  });

  const visibilityMutation = useMutation({
    mutationFn: ({ petId, visibility }: { petId: string; visibility: Record<string, boolean> }) =>
      updatePetVisibility(petId, visibility),
    onSuccess: (updated) => {
      queryClient.setQueryData(["pet-visibility", updated.pet_id], updated);
      toast.success("Privacy settings saved");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not update visibility.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (petId: string) => deletePet(petId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
      await queryClient.invalidateQueries({ queryKey: TAGS_QUERY_KEY });
      setDeletingPet(null);
      toast.success("Pet profile removed");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not remove pet.");
    },
  });

  const markReadMutation = useMutation({
    mutationFn: (notificationId: string) => markNotificationRead(notificationId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: NOTIFICATIONS_QUERY_KEY });
      await queryClient.invalidateQueries({ queryKey: UNREAD_COUNT_QUERY_KEY });
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not mark notification as read.");
    },
  });

  async function handleSignOut() {
    try {
      await logoutUser();
    } catch {
      // Session may already be invalid
    }
    queryClient.clear();
    window.location.href = "/sign-in";
  }

  const displayName = user.email.includes("@") ? user.email.split("@")[0]! : "Pet Parent";
  const formattedName = displayName.charAt(0).toUpperCase() + displayName.slice(1);
  const visMap = visibilityQuery.data?.visibility ?? {};
  const sharedCount = VISIBILITY_FIELDS.filter((f) => visMap[f.id]).length;

  return (
    <div className="min-h-screen bg-background lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="bg-sidebar text-sidebar-foreground lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:p-6">
        <div className="flex items-center justify-between px-5 py-4 lg:block lg:p-0">
          <Logo tone="light" />
          <div className="flex items-center gap-3 lg:hidden">
            <Link to="/" className="text-sm font-medium text-sidebar-foreground">
              Home
            </Link>
            <button
              type="button"
              onClick={handleSignOut}
              className="flex items-center gap-1 text-sm font-medium text-sidebar-foreground hover:text-sidebar-primary"
            >
              <LogOut className="size-3.5" /> Sign out
            </button>
          </div>
        </div>

        <nav
          aria-label="Dashboard"
          className="flex gap-1 overflow-x-auto px-4 pb-4 lg:mt-10 lg:flex-col lg:p-0"
        >
          {NAV.map(({ id, icon: Icon, label }) => {
            const active = tab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex shrink-0 items-center justify-between gap-3 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-sidebar-accent text-sidebar-accent-foreground"
                    : "hover:bg-sidebar-border",
                )}
              >
                <span className="flex items-center gap-3">
                  <Icon className="size-4" />
                  {label}
                </span>
                {id === "notifications" && unreadCount > 0 && (
                  <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-bold text-ink">
                    {unreadCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="mt-auto hidden lg:block">
          <div className="rounded-2xl bg-sidebar-border p-4">
            <p className="font-display text-sm font-bold text-primary-foreground">Register a pet</p>
            <p className="mt-1 text-xs text-sidebar-foreground">
              Add a profile and link a Pawgangs tag.
            </p>
            <Button
              type="button"
              size="sm"
              variant="peach"
              className="mt-3 w-full"
              onClick={() => {
                setEditingPet(null);
                setPetDialogOpen(true);
              }}
            >
              <Plus className="size-4" /> New pet
            </Button>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="mt-4 flex w-full items-center gap-3 px-4 py-2.5 text-sm font-medium text-sidebar-foreground transition-colors hover:text-sidebar-primary"
          >
            <LogOut className="size-4" /> Sign out
          </button>
        </div>
      </aside>

      <main className="px-5 py-8 sm:px-8 lg:px-12 lg:py-10">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <span className="eyebrow">{NAV.find((n) => n.id === tab)?.label}</span>
            <h1 className="mt-2 text-4xl font-extrabold">Welcome back, {formattedName}.</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setEditingPet(null);
                setPetDialogOpen(true);
              }}
            >
              <Plus className="size-4" /> Add pet
            </Button>
            <span className="rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground">
              {user.email}
            </span>
          </div>
        </div>

        {(tab === "overview" || tab === "pets") && (
          <div className="mt-8 space-y-6">
            {petsQuery.isLoading ? (
              <div className="flex items-center justify-center rounded-3xl border border-border bg-card py-20 text-muted-foreground">
                <Loader2 className="mr-2 size-6 animate-spin" /> Loading your pets...
              </div>
            ) : pets.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-border bg-card p-10 text-center">
                <PawMark className="mx-auto size-10 text-primary" />
                <h2 className="mt-4 text-2xl font-bold">No pets registered yet</h2>
                <p className="mx-auto mt-2 max-w-md text-sm text-muted-foreground">
                  Start by creating your pet’s profile and uploading a photo, then verify your phone
                  in Settings and claim your Pawgangs tag.
                </p>
                <div className="mt-6 flex flex-wrap justify-center gap-3">
                  <Button
                    type="button"
                    onClick={() => {
                      setEditingPet(null);
                      setPetDialogOpen(true);
                    }}
                  >
                    <Plus className="size-4" /> Register your first pet
                  </Button>
                  <Button type="button" variant="outline" onClick={() => setTab("tags")}>
                    <Tag className="size-4" /> Claim a tag
                  </Button>
                </div>
              </div>
            ) : (
              <>
                {pets.length > 1 && (
                  <div className="flex flex-wrap gap-2">
                    {pets.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setSelectedPetId(p.id)}
                        className={cn(
                          "rounded-full border px-4 py-1.5 text-sm font-medium transition-colors",
                          activePet?.id === p.id
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-card hover:border-primary/40",
                        )}
                      >
                        {p.name}
                      </button>
                    ))}
                  </div>
                )}

                {activePet && (
                  <>
                    {activePet.status === "lost" && (
                      <div
                        role="status"
                        className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-danger/30 bg-danger-soft p-5"
                      >
                        <div className="flex items-start gap-3">
                          <AlertTriangle className="mt-0.5 size-5 text-danger" />
                          <div>
                            <p className="font-display font-bold text-danger">
                              {activePet.name} is marked as lost.
                            </p>
                            <p className="text-sm text-foreground">
                              {activePet.lost_message ||
                                "Finders see your lost alert when scanning this pet's tag."}
                            </p>
                          </div>
                        </div>
                        <Button
                          disabled={lostModeMutation.isPending}
                          onClick={() =>
                            lostModeMutation.mutate({ petId: activePet.id, status: "normal" })
                          }
                        >
                          Mark as safe
                        </Button>
                      </div>
                    )}

                    <div className="grid gap-6 xl:grid-cols-3">
                      <div className="overflow-hidden rounded-3xl border border-border bg-card xl:col-span-2">
                        <div className="grid sm:grid-cols-[220px_1fr]">
                          <div className="bg-muted flex items-center justify-center">
                            {resolveMediaUrl(activePet.photo_url) ? (
                              <img
                                src={resolveMediaUrl(activePet.photo_url)!}
                                alt={activePet.name}
                                className="h-56 w-full object-cover object-top sm:h-full"
                              />
                            ) : (
                              <div className="flex h-56 w-full flex-col items-center justify-center text-muted-foreground sm:h-full">
                                <PawMark className="size-10 opacity-40" />
                                <span className="mt-2 text-xs">No photo</span>
                              </div>
                            )}
                          </div>
                          <div className="p-7">
                            <div className="flex flex-wrap items-center justify-between gap-3">
                              <h2 className="text-4xl font-extrabold">{activePet.name}</h2>
                              {activePet.status === "lost" ? (
                                <span className="rounded-full bg-danger-soft px-3 py-1 text-xs font-semibold text-danger">
                                  Marked as lost
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1.5 rounded-full bg-success-soft px-3 py-1 text-xs font-semibold text-success">
                                  <span className="size-1.5 rounded-full bg-success" /> Safe at home
                                </span>
                              )}
                            </div>
                            <p className="mt-1 capitalize text-muted-foreground">
                              {[activePet.species, activePet.breed, activePet.age_display]
                                .filter(Boolean)
                                .join(" · ")}
                            </p>
                            <dl className="mt-6 divide-y divide-border text-[15px]">
                              <div className="flex justify-between gap-4 py-3">
                                <dt className="text-muted-foreground">Tag</dt>
                                <dd className="font-mono font-medium text-foreground">
                                  {activeTag ? activeTag.display_serial : "Not assigned"}
                                </dd>
                              </div>
                              <div className="flex justify-between gap-4 py-3">
                                <dt className="text-muted-foreground">Last tapped</dt>
                                <dd className="font-medium text-foreground">
                                  {activePet.last_scanned_at
                                    ? new Date(activePet.last_scanned_at).toLocaleString()
                                    : "No scans yet"}
                                </dd>
                              </div>
                              <div className="flex justify-between gap-4 py-3">
                                <dt className="text-muted-foreground">Last area</dt>
                                <dd className="font-medium text-foreground">
                                  {activePet.last_scanned_location ?? "Location not shared"}
                                </dd>
                              </div>
                            </dl>

                            {showLostPrompt && activePet.status !== "lost" && (
                              <div className="mt-4 rounded-2xl border border-danger/20 bg-danger-soft/50 p-4 space-y-3">
                                <label
                                  htmlFor="lost-msg"
                                  className="text-xs font-semibold text-ink"
                                >
                                  Optional message shown to finders
                                </label>
                                <input
                                  id="lost-msg"
                                  value={lostMessageDraft}
                                  onChange={(e) => setLostMessageDraft(e.target.value)}
                                  placeholder="e.g. Last seen near Indiranagar 100ft Rd, gentle but shy."
                                  className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                                />
                                <div className="flex gap-2">
                                  <Button
                                    size="sm"
                                    variant="destructive"
                                    disabled={lostModeMutation.isPending}
                                    onClick={() =>
                                      lostModeMutation.mutate({
                                        petId: activePet.id,
                                        status: "lost",
                                        lost_message: lostMessageDraft.trim() || null,
                                      })
                                    }
                                  >
                                    Confirm lost mode
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => setShowLostPrompt(false)}
                                  >
                                    Cancel
                                  </Button>
                                </div>
                              </div>
                            )}

                            <div className="mt-6 flex flex-wrap gap-3">
                              {activePet.status === "lost" ? (
                                <Button
                                  disabled={lostModeMutation.isPending}
                                  onClick={() =>
                                    lostModeMutation.mutate({
                                      petId: activePet.id,
                                      status: "normal",
                                    })
                                  }
                                >
                                  Mark as safe
                                </Button>
                              ) : (
                                <Button
                                  variant="destructive"
                                  onClick={() => setShowLostPrompt(true)}
                                >
                                  Mark as lost
                                </Button>
                              )}
                              <Button
                                variant="soft"
                                onClick={() => {
                                  setEditingPet(activePet);
                                  setPetDialogOpen(true);
                                }}
                              >
                                <PencilLine /> Edit profile
                              </Button>
                              <Button variant="outline" onClick={() => setDeletingPet(activePet)}>
                                <Trash2 className="size-4 text-destructive" /> Remove
                              </Button>
                            </div>
                          </div>
                        </div>
                      </div>

                      <div className="rounded-3xl border border-border bg-card p-7">
                        <div className="flex items-center justify-between">
                          <div>
                            <span className="eyebrow">Privacy</span>
                            <h3 className="mt-1 text-xl font-bold">{sharedCount} fields public</h3>
                          </div>
                          <Eye className="size-5 text-muted-foreground" />
                        </div>
                        <p className="mt-1 text-sm text-muted-foreground">
                          Controls optional details shown on public finder scans.
                        </p>
                        <ul className="mt-5 space-y-3">
                          {VISIBILITY_FIELDS.map((field) => (
                            <li key={field.id} className="flex items-center justify-between gap-3">
                              <label
                                htmlFor={`vis-${field.id}`}
                                className="text-sm text-foreground"
                              >
                                {field.label}
                              </label>
                              <Switch
                                id={`vis-${field.id}`}
                                checked={Boolean(visMap[field.id])}
                                disabled={visibilityQuery.isLoading || visibilityMutation.isPending}
                                onCheckedChange={(checked) =>
                                  visibilityMutation.mutate({
                                    petId: activePet.id,
                                    visibility: { ...visMap, [field.id]: checked },
                                  })
                                }
                              />
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    <div className="grid gap-6 xl:grid-cols-3">
                      <div className="rounded-3xl border border-border bg-card p-7 xl:col-span-2">
                        <div className="flex items-center justify-between">
                          <h3 className="text-xl font-bold">Recent notifications</h3>
                          <button
                            type="button"
                            onClick={() => setTab("notifications")}
                            className="text-xs font-semibold text-ink underline"
                          >
                            View all
                          </button>
                        </div>
                        {notifications.length === 0 ? (
                          <p className="mt-4 text-sm text-muted-foreground">
                            No scan notifications yet.
                          </p>
                        ) : (
                          <ul className="mt-4 space-y-2">
                            {notifications.slice(0, 4).map((n) => (
                              <li
                                key={n.id}
                                className="flex items-center justify-between gap-3 rounded-2xl border border-border/60 p-3 text-sm"
                              >
                                <div>
                                  <p className="font-medium text-ink">{n.title}</p>
                                  <p className="text-xs text-muted-foreground">{n.message}</p>
                                </div>
                                {!n.is_read && (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => markReadMutation.mutate(n.id)}
                                  >
                                    Mark read
                                  </Button>
                                )}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>

                      <div className="rounded-3xl border border-border bg-secondary p-7">
                        <span className="eyebrow">Last scan (privacy-safe)</span>
                        {lastScanQuery.isLoading ? (
                          <p className="mt-3 text-sm text-muted-foreground">Loading last scan...</p>
                        ) : !lastScanQuery.data?.scan_id ? (
                          <p className="mt-3 text-sm text-muted-foreground">
                            No scans recorded for {activePet.name} yet.
                          </p>
                        ) : (
                          <div className="mt-3 space-y-2">
                            <h3 className="text-xl font-bold">
                              {lastScanQuery.data.coarse_area ?? "Location not shared"}
                            </h3>
                            <p className="text-xs text-muted-foreground">
                              {lastScanQuery.data.scanned_at
                                ? new Date(lastScanQuery.data.scanned_at).toLocaleString()
                                : ""}{" "}
                              · Provenance: {lastScanQuery.data.location_provenance}
                              {lastScanQuery.data.uncertainty_radius_meters
                                ? ` (~${Math.round(lastScanQuery.data.uncertainty_radius_meters / 1000)} km radius)`
                                : ""}
                            </p>
                            {lastScanQuery.data.generalized_latitude !== null &&
                              lastScanQuery.data.generalized_longitude !== null && (
                                <a
                                  href={`https://www.google.com/maps/search/?api=1&query=${lastScanQuery.data.generalized_latitude},${lastScanQuery.data.generalized_longitude}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="mt-2 inline-flex items-center gap-1.5 text-xs font-semibold text-ink underline"
                                >
                                  <MapPin className="size-3.5" /> Open generalized area in Google
                                  Maps <ExternalLink className="size-3" />
                                </a>
                              )}
                          </div>
                        )}
                      </div>
                    </div>
                  </>
                )}
              </>
            )}
          </div>
        )}

        {tab === "tags" && (
          <div className="mt-8">
            <TagManagerPanel
              pets={pets}
              phoneVerified={Boolean(user.phone_verified_at)}
              onGoToSettings={() => setTab("settings")}
            />
          </div>
        )}

        {tab === "scans" && (
          <div className="mt-8 rounded-3xl border border-border bg-card p-7">
            <h2 className="text-2xl font-bold">Scan history</h2>
            {scansQuery.isLoading ? (
              <div className="flex items-center justify-center py-12 text-muted-foreground">
                <Loader2 className="mr-2 size-5 animate-spin" /> Loading scan history...
              </div>
            ) : scans.length === 0 ? (
              <p className="mt-4 text-sm text-muted-foreground">
                No scans recorded across your tags yet.
              </p>
            ) : (
              <ul className="mt-5 divide-y divide-border">
                {scans.map((scan) => (
                  <li
                    key={scan.id}
                    className="flex flex-wrap items-center justify-between gap-4 py-4 text-sm"
                  >
                    <div>
                      <p className="font-semibold text-ink">{scan.pet_name}</p>
                      <p className="text-muted-foreground">
                        {scan.coarse_area ?? "Location not shared"} · Consent:{" "}
                        {scan.location_consent_status} ({scan.location_provenance})
                      </p>
                    </div>
                    <time className="text-xs text-muted-foreground">
                      {new Date(scan.created_at).toLocaleString()}
                    </time>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {tab === "notifications" && (
          <div className="mt-8 rounded-3xl border border-border bg-card p-7">
            <h2 className="text-2xl font-bold">Notifications</h2>
            {notificationsQuery.isLoading ? (
              <div className="flex items-center justify-center py-12 text-muted-foreground">
                <Loader2 className="mr-2 size-5 animate-spin" /> Loading notifications...
              </div>
            ) : notifications.length === 0 ? (
              <p className="mt-4 text-sm text-muted-foreground">
                You’re all caught up — no notifications yet.
              </p>
            ) : (
              <ul className="mt-5 space-y-3">
                {notifications.map((n) => (
                  <li
                    key={n.id}
                    className={cn(
                      "flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4",
                      n.is_read
                        ? "border-border bg-background/50"
                        : "border-primary/30 bg-secondary/40",
                    )}
                  >
                    <div>
                      <p className="font-semibold text-ink">{n.title}</p>
                      <p className="text-sm text-muted-foreground">{n.message}</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {new Date(n.created_at).toLocaleString()}
                        {n.delivery_channels.length > 0 &&
                          ` · Channels: ${n.delivery_channels.map((c) => `${c.channel}:${c.status}`).join(", ")}`}
                      </p>
                    </div>
                    {n.is_read ? (
                      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                        <Check className="size-3.5" /> Read
                      </span>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={markReadMutation.isPending}
                        onClick={() => markReadMutation.mutate(n.id)}
                      >
                        Mark as read
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {tab === "settings" && (
          <div className="mt-8">
            <AccountSettingsPanel user={user} />
          </div>
        )}
      </main>

      <PetFormDialog
        open={petDialogOpen}
        onOpenChange={setPetDialogOpen}
        pet={editingPet}
        onSaved={(saved) => setSelectedPetId(saved.id)}
      />

      <AlertDialog
        open={Boolean(deletingPet)}
        onOpenChange={(open) => !open && setDeletingPet(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Remove {deletingPet?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This soft-deletes the pet profile and disables finder access for it. You can register
              a new profile at any time.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={deleteMutation.isPending}
              onClick={() => deletingPet && deleteMutation.mutate(deletingPet.id)}
            >
              {deleteMutation.isPending ? "Removing..." : "Remove pet"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
