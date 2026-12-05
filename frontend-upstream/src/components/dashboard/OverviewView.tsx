import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import {
  AlertCircle,
  ArrowRight,
  Bell,
  History,
  Loader2,
  Package,
  RefreshCw,
  Tag,
} from "lucide-react";
import { toast } from "sonner";

import { PetCard } from "@/components/dashboard/PetCard";
import { PetFormDialog } from "@/components/dashboard/PetFormDialog";
import { PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  ORDERS_QUERY_KEY,
  PETS_QUERY_KEY,
  TAGS_QUERY_KEY,
  deletePet,
  formatMinorCurrency,
  getCurrentUser,
  getUnreadNotificationCount,
  listOrders,
  listOwnerScans,
  listPets,
  listTags,
  type Pet,
} from "@/lib/api";

export function OverviewView({
  user,
}: {
  user: Awaited<ReturnType<typeof getCurrentUser>> | null;
}) {
  const queryClient = useQueryClient();
  const [editingPet, setEditingPet] = useState<Pet | null>(null);
  const [showEditDialog, setShowEditDialog] = useState(false);

  const petsQuery = useQuery({
    queryKey: PETS_QUERY_KEY,
    queryFn: () => listPets(),
  });

  const tagsQuery = useQuery({
    queryKey: TAGS_QUERY_KEY,
    queryFn: () => listTags(),
  });

  const ordersQuery = useQuery({
    queryKey: [...ORDERS_QUERY_KEY, "overview"],
    queryFn: () => listOrders({ limit: 3, offset: 0 }),
  });

  const scansQuery = useQuery({
    queryKey: ["finder", "scans", "overview"],
    queryFn: () => listOwnerScans({ limit: 3 }),
  });

  const unreadQuery = useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: () => getUnreadNotificationCount(),
  });

  const pets = Array.isArray(petsQuery.data) ? petsQuery.data : [];
  const tags = Array.isArray(tagsQuery.data) ? tagsQuery.data : [];
  const recentOrders = Array.isArray(ordersQuery.data?.items)
    ? ordersQuery.data.items
    : [];
  const ordersTotal = ordersQuery.data?.total ?? 0;
  const recentScans = Array.isArray(scansQuery.data) ? scansQuery.data : [];
  const unreadCount = unreadQuery.data?.unread_count ?? 0;

  async function handlePetSaved(savedPet: Pet) {
    setShowEditDialog(false);
    setEditingPet(null);
    toast.success(`${savedPet.name}'s profile updated`);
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
      await queryClient.invalidateQueries({ queryKey: PETS_QUERY_KEY });
    } catch (err) {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to delete pet",
      );
    }
  }

  if (petsQuery.isLoading) {
    return (
      <div
        className="flex items-center justify-center py-12"
        data-testid="overview-loading"
      >
        <Loader2 className="size-5 animate-spin text-primary" />
      </div>
    );
  }

  const petsErrorMessage =
    petsQuery.error instanceof ApiError
      ? petsQuery.error.message
      : petsQuery.error
        ? "Unable to load your pets right now."
        : null;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Overview</span>
          <h1 className="mt-2 text-4xl font-extrabold">
            Welcome back, {user?.email.split("@")[0] || "pet parent"}.
          </h1>
        </div>
        <span className="rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground">
          Live data
        </span>
      </div>

      {/* At-a-glance account summary cards with direct shortcuts */}
      <div
        className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5"
        data-testid="overview-summary-cards"
      >
        <Link
          to="/dashboard/pets"
          className="rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-muted/40"
        >
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>My pets</span>
            <PawMark className="size-4 text-primary" />
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {petsQuery.isError ? "—" : pets.length}
          </p>
          <span className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
            View all pets <ArrowRight className="size-3" />
          </span>
        </Link>

        <Link
          to="/dashboard/tags"
          className="rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-muted/40"
        >
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Tags</span>
            <Tag className="size-4 text-primary" />
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {tagsQuery.isLoading || tagsQuery.isError ? "—" : tags.length}
          </p>
          <span className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
            Manage tags <ArrowRight className="size-3" />
          </span>
        </Link>

        <Link
          to="/dashboard/orders"
          className="rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-muted/40"
        >
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>My orders</span>
            <Package className="size-4 text-primary" />
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {ordersQuery.isLoading || ordersQuery.isError ? "—" : ordersTotal}
          </p>
          <span className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
            View all orders <ArrowRight className="size-3" />
          </span>
        </Link>

        <Link
          to="/dashboard/scans"
          className="rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-muted/40"
        >
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Recent scans</span>
            <History className="size-4 text-primary" />
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {scansQuery.isLoading || scansQuery.isError ? "—" : recentScans.length}
          </p>
          <span className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
            View scan history <ArrowRight className="size-3" />
          </span>
        </Link>

        <Link
          to="/dashboard/notifications"
          className="rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-muted/40"
        >
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Unread alerts</span>
            <Bell className="size-4 text-primary" />
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {unreadQuery.isLoading || unreadQuery.isError ? "—" : unreadCount}
          </p>
          <span className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
            View notifications <ArrowRight className="size-3" />
          </span>
        </Link>
      </div>

      {/* Pet Overview & Last Scanned Location cards */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-bold">Pet profiles</h2>
          <Link
            to="/dashboard/pets"
            className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
          >
            View all pets <ArrowRight className="size-3.5" />
          </Link>
        </div>

        {petsErrorMessage ? (
          <div
            className="rounded-3xl border border-destructive/30 bg-destructive/5 p-8 text-center"
            data-testid="overview-pets-error"
          >
            <AlertCircle className="mx-auto size-10 text-destructive" />
            <h3 className="mt-3 text-lg font-bold">Could not load pets</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              {petsErrorMessage}
            </p>
            <Button
              onClick={() => void petsQuery.refetch()}
              className="mt-5"
              size="sm"
            >
              <RefreshCw className="size-4" /> Retry
            </Button>
          </div>
        ) : pets.length === 0 ? (
          <div
            className="rounded-3xl border border-dashed border-border bg-card p-12 text-center"
            data-testid="overview-pets-empty"
          >
            <PawMark className="mx-auto size-12 text-muted-foreground" />
            <h3 className="mt-4 text-xl font-bold">No pets yet</h3>
            <p className="mt-2 text-muted-foreground">
              Add your first pet to get started with Pawgangs.
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Button asChild size="lg">
                <Link to="/collars">Get a smart collar</Link>
              </Button>
              <Button asChild variant="outline" size="lg">
                <Link to="/dashboard/pets">Register a pet</Link>
              </Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-6">
            {pets.map((pet) => (
              <PetCard
                key={pet.id}
                pet={pet}
                onEdit={() => {
                  setEditingPet(pet);
                  setShowEditDialog(true);
                }}
                onDelete={() => void handleDelete(pet.id)}
              />
            ))}
          </div>
        )}
      </section>

      {/* Recent Scans & Recent Orders quick visibility */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-3xl border border-border bg-card p-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-lg font-bold">Recent tag scans</h2>
            <Link
              to="/dashboard/scans"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              View scan history <ArrowRight className="size-3" />
            </Link>
          </div>
          {scansQuery.isLoading ? (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="size-4 animate-spin text-primary" />
            </div>
          ) : scansQuery.isError ? (
            <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-xs">
              <span className="text-destructive">
                Unable to load recent scans.
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void scansQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          ) : recentScans.length === 0 ? (
            <p className="mt-4 text-sm text-muted-foreground">
              No live scans recorded yet.
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-border">
              {recentScans.map((scan) => (
                <li
                  key={scan.id}
                  className="flex items-center justify-between gap-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-foreground">
                      {scan.pet_name}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {scan.coarse_area || "Location not shared"}
                    </p>
                  </div>
                  <time className="whitespace-nowrap text-xs text-muted-foreground">
                    {new Date(scan.created_at).toLocaleDateString()}
                  </time>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-3xl border border-border bg-card p-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-lg font-bold">Recent orders</h2>
            <Link
              to="/dashboard/orders"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              View all orders <ArrowRight className="size-3" />
            </Link>
          </div>
          {ordersQuery.isLoading ? (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="size-4 animate-spin text-primary" />
            </div>
          ) : ordersQuery.isError ? (
            <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-xs">
              <span className="text-destructive">
                Unable to load recent orders.
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void ordersQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          ) : recentOrders.length === 0 ? (
            <p className="mt-4 text-sm text-muted-foreground">
              You haven&apos;t placed any orders yet.
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-border">
              {recentOrders.map((order) => (
                <li
                  key={order.id}
                  className="flex items-center justify-between gap-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <Link
                      to="/orders/$orderId"
                      params={{ orderId: order.id }}
                      className="font-mono text-xs font-semibold text-primary hover:underline"
                    >
                      {order.order_number}
                    </Link>
                    <p className="text-xs capitalize text-muted-foreground">
                      {order.order_status} · {order.payment_status}
                    </p>
                  </div>
                  <span className="font-medium text-foreground">
                    {formatMinorCurrency(order.total_minor_units, order.currency)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <PetFormDialog
        open={showEditDialog}
        onOpenChange={(open) => {
          setShowEditDialog(open);
          if (!open) setEditingPet(null);
        }}
        pet={editingPet}
        onSaved={handlePetSaved}
      />
    </div>
  );
}
