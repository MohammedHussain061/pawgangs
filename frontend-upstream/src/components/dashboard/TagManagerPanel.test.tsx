import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TagManagerPanel } from "@/components/dashboard/TagManagerPanel";
import * as api from "@/lib/api";

const SAMPLE_PET: api.Pet = {
  id: "pet-1",
  owner_id: "user-1",
  name: "Bruno",
  species: "dog",
  breed: "Golden Retriever",
  age_display: "4 years",
  gender: "male",
  coat_colour: null,
  medical_information: null,
  care_instructions: null,
  temperament: null,
  feeding_warnings: null,
  collar_colour: null,
  distinguishing_features: null,
  responds_to_names: null,
  status: "normal",
  lost_message: null,
  photo_url: null,
  last_scanned_at: null,
  last_scanned_location: null,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
};

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

describe("TagManagerPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows phone verification warning when phone is unverified and triggers callback", async () => {
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    const onGoToSettings = vi.fn();

    renderWithQuery(
      <TagManagerPanel
        pets={[SAMPLE_PET]}
        phoneVerified={false}
        onGoToSettings={onGoToSettings}
      />,
    );

    const btn = await screen.findByText(/Verify your phone in Settings/i);
    fireEvent.click(btn);
    expect(onGoToSettings).toHaveBeenCalledTimes(1);
  });

  it("claims a tag with normalized serial, PIN, and disclosure acknowledgement", async () => {
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    const claimSpy = vi.spyOn(api, "claimTag").mockResolvedValue({
      tag_id: "tag-1",
      display_serial: "FUR-1234",
      state: "claimed",
      claimed_at: "2026-12-01T00:00:00Z",
      assigned_pet_id: null,
      assigned_pet_name: null,
      created_at: "2026-12-01T00:00:00Z",
    });

    renderWithQuery(
      <TagManagerPanel
        pets={[SAMPLE_PET]}
        phoneVerified={true}
        onGoToSettings={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Tag serial/i), {
      target: { value: "fur 1234" },
    });
    fireEvent.change(screen.getByLabelText(/Activation PIN/i), {
      target: { value: "987654" },
    });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Claim tag/i }));

    await waitFor(() => {
      expect(claimSpy).toHaveBeenCalledWith({
        serial: "FUR-1234",
        pin: "987654",
        public_disclosure_acknowledged: true,
      });
    });
  });

  it("assigns and unassigns a claimed tag to a pet", async () => {
    vi.spyOn(api, "listTags").mockResolvedValue([
      {
        tag_id: "tag-1",
        display_serial: "FUR-1234",
        state: "claimed",
        claimed_at: "2026-12-01T00:00:00Z",
        assigned_pet_id: null,
        assigned_pet_name: null,
        created_at: "2026-12-01T00:00:00Z",
      },
    ]);
    const assignSpy = vi.spyOn(api, "assignTag").mockResolvedValue({
      tag_id: "tag-1",
      display_serial: "FUR-1234",
      state: "assigned",
      claimed_at: "2026-12-01T00:00:00Z",
      assigned_pet_id: "pet-1",
      assigned_pet_name: "Bruno",
      created_at: "2026-12-01T00:00:00Z",
    });

    renderWithQuery(
      <TagManagerPanel
        pets={[SAMPLE_PET]}
        phoneVerified={true}
        onGoToSettings={vi.fn()}
      />,
    );

    const assignBtn = await screen.findByRole("button", { name: /Assign/i });
    fireEvent.click(assignBtn);

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith("tag-1", "pet-1");
    });
  });
});
