import { useState, useEffect, type FormEvent } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { createPet, updatePet, uploadPetPhoto, type Pet, type PetCreateInput } from "@/lib/api";

export function PetFormDialog({
  open,
  onOpenChange,
  pet,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pet?: Pet | null;
  onSaved?: (pet: Pet) => void;
}) {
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
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="pet-form-title"
    >
      <div className="w-full max-w-lg rounded-3xl border border-border bg-card p-6 shadow-xl">
        <h2 id="pet-form-title" className="text-2xl font-bold">
          {isEdit ? `Edit ${pet?.name}` : "Register a new pet"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Sensitive medical and care fields default to private until you enable them in Privacy
          settings.
        </p>

        <form onSubmit={handleSubmit} className="mt-6 grid gap-4">
          {errorMsg && (
            <div role="alert" className="rounded-xl bg-destructive/10 p-3 text-sm text-destructive">
              {errorMsg}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pet-name" className="text-sm font-medium">
                Pet name *
              </Label>
              <Input
                id="pet-name"
                required
                value={name}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setName(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Milo"
              />
            </div>
            <div>
              <Label htmlFor="pet-species" className="text-sm font-medium">
                Species *
              </Label>
              <select
                id="pet-species"
                value={species}
                onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSpecies(e.target.value)}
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
              <Label htmlFor="pet-breed" className="text-sm font-medium">
                Breed
              </Label>
              <Input
                id="pet-breed"
                value={breed}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setBreed(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Indie"
              />
            </div>
            <div>
              <Label htmlFor="pet-age" className="text-sm font-medium">
                Age
              </Label>
              <Input
                id="pet-age"
                value={ageDisplay}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setAgeDisplay(e.target.value)}
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. 3 years"
              />
            </div>
            <div>
              <Label htmlFor="pet-gender" className="text-sm font-medium">
                Gender
              </Label>
              <select
                id="pet-gender"
                value={gender}
                onChange={(e: React.ChangeEvent<HTMLSelectElement>) =>
                  setGender(e.target.value as "" | "male" | "female" | "unknown")
                }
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
              <Label htmlFor="pet-collar" className="text-sm font-medium">
                Collar colour
              </Label>
              <Input
                id="pet-collar"
                value={collarColour}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  setCollarColour(e.target.value)
                }
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="e.g. Powder blue"
              />
            </div>
            <div>
              <Label htmlFor="pet-temperament" className="text-sm font-medium">
                Friendly note / Temperament
              </Label>
              <Input
                id="pet-temperament"
                value={temperament}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  setTemperament(e.target.value)
                }
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="Friendly, loves treats"
              />
            </div>
          </div>

          <div>
            <Label htmlFor="pet-medical" className="text-sm font-medium">
              Medical notes (private by default)
            </Label>
            <textarea
              id="pet-medical"
              rows={2}
              value={medicalInfo}
              onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) =>
                setMedicalInfo(e.target.value)
              }
              className="mt-1 w-full rounded-xl border border-input bg-background p-3 text-sm"
              placeholder="Allergies, medications, vet details"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pet-care" className="text-sm font-medium">
                Care instructions (private)
              </Label>
              <Input
                id="pet-care"
                value={careInstructions}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  setCareInstructions(e.target.value)
                }
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="Keep indoors, shy with strangers"
              />
            </div>
            <div>
              <Label htmlFor="pet-feeding" className="text-sm font-medium">
                Feeding warnings (private)
              </Label>
              <Input
                id="pet-feeding"
                value={feedingWarnings}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  setFeedingWarnings(e.target.value)
                }
                className="mt-1 h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"
                placeholder="No chicken or dairy"
              />
            </div>
          </div>

          <div>
            <Label htmlFor="pet-photo" className="text-sm font-medium">
              Pet photo (JPEG, PNG, WEBP · max 5 MB)
            </Label>
            <label
              htmlFor="pet-photo"
              className="mt-1 flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-input bg-muted/40 px-4 py-3 text-sm text-muted-foreground hover:bg-muted"
            >
              <span className="size-4">📷</span>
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
              onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                setPhotoFile(e.target.files?.[0] ?? null)
              }
            />
          </div>

          <div className="flex gap-3 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              className="flex-1"
            >
              Cancel
            </Button>
            <Button type="submit" disabled={isSaving} className="flex-1">
              {isSaving ? (
                <Loader2 className="size-4 animate-spin" />
              ) : isEdit ? (
                "Save changes"
              ) : (
                "Register pet"
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
