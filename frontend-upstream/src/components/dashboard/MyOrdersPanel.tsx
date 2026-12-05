import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  AlertCircle,
  Loader2,
  Package,
  RotateCcw,
  ShoppingBag,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cartActions } from "@/hooks/use-cart";
import {
  ApiError,
  formatMinorCurrency,
  listOrders,
  listProducts,
  type OrderResponse,
} from "@/lib/api";
import { collars, getCollar } from "@/lib/catalog";

const PAGE_SIZE = 10;

const ORDER_STATUS_OPTIONS = [
  { value: "", label: "All order statuses" },
  { value: "pending", label: "Pending" },
  { value: "confirmed", label: "Confirmed" },
  { value: "processing", label: "Processing" },
  { value: "shipped", label: "Shipped" },
  { value: "delivered", label: "Delivered" },
  { value: "cancelled", label: "Cancelled" },
];

const PAYMENT_STATUS_OPTIONS = [
  { value: "", label: "All payment statuses" },
  { value: "captured", label: "Captured" },
  { value: "pending", label: "Pending" },
  { value: "authorized", label: "Authorized" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
  { value: "refunded", label: "Refunded" },
];

function getStatusBadgeClass(status: string): string {
  const map: Record<string, string> = {
    pending: "bg-amber-500/10 text-amber-800 border-amber-500/30",
    confirmed: "bg-blue-500/10 text-blue-800 border-blue-500/30",
    processing: "bg-blue-500/10 text-blue-800 border-blue-500/30",
    shipped: "bg-indigo-500/10 text-indigo-800 border-indigo-500/30",
    delivered: "bg-emerald-500/10 text-emerald-800 border-emerald-500/30",
    captured: "bg-emerald-500/10 text-emerald-800 border-emerald-500/30",
    authorized: "bg-blue-500/10 text-blue-800 border-blue-500/30",
    failed: "bg-destructive/10 text-destructive border-destructive/30",
    cancelled: "bg-destructive/10 text-destructive border-destructive/30",
    refunded: "bg-muted text-muted-foreground border-border",
    partially_refunded: "bg-muted text-muted-foreground border-border",
  };
  return map[status] ?? "bg-secondary text-foreground border-border";
}

function resolveCollarThumbnail(
  productName: string,
  colour: string,
): string | null {
  const lowerColour = colour.toLowerCase();
  const lowerName = productName.toLowerCase();
  const matched = collars.find(
    (c) =>
      c.slug === lowerColour ||
      lowerName.includes(c.slug) ||
      c.name.toLowerCase().includes(lowerColour),
  );
  return matched?.image ?? null;
}

export async function reorderItemsToCart(order: OrderResponse): Promise<{
  addedCount: number;
  unavailableItems: string[];
}> {
  const catalogRes = await listProducts({ limit: 100 });
  const products = catalogRes.items;
  let addedCount = 0;
  const unavailableItems: string[] = [];

  for (const item of order.items) {
    const matchedProduct = products.find(
      (p) =>
        (item.product_id && p.id === item.product_id) ||
        p.variants.some((v) => v.sku === item.sku_snapshot),
    );
    const matchedVariant = matchedProduct?.variants.find(
      (v) =>
        (item.product_variant_id && v.id === item.product_variant_id) ||
        v.sku === item.sku_snapshot ||
        v.size === item.selected_size,
    );

    if (
      !matchedProduct ||
      !matchedVariant ||
      !matchedVariant.is_active ||
      !matchedVariant.in_stock
    ) {
      unavailableItems.push(
        `${item.product_name_snapshot} (${item.selected_size})`,
      );
      continue;
    }

    const slug = getCollar(matchedProduct.slug)?.slug ?? matchedProduct.slug;
    cartActions.add({ slug, size: matchedVariant.size, qty: item.quantity });
    addedCount += item.quantity;
  }

  return { addedCount, unavailableItems };
}

export function MyOrdersPanel() {
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [orderStatus, setOrderStatus] = useState("");
  const [paymentStatus, setPaymentStatus] = useState("");
  const [orderDate, setOrderDate] = useState("");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [reorderingId, setReorderingId] = useState<string | null>(null);
  const requestSeqRef = useRef(0);

  const fetchOrders = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setErrorMsg(null);
    try {
      let dateRange: { created_after?: string; created_before?: string } = {};
      if (orderDate) {
        const [y, m, d] = orderDate.split("-").map(Number);
        if (y && m && d) {
          const localStart = new Date(y, m - 1, d, 0, 0, 0, 0);
          const localNextDayStart = new Date(y, m - 1, d + 1, 0, 0, 0, 0);
          dateRange = {
            created_after: localStart.toISOString(),
            created_before: localNextDayStart.toISOString(),
          };
        }
      }

      const normalizedOrderStatus = orderStatus.trim().toLowerCase();
      const normalizedPaymentStatus = paymentStatus.trim().toLowerCase();

      const res = await listOrders({
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        ...(normalizedOrderStatus ? { order_status: normalizedOrderStatus } : {}),
        ...(normalizedPaymentStatus
          ? { payment_status: normalizedPaymentStatus }
          : {}),
        ...dateRange,
      });
      if (seq !== requestSeqRef.current) return;
      setOrders(res.items);
      setTotal(res.total);
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load your orders right now.",
      );
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [page, orderStatus, paymentStatus, orderDate]);

  useEffect(() => {
    void fetchOrders();
  }, [fetchOrders]);

  async function handleReorder(order: OrderResponse) {
    setReorderingId(order.id);
    try {
      const { addedCount, unavailableItems } = await reorderItemsToCart(order);
      if (addedCount > 0 && unavailableItems.length === 0) {
        toast.success("Items added to cart at current prices");
      } else if (addedCount > 0) {
        toast.warning(
          `Added available items. Unavailable: ${unavailableItems.join(", ")}`,
        );
      } else {
        toast.error("None of the items from this order are currently available.");
      }
    } catch (err) {
      toast.error(
        err instanceof ApiError
          ? err.message
          : "Could not check product availability for reorder.",
      );
    } finally {
      setReorderingId(null);
    }
  }

  const hasFilters = Boolean(orderStatus || paymentStatus || orderDate);
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Order history</span>
          <h2 className="mt-1 text-3xl font-bold">My orders ({total})</h2>
        </div>
        {hasFilters && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setOrderStatus("");
              setPaymentStatus("");
              setOrderDate("");
              setPage(0);
            }}
          >
            Clear filters
          </Button>
        )}
      </div>

      <div className="grid gap-3 rounded-2xl border border-border bg-card p-4 sm:grid-cols-3">
        <div className="grid gap-1">
          <label htmlFor="filter-order-status" className="text-xs font-medium text-muted-foreground">
            Order status
          </label>
          <select
            id="filter-order-status"
            aria-label="Filter by order status"
            value={orderStatus}
            onChange={(e) => {
              setOrderStatus(e.target.value);
              setPage(0);
            }}
            className="h-10 rounded-xl border border-input bg-background px-3 text-sm"
          >
            {ORDER_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="grid gap-1">
          <label htmlFor="filter-payment-status" className="text-xs font-medium text-muted-foreground">
            Payment status
          </label>
          <select
            id="filter-payment-status"
            aria-label="Filter by payment status"
            value={paymentStatus}
            onChange={(e) => {
              setPaymentStatus(e.target.value);
              setPage(0);
            }}
            className="h-10 rounded-xl border border-input bg-background px-3 text-sm"
          >
            {PAYMENT_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="grid gap-1">
          <label htmlFor="filter-order-date" className="text-xs font-medium text-muted-foreground">
            Order date
          </label>
          <Input
            id="filter-order-date"
            type="date"
            aria-label="Order date"
            placeholder="dd-mm-yyyy"
            value={orderDate}
            onChange={(e) => {
              setOrderDate(e.target.value);
              setPage(0);
            }}
            className="h-10"
          />
        </div>
      </div>

      {loading ? (
        <div
          className="flex items-center justify-center py-12"
          data-testid="my-orders-loading"
        >
          <Loader2 className="size-5 animate-spin text-primary" />
        </div>
      ) : errorMsg ? (
        <div
          className="rounded-3xl border border-destructive/30 bg-destructive/5 p-8 text-center"
          data-testid="my-orders-error"
        >
          <AlertCircle className="mx-auto size-10 text-destructive" />
          <p className="mt-3 font-semibold text-foreground">{errorMsg}</p>
          <Button
            className="mt-4"
            variant="outline"
            onClick={() => void fetchOrders()}
          >
            Try again
          </Button>
        </div>
      ) : orders.length === 0 ? (
        <div
          className="rounded-3xl border border-dashed border-border bg-card p-12 text-center"
          data-testid="my-orders-empty"
        >
          <ShoppingBag className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">
            {hasFilters ? "No matching orders" : "No orders yet"}
          </h3>
          <p className="mt-2 text-muted-foreground">
            {hasFilters
              ? "Try adjusting your status or date filters."
              : "When you order a Pawgangs smart collar, it will appear here."}
          </p>
          <Button asChild className="mt-6" size="lg">
            <Link to="/collars">Shop smart collars</Link>
          </Button>
        </div>
      ) : (
        <div className="space-y-4">
          <ul className="space-y-4" data-testid="my-orders-list">
            {orders.map((order) => (
              <li
                key={order.id}
                className="rounded-3xl border border-border bg-card p-5 sm:p-6"
              >
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
                  <div>
                    <p className="font-mono text-base font-bold text-ink">
                      {order.order_number}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Placed {new Date(order.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${getStatusBadgeClass(order.order_status)}`}
                    >
                      Order: {order.order_status}
                    </span>
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${getStatusBadgeClass(order.payment_status)}`}
                    >
                      Payment: {order.payment_status}
                    </span>
                    <span className="ml-1 font-bold text-ink">
                      {formatMinorCurrency(
                        order.total_minor_units,
                        order.currency,
                      )}
                    </span>
                  </div>
                </div>

                <ul className="mt-4 divide-y divide-border/60">
                  {order.items.map((item) => {
                    const thumb = resolveCollarThumbnail(
                      item.product_name_snapshot,
                      item.selected_colour,
                    );
                    return (
                      <li
                        key={item.id}
                        className="flex items-center gap-3 py-2.5 text-sm"
                      >
                        {thumb ? (
                          <img
                            src={thumb}
                            alt={item.product_name_snapshot}
                            className="size-11 shrink-0 rounded-xl object-cover"
                          />
                        ) : (
                          <div className="grid size-11 shrink-0 place-items-center rounded-xl bg-muted text-muted-foreground">
                            <Package className="size-5" />
                          </div>
                        )}
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-medium text-foreground">
                            {item.product_name_snapshot}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {item.selected_colour} · Size {item.selected_size} ·
                            Qty {item.quantity}
                          </p>
                        </div>
                        <span className="whitespace-nowrap font-medium text-ink">
                          {formatMinorCurrency(
                            item.total_minor_units,
                            order.currency,
                          )}
                        </span>
                      </li>
                    );
                  })}
                </ul>

                <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={reorderingId === order.id}
                    onClick={() => void handleReorder(order)}
                  >
                    {reorderingId === order.id ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <RotateCcw className="size-3.5" />
                    )}
                    Reorder
                  </Button>
                  <Button asChild size="sm">
                    <Link to="/orders/$orderId" params={{ orderId: order.id }}>
                      View details
                    </Link>
                  </Button>
                </div>
              </li>
            ))}
          </ul>

          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-2 text-sm">
              <span className="text-muted-foreground">
                Page {page + 1} of {totalPages}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page + 1 >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
