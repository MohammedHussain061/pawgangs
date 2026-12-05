import { useCallback, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Loader2, Plus, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { PetCard } from "@/components/dashboard/PetCard";
import { PetFormDialog } from "@/components/dashboard/PetFormDialog";
import { PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  PETS_QUERY_KEY,
  deletePet,
  listPets,
  type Pet,
} from "@/lib/api";

export function MyPetsView() {
  const queryClient = useQueryClient();
  const [pets, setPets] = useState<Pet[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showAddDialog, setShowAddDialog] = useState(false);
  const [editingPet, setEditingPet] = useState<Pet | null>(null);

  const loadPets = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await listPets();
      setPets(data);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load your pets right now.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPets();
  }, [loadPets]);

  async function handlePetSaved(savedPet: Pet) {
    const wasEditing = Boolean(editingPet);
    setShowAddDialog(false);
    setEditingPet(null);
    toast.success(
      wasEditing
        ? `${savedPet.name}'s profile updated`
        : `${savedPet.name} registered!`,
    );
    await loadPets();
    await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
  }

  async function handleDelete(petId: string) {
    if (
      !confirm(
        "Are you sure you want to delete this pet? This action cannot be undone.",
      )
    ) {
      return;
    }
    try {
      await deletePet(petId);
      toast.success("Pet deleted");
      await loadPets();
      await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
    } catch (err) {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to delete pet",
      );
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="size-5 animate-spin text-primary" />
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="rounded-3xl border border-destructive/30 bg-destructive/5 p-8 text-center">
        <AlertCircle className="mx-auto size-10 text-destructive" />
        <h3 className="mt-3 text-lg font-bold">Could not load pets</h3>
        <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
        <Button onClick={() => void loadPets()} className="mt-5" size="sm">
          <RefreshCw className="size-4" /> Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="eyebrow">My pets</span>
          <h2 className="mt-1 text-3xl font-bold">
            Your pet profiles ({pets.length})
          </h2>
        </div>
        <Button
          onClick={() => {
            setEditingPet(null);
            setShowAddDialog(true);
          }}
        >
          <Plus className="size-4" /> Add pet
        </Button>
      </div>

      {pets.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <PawMark className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No pets yet</h3>
          <p className="mt-2 text-muted-foreground">
            Add your first pet to get started with Pawgangs.
          </p>
          <Button
            onClick={() => {
              setEditingPet(null);
              setShowAddDialog(true);
            }}
            className="mt-6"
            size="lg"
          >
            Add pet
          </Button>
        </div>
      ) : (
        <div className="grid gap-6">
          {pets.map((pet) => (
            <PetCard
              key={pet.id}
              pet={pet}
              onEdit={() => {
                setEditingPet(pet);
                setShowAddDialog(true);
              }}
              onDelete={() => void handleDelete(pet.id)}
            />
          ))}
        </div>
      )}

      <PetFormDialog
        open={showAddDialog}
        onOpenChange={(open) => {
          setShowAddDialog(open);
          if (!open) setEditingPet(null);
        }}
        pet={editingPet}
        onSaved={handlePetSaved}
      />
    </div>
  );
}
