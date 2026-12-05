import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { TagManagerPanel } from "@/components/dashboard/TagManagerPanel";
import { useDashboardUser } from "@/components/dashboard/use-dashboard-user";
import { PETS_QUERY_KEY, listPets } from "@/lib/api";

export function TagsView() {
  const user = useDashboardUser();
  const petsQuery = useQuery({ queryKey: PETS_QUERY_KEY, queryFn: () => listPets() });

  return (
    <div className="space-y-6">
      <div>
        <span className="eyebrow">Tags</span>
        <h1 className="mt-1 text-3xl font-bold">Your Pawgangs tags</h1>
      </div>
      {petsQuery.isLoading ? (
        <div className="flex items-center justify-center py-12 text-muted-foreground">
          <Loader2 className="mr-2 size-5 animate-spin" /> Loading...
        </div>
      ) : (
        <TagManagerPanel
          pets={petsQuery.data ?? []}
          phoneVerified={Boolean(user?.phone_verified_at)}
        />
      )}
    </div>
  );
}
