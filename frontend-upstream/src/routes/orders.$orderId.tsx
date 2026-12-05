import { useState } from "react";
import { createFileRoute, Link, notFound } from "@tanstack/react-router";
import { AlertCircle, ChevronDown, Loader2, Package, RotateCcw, ShieldCheck, Truck } from "lucide-react";
import { toast } from "sonner";
import { reorderItemsToCart } from "@/components/dashboard/MyOrdersPanel";
import { Button } from "@/components/ui/button";
import { SiteLayout } from "@/components/site/SiteLayout";
import { formatMinorCurrency, getOrder, listOrders, type OrderResponse } from "@/lib/api";

export const Route = createFileRoute("/orders/$orderId")({
  ssr: false,
  loader: async ({ params }) => {
    try {
      const order = await getOrder(params.orderId);
      return { order };
    } catch {
      throw notFound();
    }
  },
  head: ({ loaderData }) => {
    const orderNumber = loaderData?.order.order_number ?? "Order";
    return {
      meta: [
        { title: `${orderNumber} — Pawgangs` },
        { name: "description", content: `Order details for ${orderNumber}` },
        { property: "og:title", content: `${orderNumber} — Pawgangs` },
        { property: "og:description", content: `Order details for ${orderNumber}` },
        { property: "og:type", content: "website" },
        { name: "twitter:card", content: "summary" },
      ],
    };
  },
  notFoundComponent: () => (
    <SiteLayout>
      <div className="container-site py-32 text-center">
        <AlertCircle className="mx-auto size-16 text-muted-foreground" />
        <h1 className="display-lg mt-6">Order not found</h1>
        <p className="mt-4 text-muted-foreground">The order you're looking for doesn't exist or you don't have access to it.</p>
        <Button asChild className="mt-8" size="lg">
          <Link to="/dashboard">View all orders</Link>
        </Button>
      </div>
    </SiteLayout>
  ),
  component: OrderDetailPage,
});

function OrderDetailPage() {
  const { order } = Route.useLoaderData();
  return <OrderDetailView order={order} />;
}

