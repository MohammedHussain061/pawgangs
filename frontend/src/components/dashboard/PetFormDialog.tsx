import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Upload } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  ApiError,
  PETS_QUERY_KEY,
  createPet,
  updatePet,
  uploadPetPhoto,
  type Pet,
  type PetCreateInput,
} from "@/lib/api";

interface PetFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pet?: Pet | null;
  onSaved?: (pet: Pet) => void;
}

export function PetFormDialog({ open, onOpenChange, pet, onSaved }: PetFormDialogProps) {
  const queryClient = useQueryClient();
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

  const saveMutation = useMutation({
    mutationFn: async () => {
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
      return saved;
    },
    onSuccess: async (saved) => {
      await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
      toast.success(isEdit ? `${saved.name}'s profile updated` : `${saved.name} registered!`);
      onSaved?.(saved);
      onOpenChange(false);
    },
    onError: (err: unknown) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not save pet profile.");
    },
  });

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    if (!name.trim()) {
      setErrorMsg("Pet name is required.");
      return;
    }
    saveMutation.mutate();
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{isEdit ? `Edit ${pet?.name}` : "Register a new pet"}</DialogTitle>
          <DialogDescription>
            Sensitive medical and care fields default to private until you enable them in Privacy
            settings.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="grid gap-4 py-2">
          {errorMsg && (
            <div role="alert" className="rounded-xl bg-destructive/10 p-3 text-sm text-destructive">
              {errorMsg}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="pet-name" className="text-sm font-medium">
                Pet name *
              </label>
              <input
                id="pet-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Milo"
              />
            </div>
            <div>
              <label htmlFor="pet-species" className="text-sm font-medium">
                Species *
              </label>
              <select
                id="pet-species"
                value={species}
                onChange={(e) => setSpecies(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
              >
                <option value="dog">Dog</option>
                <option value="cat">Cat</option>
                <option value="other">Other</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="pet-breed" className="text-sm font-medium">
                Breed
              </label>
              <input
                id="pet-breed"
                value={breed}
                onChange={(e) => setBreed(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Indie"
              />
            </div>
            <div>
              <label htmlFor="pet-age" className="text-sm font-medium">
                Age
              </label>
              <input
                id="pet-age"
                value={ageDisplay}
                onChange={(e) => setAgeDisplay(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. 3 years"
              />
            </div>
            <div>
              <label htmlFor="pet-gender" className="text-sm font-medium">
                Gender
              </label>
              <select
                id="pet-gender"
                value={gender}
                onChange={(e) => setGender(e.target.value as "" | "male" | "female" | "unknown")}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
              >
                <option value="">Unspecified</option>
                <option value="male">Male</option>
                <option value="female">Female</option>
                <option value="unknown">Unknown</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="pet-collar" className="text-sm font-medium">
                Collar colour
              </label>
              <input
                id="pet-collar"
                value={collarColour}
                onChange={(e) => setCollarColour(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Powder blue"
              />
            </div>
            <div>
              <label htmlFor="pet-temperament" className="text-sm font-medium">
                Friendly note / Temperament
              </label>
              <input
                id="pet-temperament"
                value={temperament}
                onChange={(e) => setTemperament(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="Friendly, loves treats"
              />
            </div>
          </div>

          <div>
            <label htmlFor="pet-medical" className="text-sm font-medium">
              Medical notes (private by default)
            </label>
            <textarea
              id="pet-medical"
              rows={2}
              value={medicalInfo}
              onChange={(e) => setMedicalInfo(e.target.value)}
              className="mt-1 w-full rounded-xl border border-input bg-background p-3 text-sm"
              placeholder="Allergies, medications, vet details"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="pet-care" className="text-sm font-medium">
                Care instructions (private)
              </label>
              <input
                id="pet-care"
                value={careInstructions}
                onChange={(e) => setCareInstructions(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="Keep indoors, shy with strangers"
              />
            </div>
            <div>
              <label htmlFor="pet-feeding" className="text-sm font-medium">
                Feeding warnings (private)
              </label>
              <input
                id="pet-feeding"
                value={feedingWarnings}
                onChange={(e) => setFeedingWarnings(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="No chicken or dairy"
              />
            </div>
          </div>

          <div>
            <label htmlFor="pet-photo" className="text-sm font-medium">
              Pet photo (JPEG, PNG, WEBP · max 5 MB)
            </label>
            <label
              htmlFor="pet-photo"
              className="mt-1 flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-input bg-muted/40 px-4 py-3 text-sm text-muted-foreground hover:bg-muted"
            >
              <Upload className="size-4" />
              <span>
                {photoFile
                  ? photoFile.name
                  : isEdit
                    ? "Choose new photo to replace current"
                    : "Choose a photo"}
              </span>
            </label>
            <input
              id="pet-photo"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
            />
          </div>

          <DialogFooter className="pt-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? (
                <>
                  <Loader2 className="size-4 animate-spin" /> Saving...
                </>
              ) : isEdit ? (
                "Save changes"
              ) : (
                "Register pet"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
