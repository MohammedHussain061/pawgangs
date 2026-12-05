import { useEffect, useState } from "react";
import { Eye, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { LastScanMap } from "@/components/maps/LastScanMap";
import { PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  getPetLastScan,
  getPetVisibility,
  resolveMediaUrl,
  setPetLostMode,
  updatePetVisibility,
  type Pet,
  type PetLastScanDetail,
} from "@/lib/api";

const VISIBILITY_FIELDS = [
  { id: "name", label: "Pet's name" },
  { id: "contact", label: "Owner phone number" },
  { id: "note", label: "Friendly note" },
  { id: "medical", label: "Medical notes" },
  { id: "address", label: "Home area" },
] as const;

export function PetCard({
  pet,
  onEdit,
  onDelete,
}: {
  pet: Pet;
  onEdit?: () => void;
  onDelete?: () => void;
}) {
  const [lost, setLost] = useState(pet.status === "lost");
  const [shared, setShared] = useState<Record<string, boolean>>({});
  const [loadingLost, setLoadingLost] = useState(false);
  const [loadingVisibility, setLoadingVisibility] = useState(false);
  const [lastScan, setLastScan] = useState<PetLastScanDetail | null>(null);
  const [loadingLastScan, setLoadingLastScan] = useState(true);
  const [lastScanError, setLastScanError] = useState<string | null>(null);

  useEffect(() => {
    setLost(pet.status === "lost");
  }, [pet.status]);

  useEffect(() => {
    let cancelled = false;
    void loadVisibility(() => cancelled);
    void loadLastScan(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [pet.id]);

  async function loadVisibility(isCancelled?: () => boolean) {
    try {
      const vis = await getPetVisibility(pet.id);
      if (isCancelled?.()) return;
      setShared(vis.visibility || {});
    } catch {
      // Default to empty
    }
  }

  async function loadLastScan(isCancelled?: () => boolean) {
    setLoadingLastScan(true);
    setLastScanError(null);
    try {
      const detail = await getPetLastScan(pet.id);
      if (isCancelled?.()) return;
      setLastScan(detail);
    } catch (err) {
      if (isCancelled?.()) return;
      setLastScan(null);
      setLastScanError(
        err instanceof Error
          ? err.message
          : "Could not load the latest scan location.",
      );
    } finally {
      if (!isCancelled?.()) {
        setLoadingLastScan(false);
      }
    }
  }

  async function toggleLostMode() {
    setLoadingLost(true);
    try {
      const newStatus = lost ? "normal" : "lost";
      const updated = await setPetLostMode(pet.id, {
        status: newStatus,
        lost_message: lost ? null : "Please call me if found!",
      });
      setLost(updated.status === "lost");
      toast.success(updated.status === "lost" ? "Pet marked as lost" : "Pet marked as found");
    } catch {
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
    } catch {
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
            <img
              src={photoSrc}
              alt={pet.name}
              className="h-full w-full object-cover object-top"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-muted">
              <PawMark className="size-12 text-muted-foreground" />
            </div>
          )}
          {lost && (
            <div className="absolute inset-0 flex items-center justify-center bg-danger/10">
              <span className="rounded-full bg-danger-soft px-3 py-1 text-xs font-semibold text-danger">
                LOST
              </span>
            </div>
          )}
        </div>
        <div className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-2xl font-extrabold">{pet.name}</h2>
            {lost ? (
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
            {pet.species} · {pet.breed || "Unknown breed"} ·{" "}
            {pet.age_display || "Age unknown"}
          </p>

          {lost && pet.lost_message && (
            <div className="mt-4 rounded-xl border border-danger/30 bg-danger-soft p-4">
              <p className="font-serif text-lg leading-snug text-ink">
                &ldquo;{pet.lost_message}&rdquo;
              </p>
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              variant={lost ? "default" : "destructive"}
              size="sm"
              onClick={toggleLostMode}
              disabled={loadingLost}
            >
              {loadingLost ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : lost ? (
                "Mark as found"
              ) : (
                "Mark as lost"
              )}
            </Button>
            {onEdit && (
              <Button variant="soft" size="sm" onClick={onEdit}>
                Edit profile
              </Button>
            )}
            {onDelete && (
              <Button
                variant="ghost"
                size="sm"
                onClick={onDelete}
                className="text-destructive hover:text-destructive"
              >
                Delete
              </Button>
            )}
          </div>

          <div className="mt-6 rounded-xl border border-border bg-background/60 p-4">
            <div className="flex items-center justify-between">
              <div>
                <span className="eyebrow">Privacy</span>
                <h4 className="mt-1 font-bold">{sharedCount} details shared</h4>
              </div>
              <Eye className="size-5 text-muted-foreground" />
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              What a finder can see when they tap.
            </p>
            <ul className="mt-4 space-y-3">
              {VISIBILITY_FIELDS.map((field) => (
                <li
                  key={field.id}
                  className="flex items-center justify-between gap-3"
                >
                  <label
                    htmlFor={`share-${pet.id}-${field.id}`}
                    className="text-sm text-foreground"
                  >
                    {field.label}
                  </label>
                  <Switch
                    id={`share-${pet.id}-${field.id}`}
                    checked={shared[field.id] ?? false}
                    onCheckedChange={() => void toggleVisibility(field.id)}
                    disabled={loadingVisibility}
                  />
                </li>
              ))}
            </ul>
          </div>

          <LastScanMap
            petName={pet.name}
            scan={lastScan}
            loading={loadingLastScan}
            error={lastScanError}
            onRetry={() => void loadLastScan()}
          />
        </div>
      </div>
    </div>
  );
}