export function OrderDetailView({ order }: { order: OrderResponse }) {
  const [reordering, setReordering] = useState(false);

  async function handleReorder() {
    setReordering(true);
    try {
      const { addedCount, unavailableItems } = await reorderItemsToCart(order);
      if (addedCount > 0 && unavailableItems.length === 0) {
        toast.success("Items added to cart at current prices");
      } else if (addedCount > 0) {
        toast.warning(`Added available items. Unavailable: ${unavailableItems.join(", ")}`);
      } else {
        toast.error("None of the items from this order are currently available.");
      }
    } catch {
      toast.error("Could not check product availability for reorder.");
    } finally {
      setReordering(false);
    }
  }

  const getStatusBadge = (status: string) => {
    const variants: Record<string, string> = {
      pending: "bg-amber-500/10 text-amber-800 border-amber-500/30",
      confirmed: "bg-blue-500/10 text-blue-800 border-blue-500/30",
      processing: "bg-blue-500/10 text-blue-800 border-blue-500/30",
      shipped: "bg-indigo-500/10 text-indigo-800 border-indigo-500/30",
      delivered: "bg-emerald-500/10 text-emerald-800 border-emerald-500/30",
      cancelled: "bg-destructive/10 text-destructive border-destructive/30",
      refunded: "bg-muted text-muted-foreground border-border",
    };
    return variants[status] || "bg-secondary text-foreground border-border";
  };

  const getPaymentStatusBadge = (status: string) => {
    const variants: Record<string, string> = {
      pending: "bg-amber-500/10 text-amber-800 border-amber-500/30",
      authorized: "bg-blue-500/10 text-blue-800 border-blue-500/30",
      captured: "bg-emerald-500/10 text-emerald-800 border-emerald-500/30",
      failed: "bg-destructive/10 text-destructive border-destructive/30",
      refunded: "bg-muted text-muted-foreground border-border",
    };
    return variants[status] || "bg-secondary text-foreground border-border";
  };

  return (
    <SiteLayout>
      <div className="container-site py-8 lg:py-12">
        <div className="mb-8 flex flex-wrap items-center justify-between gap-3">
          <Link to="/orders" className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-ink">
            <ChevronDown className="size-4 rotate-90" /> Back to orders
          </Link>
          <Button variant="outline" size="sm" disabled={reordering} onClick={() => void handleReorder()}>
            {reordering ? <Loader2 className="size-3.5 animate-spin" /> : <RotateCcw className="size-3.5" />}
            Reorder
          </Button>
        </div>

        <div className="grid gap-8 lg:grid-cols-[1fr_400px]">
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <span className="eyebrow">Order</span>
                <h1 className="mt-2 text-3xl font-extrabold">{order.order_number}</h1>
              </div>
              <div className="flex items-center gap-3">
                <span className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-medium ${getStatusBadge(order.order_status)}`}>
                  {order.order_status.charAt(0).toUpperCase() + order.order_status.slice(1)}
                </span>
                <span className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-medium ${getPaymentStatusBadge(order.payment_status)}`}>
                  {order.payment_status.charAt(0).toUpperCase() + order.payment_status.slice(1)}
                </span>
              </div>
            </div>

            <div className="rounded-3xl border border-border bg-card p-6 space-y-6">
              <h2 className="text-xl font-bold">Items</h2>
              <ul className="divide-y divide-border">
                {order.items.map((item) => (
                  <li key={item.id} className="flex items-center gap-4 py-4">
                    <div
                      className="grid size-16 shrink-0 place-items-center rounded-xl bg-muted text-muted-foreground"
                      data-testid="order-item-icon-box"
                    >
                      <Package className="size-7" aria-hidden="true" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="font-medium text-foreground truncate">{item.product_name_snapshot}</p>
                      <p className="text-sm text-muted-foreground">{item.selected_colour} · Size {item.selected_size}</p>
                      <p className="text-sm text-muted-foreground">Qty: {item.quantity} · {formatMinorCurrency(item.unit_price_minor_units, order.currency)} each</p>
                    </div>
                    <p className="font-bold text-ink whitespace-nowrap">{formatMinorCurrency(item.total_minor_units, order.currency)}</p>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-3xl border border-border bg-card p-6 space-y-6">
              <h2 className="text-xl font-bold">Shipping address</h2>
              <address className="text-sm text-muted-foreground not-italic">
                {order.shipping_address_snapshot && Object.values(order.shipping_address_snapshot).filter(Boolean).join(", ")}
              </address>
            </div>

            <div className="rounded-3xl border border-border bg-card p-6">
              <h2 className="text-xl font-bold">Order timeline</h2>
              <ul className="mt-4 space-y-4">
                <li className="flex items-start gap-3">
                  <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                    <ShieldCheck className="size-3" />
                  </div>
                  <div>
                    <p className="font-medium text-foreground">Order placed</p>
                    <p className="text-sm text-muted-foreground">{new Date(order.created_at).toLocaleString()}</p>
                  </div>
                </li>
                {order.updated_at !== order.created_at && (
                  <li className="flex items-start gap-3">
                    <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/50 text-primary">
                      <Truck className="size-3" />
                    </div>
                    <div>
                      <p className="font-medium text-foreground">Last updated</p>
                      <p className="text-sm text-muted-foreground">{new Date(order.updated_at).toLocaleString()}</p>
                    </div>
                  </li>
                )}
              </ul>
            </div>
          </div>

          <div className="lg:sticky lg:top-24 lg:self-start space-y-6">
            <div className="rounded-3xl border border-border bg-card p-6" data-testid="order-summary-card">
              <h2 className="text-xl font-bold">Order summary</h2>
              {(() => {
                const snapshotFlag = order.shipping_address_snapshot?.["tax_inclusive"];
                const inclusiveTotal =
                  order.subtotal_minor_units +
                  order.shipping_minor_units -
                  order.discount_minor_units;
                const isTaxInclusive =
                  typeof order.tax_inclusive === "boolean"
                    ? order.tax_inclusive
                    : typeof snapshotFlag === "boolean"
                      ? snapshotFlag
                      : order.tax_minor_units > 0 &&
                        order.total_minor_units === inclusiveTotal;
                const taxableBaseMinor = Math.max(
                  0,
                  order.subtotal_minor_units - order.tax_minor_units,
                );

                return (
                  <dl className="mt-4 space-y-3 text-sm">
                    {isTaxInclusive && order.tax_minor_units > 0 ? (
                      <>
                        <div className="flex justify-between">
                          <dt className="text-muted-foreground">Subtotal (before tax)</dt>
                          <dd className="font-medium text-ink">
                            {formatMinorCurrency(taxableBaseMinor, order.currency)}
                          </dd>
                        </div>
                        <div className="flex justify-between">
                          <dt className="text-muted-foreground">Tax (included)</dt>
                          <dd className="font-medium text-ink">
                            {formatMinorCurrency(order.tax_minor_units, order.currency)}
                          </dd>
                        </div>
                        <div className="flex justify-between">
                          <dt className="text-muted-foreground">Subtotal (incl. tax)</dt>
                          <dd className="font-medium text-ink">
                            {formatMinorCurrency(order.subtotal_minor_units, order.currency)}
                          </dd>
                        </div>
                      </>
                    ) : (
                      <div className="flex justify-between">
                        <dt className="text-muted-foreground">Subtotal</dt>
                        <dd className="font-medium text-ink">
                          {formatMinorCurrency(order.subtotal_minor_units, order.currency)}
                        </dd>
                      </div>
                    )}
                    {order.discount_minor_units > 0 && (
                      <div className="flex justify-between text-success">
                        <dt className="text-muted-foreground">Discount</dt>
                        <dd className="font-medium">
                          −{formatMinorCurrency(order.discount_minor_units, order.currency)}
                        </dd>
                      </div>
                    )}
                    {order.shipping_minor_units > 0 && (
                      <div className="flex justify-between">
                        <dt className="text-muted-foreground">Shipping</dt>
                        <dd className="font-medium text-ink">
                          {formatMinorCurrency(order.shipping_minor_units, order.currency)}
                        </dd>
                      </div>
                    )}
                    {!isTaxInclusive && order.tax_minor_units > 0 && (
                      <div className="flex justify-between">
                        <dt className="text-muted-foreground">Tax</dt>
                        <dd className="font-medium text-ink">
                          {formatMinorCurrency(order.tax_minor_units, order.currency)}
                        </dd>
                      </div>
                    )}
                    <div className="border-t border-border pt-3 flex justify-between text-base font-bold text-ink">
                      <dt>Total</dt>
                      <dd>{formatMinorCurrency(order.total_minor_units, order.currency)}</dd>
                    </div>
                  </dl>
                );
              })()}
            </div>

            <div className="rounded-3xl border border-border bg-card p-6 space-y-3">
              <h3 className="font-bold">What happens next?</h3>
              <ul className="space-y-2 text-sm text-muted-foreground">
                <li className="flex items-center gap-2"><ShieldCheck className="size-4 text-success" /> Order confirmed</li>
                <li className="flex items-center gap-2"><Package className="size-4" /> Items being prepared</li>
                <li className="flex items-center gap-2"><Truck className="size-4" /> Shipped with tracking</li>
                <li className="flex items-center gap-2"><ShieldCheck className="size-4" /> Delivered to your door</li>
              </ul>
              <p className="mt-4 text-xs text-muted-foreground">
                {order.payments?.some((p) => p.provider === "mock")
                  ? "Simulated local mock payment — no real payment was charged."
                  : order.payment_status === "captured"
                    ? "Payment verified and confirmed."
                    : order.payment_status === "failed" || order.payment_status === "cancelled"
                      ? "Payment was not completed."
                      : "Awaiting payment confirmation."}
              </p>
            </div>
          </div>
        </div>
      </div>
    </SiteLayout>
  );
}