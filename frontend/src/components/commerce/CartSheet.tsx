import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import {
  ApiError,
  CART_QUERY_KEY,
  clearCart,
  formatMinorCurrency,
  getCart,
  removeCartItem,
  resolveMediaUrl,
  updateCartItem,
} from "@/lib/api";

interface CartSheetProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  enabled?: boolean;
}

export function CartSheet({ open, onOpenChange, enabled = true }: CartSheetProps) {
  const queryClient = useQueryClient();

  const cartQuery = useQuery({
    queryKey: CART_QUERY_KEY,
    queryFn: () => getCart(),
    enabled,
    retry: false,
  });

  const updateMutation = useMutation({
    mutationFn: ({ itemId, quantity }: { itemId: string; quantity: number }) =>
      updateCartItem(itemId, quantity),
    onSuccess: (updated) => {
      queryClient.setQueryData(CART_QUERY_KEY, updated);
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not update quantity.");
    },
  });

  const removeMutation = useMutation({
    mutationFn: (itemId: string) => removeCartItem(itemId),
    onSuccess: (updated) => {
      queryClient.setQueryData(CART_QUERY_KEY, updated);
      toast.success("Item removed from cart");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not remove item.");
    },
  });

  const clearMutation = useMutation({
    mutationFn: () => clearCart(),
    onSuccess: (updated) => {
      queryClient.setQueryData(CART_QUERY_KEY, updated);
      toast.success("Cart cleared");
    },
    onError: (err: unknown) => {
      toast.error(err instanceof ApiError ? err.message : "Could not clear cart.");
    },
  });

  const cart = cartQuery.data;
  const isBusy = updateMutation.isPending || removeMutation.isPending || clearMutation.isPending;

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm" className="gap-2">
          <ShoppingBag className="size-4" />
          Cart{cart && cart.item_count > 0 ? ` (${cart.item_count})` : ""}
        </Button>
      </SheetTrigger>
      <SheetContent className="flex w-full flex-col sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Your Pawgangs Cart</SheetTitle>
          <SheetDescription>
            Server-calculated pricing. Online checkout is currently disabled.
          </SheetDescription>
        </SheetHeader>

        <div className="mt-6 flex-1 overflow-y-auto">
          {cartQuery.isLoading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="mr-2 size-5 animate-spin" /> Loading cart...
            </div>
          ) : cartQuery.isError ? (
            <div className="rounded-2xl border border-border bg-muted p-5 text-sm text-muted-foreground">
              Sign in to view and save items in your cart.
            </div>
          ) : !cart || cart.items.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              Your cart is empty.
            </div>
          ) : (
            <ul className="space-y-4">
              {cart.items.map((item) => {
                const img = resolveMediaUrl(item.product_image_url);
                return (
                  <li
                    key={item.id}
                    className="flex gap-3 rounded-2xl border border-border bg-card p-3"
                  >
                    {img ? (
                      <img
                        src={img}
                        alt={item.product_name}
                        className="size-16 rounded-xl object-cover"
                      />
                    ) : (
                      <div className="grid size-16 place-items-center rounded-xl bg-muted text-xs text-muted-foreground">
                        Tag
                      </div>
                    )}
                    <div className="flex-1 min-w-0">
                      <p className="truncate font-semibold text-ink">{item.product_name}</p>
                      <p className="text-xs text-muted-foreground">
                        {item.colour} · Size {item.size}
                      </p>
                      <p className="mt-1 text-sm font-bold text-ink">
                        {formatMinorCurrency(item.line_total_minor_units, item.currency)}
                      </p>
                      <div className="mt-2 flex items-center gap-2">
                        <div className="flex items-center rounded-lg border border-border">
                          <button
                            type="button"
                            disabled={isBusy || item.quantity <= 1}
                            onClick={() =>
                              updateMutation.mutate({
                                itemId: item.id,
                                quantity: item.quantity - 1,
                              })
                            }
                            aria-label="Decrease cart quantity"
                            className="grid size-7 place-items-center disabled:opacity-40"
                          >
                            <Minus className="size-3" />
                          </button>
                          <span className="w-6 text-center text-xs font-bold">{item.quantity}</span>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              updateMutation.mutate({
                                itemId: item.id,
                                quantity: item.quantity + 1,
                              })
                            }
                            aria-label="Increase cart quantity"
                            className="grid size-7 place-items-center disabled:opacity-40"
                          >
                            <Plus className="size-3" />
                          </button>
                        </div>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => removeMutation.mutate(item.id)}
                          aria-label={`Remove ${item.product_name}`}
                          className="ml-auto text-muted-foreground hover:text-destructive"
                        >
                          <Trash2 className="size-4" />
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {cart && cart.items.length > 0 && (
          <div className="mt-4 border-t border-border pt-4 space-y-3">
            <div className="flex items-center justify-between text-base font-bold text-ink">
              <span>Subtotal</span>
              <span>{formatMinorCurrency(cart.subtotal_minor_units, cart.currency)}</span>
            </div>
            <div className="rounded-xl bg-secondary p-3 text-xs text-foreground">
              Online checkout and payment processing are not yet enabled. No order can be placed at
              this time.
            </div>
            <div className="flex gap-2">
              <Button type="button" className="flex-1" disabled>
                Checkout unavailable
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={isBusy}
                onClick={() => clearMutation.mutate()}
              >
                Clear
              </Button>
            </div>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
