import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Link2, Loader2, Tag, Unlink } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  TAGS_QUERY_KEY,
  assignTag,
  claimTag,
  listTags,
  normalizeTagSerial,
  unassignTag,
  type Pet,
} from "@/lib/api";

interface TagManagerPanelProps {
  pets: Pet[];
  phoneVerified: boolean;
  onGoToSettings?: () => void;
}

export function TagManagerPanel({ pets, phoneVerified, onGoToSettings }: TagManagerPanelProps) {
  const queryClient = useQueryClient();
  const [serial, setSerial] = useState("");
  const [pin, setPin] = useState("");
  const [disclosureAck, setDisclosureAck] = useState(false);
  const [selectedPetByTag, setSelectedPetByTag] = useState<Record<string, string>>({});

  const tagsQuery = useQuery({
    queryKey: TAGS_QUERY_KEY,
    queryFn: () => listTags(),
  });

  const claimMutation = useMutation({
    mutationFn: () =>
      claimTag({
        serial: normalizeTagSerial(serial),
        pin: pin.trim(),
        public_disclosure_acknowledged: disclosureAck,
      }),
    onSuccess: async (tag) => {
      await queryClient.invalidateQueries({ queryKey: TAGS_QUERY_KEY });
      toast.success(`Tag ${tag.display_serial} claimed!`);
      setSerial("");
      setPin("");
      setDisclosureAck(false);
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not claim tag.");
    },
  });

  const assignMutation = useMutation({
    mutationFn: ({ tagId, petId }: { tagId: string; petId: string }) => assignTag(tagId, petId),
    onSuccess: async (tag) => {
      await queryClient.invalidateQueries({ queryKey: TAGS_QUERY_KEY });
      toast.success(`Assigned ${tag.display_serial} to ${tag.assigned_pet_name ?? "pet"}`);
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not assign tag.");
    },
  });

  const unassignMutation = useMutation({
    mutationFn: (tagId: string) => unassignTag(tagId),
    onSuccess: async (tag) => {
      await queryClient.invalidateQueries({ queryKey: TAGS_QUERY_KEY });
      toast.success(`Unassigned ${tag.display_serial}`);
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not unassign tag.");
    },
  });

  function onClaimSubmit(e: FormEvent) {
    e.preventDefault();
    if (!serial.trim() || !pin.trim()) {
      toast.error("Enter both the tag serial and activation PIN.");
      return;
    }
    if (!disclosureAck) {
      toast.error("Please acknowledge public recovery contact disclosure first.");
      return;
    }
    claimMutation.mutate();
  }

  const tags = tagsQuery.data ?? [];

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <form
        onSubmit={onClaimSubmit}
        className="rounded-3xl border border-border bg-card p-7 space-y-4"
      >
        <div>
          <span className="eyebrow">Activate hardware</span>
          <h2 className="mt-1 text-2xl font-bold">Claim a Pawgangs tag</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Enter the serial printed on your tag and the activation PIN from the box.
          </p>
        </div>

        {!phoneVerified && (
          <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-foreground">
            A verified primary phone number is required before claiming a tag.{" "}
            {onGoToSettings ? (
              <button type="button" onClick={onGoToSettings} className="font-semibold underline">
                Verify your phone in Settings &rarr;
              </button>
            ) : (
              <Link to="/dashboard/settings" className="font-semibold underline">
                Verify your phone in Settings &rarr;
              </Link>
            )}
          </div>
        )}

        <div>
          <label htmlFor="claim-serial" className="text-sm font-medium">
            Tag serial
          </label>
          <input
            id="claim-serial"
            value={serial}
            onChange={(e) => setSerial(e.target.value)}
            placeholder="e.g. FUR-8K2M4P9X7"
            className="mt-1 h-11 w-full rounded-xl border border-input bg-background px-3 font-mono text-sm uppercase"
          />
        </div>

        <div>
          <label htmlFor="claim-pin" className="text-sm font-medium">
            Activation PIN
          </label>
          <input
            id="claim-pin"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            placeholder="Box activation PIN"
            className="mt-1 h-11 w-full rounded-xl border border-input bg-background px-3 font-mono text-sm"
          />
        </div>

        <label className="flex items-start gap-2.5 text-xs text-foreground cursor-pointer">
          <input
            type="checkbox"
            checked={disclosureAck}
            onChange={(e) => setDisclosureAck(e.target.checked)}
            className="mt-0.5 size-4 accent-primary rounded"
          />
          <span>
            I acknowledge that my verified primary phone number and WhatsApp contact link will be
            publicly shown to finders who scan this tag.
          </span>
        </label>

        <Button type="submit" disabled={claimMutation.isPending} className="w-full">
          {claimMutation.isPending ? (
            <>
              <Loader2 className="size-4 animate-spin" /> Claiming tag...
            </>
          ) : (
            <>
              <Tag className="size-4" /> Claim tag
            </>
          )}
        </Button>
      </form>

      <div className="rounded-3xl border border-border bg-card p-7">
        <span className="eyebrow">Your tags</span>
        <h2 className="mt-1 text-2xl font-bold">Claimed tags ({tags.length})</h2>

        {tagsQuery.isLoading ? (
          <div className="flex items-center justify-center py-12 text-muted-foreground">
            <Loader2 className="mr-2 size-5 animate-spin" /> Loading tags...
          </div>
        ) : tags.length === 0 ? (
          <div className="mt-6 rounded-2xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            You haven’t claimed any smart tags yet.
          </div>
        ) : (
          <ul className="mt-5 space-y-4">
            {tags.map((tag) => (
              <li
                key={tag.tag_id}
                className="rounded-2xl border border-border bg-background/60 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-mono text-base font-bold text-ink">{tag.display_serial}</p>
                    <p className="text-xs text-muted-foreground">
                      State: {tag.state} ·{" "}
                      {tag.assigned_pet_name
                        ? `Assigned to ${tag.assigned_pet_name}`
                        : "Unassigned"}
                    </p>
                  </div>
                  {tag.assigned_pet_id && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={unassignMutation.isPending}
                      onClick={() => unassignMutation.mutate(tag.tag_id)}
                    >
                      <Unlink className="size-3.5" /> Unassign
                    </Button>
                  )}
                </div>

                {!tag.assigned_pet_id && (
                  <div className="mt-3 flex gap-2">
                    <select
                      aria-label={`Assign ${tag.display_serial} to pet`}
                      value={selectedPetByTag[tag.tag_id] ?? pets[0]?.id ?? ""}
                      onChange={(e) =>
                        setSelectedPetByTag((prev) => ({ ...prev, [tag.tag_id]: e.target.value }))
                      }
                      className="h-9 flex-1 rounded-xl border border-input bg-background px-3 text-sm"
                    >
                      {pets.length === 0 ? (
                        <option value="">Register a pet first</option>
                      ) : (
                        pets.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))
                      )}
                    </select>
                    <Button
                      size="sm"
                      disabled={pets.length === 0 || assignMutation.isPending}
                      onClick={() => {
                        const targetPetId = selectedPetByTag[tag.tag_id] ?? pets[0]?.id;
                        if (targetPetId) {
                          assignMutation.mutate({ tagId: tag.tag_id, petId: targetPetId });
                        }
                      }}
                    >
                      <Link2 className="size-3.5" /> Assign
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
